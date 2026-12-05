"""BitTorrent / magnet downloads (libtorrent), shaped like engine.DownloadTask so the UI,
queue and progress window treat them like any other download."""
from __future__ import annotations

import os
import threading
import time
import urllib.parse

import engine

_lock = threading.Lock()
_engine = None


def is_torrent_url(url: str) -> bool:
    if not url:
        return False
    u = url.strip()
    if u.lower().startswith("magnet:"):
        return True
    path = urllib.parse.urlsplit(u).path if "://" in u else u
    return path.lower().endswith(".torrent")


def magnet_name(url: str) -> str:
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    return (q.get("dn") or ["magnet download"])[0]


PUBLIC_TRACKERS = ["udp://tracker.opentrackr.org:1337/announce", "udp://open.demonii.com:1337/announce",
                   "udp://tracker.openbittorrent.com:6969/announce", "udp://exodus.desync.com:6969/announce",
                   "udp://tracker.torrent.eu.org:451/announce", "udp://open.stealth.si:80/announce"]


class TorrentError(Exception):
    pass


class _Engine:
    """One libtorrent session for the whole app, plus a thread that routes alerts."""

    def __init__(self, data_dir: str, port: int = 6881):
        import libtorrent as lt
        self.lt = lt
        self.dir = os.path.join(data_dir, "torrents")
        os.makedirs(self.dir, exist_ok=True)
        self.ses = lt.session({
            "listen_interfaces": f"0.0.0.0:{port},[::]:{port}",
            "enable_dht": True, "enable_lsd": True, "enable_upnp": True, "enable_natpmp": True,
            "user_agent": "DownloadDeck/1.1 libtorrent/" + lt.__version__,
            "alert_mask": lt.alert_category.status | lt.alert_category.error | lt.alert_category.storage,
        })
        self.waiters: dict = {}         # handle -> list of [event, alert-or-None]
        threading.Thread(target=self._alerts, daemon=True, name="torrent-alerts").start()

    def _alerts(self):
        lt = self.lt
        while True:
            self.ses.wait_for_alert(1000)
            for a in self.ses.pop_alerts():
                if isinstance(a, (lt.save_resume_data_alert, lt.save_resume_data_failed_alert)):
                    for w in self.waiters.pop(a.handle, []):
                        w[1] = a
                        w[0].set()

    def resume_data(self, h, timeout=8.0):
        """Ask for fast-resume data and wait for it (bytes or None)."""
        lt = self.lt
        w = [threading.Event(), None]
        self.waiters.setdefault(h, []).append(w)
        h.save_resume_data(lt.save_resume_flags_t.save_info_dict | lt.save_resume_flags_t.flush_disk_cache)
        if not w[0].wait(timeout) or not isinstance(w[1], lt.save_resume_data_alert):
            return None
        return bytes(lt.write_resume_data_buf(w[1].params))


def get_engine(mgr) -> _Engine:
    global _engine
    with _lock:
        if _engine is None:
            _engine = _Engine(mgr.data_dir, int(mgr.settings.get("torrent", {}).get("port", 6881)))
        return _engine


# ------------------------------------------------------------------ metadata
def load_torrent(source: str, headers: dict | None = None, timeout: float = 90,
                 stop: threading.Event | None = None, mgr=None):
    """Returns (torrent_info, raw .torrent bytes) for a magnet link, http(s) URL or local file."""
    import libtorrent as lt
    if source.lower().startswith("magnet:"):
        # a magnet may name a direct .torrent link (xs= / as=): quickest and needs no peers
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(source).query)
        for direct in q.get("xs", []) + q.get("as", []):
            if direct.lower().startswith(("http://", "https://")):
                try:
                    return load_torrent(direct, headers, mgr=mgr)
                except Exception:  # noqa: BLE001
                    pass
        eng = get_engine(mgr)
        p = lt.parse_magnet_uri(source)
        if not p.trackers:          # tracker-less magnet: well-known open trackers speed up the lookup
            p.trackers = PUBLIC_TRACKERS
        tmp = os.path.join(eng.dir, "_meta")
        os.makedirs(tmp, exist_ok=True)
        p.save_path = tmp
        p.file_priorities = [0] * 100000               # fetch the file list only, download no files
        p.flags &= ~lt.torrent_flags.auto_managed
        p.flags &= ~lt.torrent_flags.paused
        h = eng.ses.add_torrent(p)
        try:
            end = time.time() + timeout
            while not h.status().has_metadata:
                if (stop and stop.is_set()) or time.time() > end:
                    raise TorrentError("No peers sent the file list for this magnet link (try again later).")
                time.sleep(0.3)
            ti = h.torrent_file()
            raw = lt.bencode(lt.create_torrent(ti).generate())
        finally:
            eng.ses.remove_torrent(h)
        return ti, raw
    if "://" in source:
        import requests
        r = requests.get(source, headers=headers or {}, timeout=30)
        r.raise_for_status()
        raw = r.content
    else:
        with open(source, "rb") as f:
            raw = f.read()
    try:
        ti = lt.torrent_info(lt.bdecode(raw))
    except Exception:  # noqa: BLE001
        ti = None
    if ti is None or not raw.startswith(b"d"):
        raise TorrentError(f"This is not a valid .torrent file (got {len(raw)} bytes). "
                           "The site may want you to be logged in, or the link has expired.")
    return ti, raw


def file_list(ti) -> list[tuple[str, int]]:
    fs = ti.files()
    return [(fs.file_path(i), fs.file_size(i)) for i in range(fs.num_files())]


def main_category(ti) -> str:
    files = file_list(ti)
    if not files:
        return "General"
    biggest = max(files, key=lambda f: f[1])[0]
    return engine.category_for(biggest)


# ------------------------------------------------------------------ task
class TorrentTask(threading.Thread):
    """Downloads one torrent. dl.url = magnet / URL / path; the .torrent itself is kept in
    <data>/torrents/<id>.torrent, fast-resume data in <id>.resume."""

    def __init__(self, dl, manager):
        super().__init__(daemon=True, name=f"bt-{dl.id}")
        self.dl, self.mgr = dl, manager
        self.stop_evt = threading.Event()

    def stop(self):
        self.stop_evt.set()

    def _paths(self, eng):
        return (os.path.join(eng.dir, f"{self.dl.id}.torrent"), os.path.join(eng.dir, f"{self.dl.id}.resume"))

    def run(self):
        dl = self.dl
        dl.status, dl.error, dl.last_try = "Connecting", "", time.time()
        dl.resumable = True
        h = None
        try:
            eng = get_engine(self.mgr)
            lt = eng.lt
            tpath, rpath = self._paths(eng)
            if os.path.exists(rpath):
                with open(rpath, "rb") as f:
                    p = lt.read_resume_data(f.read())
            else:
                if not os.path.exists(tpath):
                    _, raw = load_torrent(dl.url, dl.headers, stop=self.stop_evt, mgr=self.mgr)
                    with open(tpath, "wb") as f:
                        f.write(raw)
                with open(tpath, "rb") as f:
                    ti = lt.torrent_info(lt.bdecode(f.read()))
                p = lt.add_torrent_params()
                p.ti = ti
                prio = dl.torrent_files
                if prio and len(prio) == ti.num_files():
                    p.file_priorities = [4 if on else 0 for on in prio]
            p.save_path = dl.save_dir
            p.flags &= ~lt.torrent_flags.auto_managed
            p.flags &= ~lt.torrent_flags.paused
            os.makedirs(dl.save_dir, exist_ok=True)
            h = eng.ses.add_torrent(p)
            rates = [r for r in (dl.limiter.rate, self.mgr.limiter.rate) if r > 0]
            h.set_download_limit(int(min(rates)) if rates else -1)
            seed = bool(self.mgr.settings.get("torrent", {}).get("seed", False))
            last_save = time.time()
            while not self.stop_evt.is_set():
                st = h.status()
                if st.errc.value():
                    raise TorrentError(st.errc.message())
                with dl.lock:
                    dl.size = st.total_wanted or dl.size
                    dl.vfiles = {"torrent": [st.total_wanted_done, st.total_wanted]}
                    dl.speed = st.download_rate
                    if st.state in (lt.torrent_status.checking_files, lt.torrent_status.checking_resume_data):
                        dl.status = "Checking"
                    elif st.state == lt.torrent_status.downloading_metadata:
                        dl.status = "Connecting"
                    else:
                        dl.status = "Downloading"
                    self._peers(h, st)
                if st.is_finished or st.is_seeding:
                    break
                if time.time() - last_save > 60:
                    self._save(eng, h, rpath); last_save = time.time()
                time.sleep(0.5)
            if self.stop_evt.is_set():
                self._save(eng, h, rpath)
                dl.status = "Paused"
                return
            # finished
            self._save(eng, h, rpath)
            st = h.status()
            dl.size = dl._done_bytes = st.total_wanted
            dl.status, dl.finished_at, dl.in_queue = "Complete", time.time(), False
            dl.conns = []
            if seed:
                self.mgr.seeding[dl.id] = h      # keep sharing in the background
                h = None
            self.mgr._event("complete", dl)
        except Exception as e:  # noqa: BLE001
            if self.stop_evt.is_set():
                dl.status = "Paused"
            else:
                dl.status, dl.error = "Error", str(e)[:240]
                self.mgr._event("error", dl)
        finally:
            dl.speed = 0
            if h is not None:
                try:
                    get_engine(self.mgr).ses.remove_torrent(h)
                except Exception:  # noqa: BLE001
                    pass
            self.mgr.save()

    def _save(self, eng, h, rpath):
        data = eng.resume_data(h)
        if data:
            tmp = rpath + ".tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, rpath)

    def _peers(self, h, st):
        """Progress window rows: one per connected peer (top 16 by speed)."""
        try:
            peers = sorted(h.get_peer_info(), key=lambda p: p.down_speed, reverse=True)[:16]
        except Exception:  # noqa: BLE001
            peers = []
        conns = []
        for pi in peers:
            ci = engine.ConnInfo(None)
            ci.downloaded = pi.total_download
            client = pi.client.decode(errors="replace") if isinstance(pi.client, bytes) else str(pi.client)
            ci.status = f"{pi.ip[0]}  {client}  {engine_rate(pi.down_speed)}"
            conns.append(ci)
        if not conns:
            ci = engine.ConnInfo(None)
            ci.status = f"Looking for peers... ({st.num_seeds} seeds, {st.list_peers} known)"
            conns.append(ci)
        self.dl.conns = conns


def engine_rate(bps):
    from ui_common import fmt_rate
    return fmt_rate(bps) or "0 KB/sec"


def forget(dl, mgr):
    """Delete the stored .torrent / resume data (when the download is removed from the list)."""
    h = mgr.seeding.pop(dl.id, None)
    d = os.path.join(mgr.data_dir, "torrents")
    try:
        if h is not None:
            get_engine(mgr).ses.remove_torrent(h)
    except Exception:  # noqa: BLE001
        pass
    for ext in (".torrent", ".resume"):
        try:
            os.remove(os.path.join(d, dl.id + ext))
        except OSError:
            pass


# ------------------------------------------------------------------ Windows file / link handler
def app_command() -> str:
    import sys
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" "%1"'
    here = os.path.dirname(os.path.abspath(__file__))
    return f'"{os.path.join(here, ".venv", "Scripts", "pythonw.exe")}" "{os.path.join(here, "app.py")}" "%1"'


def set_handler(enable: bool):
    """Make DownloadDeck open magnet: links and .torrent files (current user only)."""
    import winreg
    base = r"Software\Classes"
    keys = [rf"{base}\magnet", rf"{base}\DownloadDeck.torrent"]
    if not enable:
        for k in keys:
            for sub in (r"\shell\open\command", r"\shell\open", r"\shell", r"\DefaultIcon", ""):
                try:
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, k + sub, 0, winreg.KEY_READ) as h:
                        val = winreg.QueryValueEx(h, "")[0] if sub == r"\shell\open\command" else None
                    if sub == r"\shell\open\command" and "DownloadDeck" not in str(val) and "app.py" not in str(val):
                        break      # owned by another program: leave it alone
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, k + sub)
                except OSError:
                    pass
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{base}\.torrent", 0, winreg.KEY_ALL_ACCESS) as h:
                if winreg.QueryValueEx(h, "")[0] == "DownloadDeck.torrent":
                    winreg.DeleteValue(h, "")
        except OSError:
            pass
        return
    cmd = app_command()
    icon = cmd.split('"')[1] + ",0"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{base}\magnet") as h:
        winreg.SetValueEx(h, "", 0, winreg.REG_SZ, "URL:Magnet link")
        winreg.SetValueEx(h, "URL Protocol", 0, winreg.REG_SZ, "")
    for k in keys:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, k + r"\DefaultIcon") as h:
            winreg.SetValueEx(h, "", 0, winreg.REG_SZ, icon)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, k + r"\shell\open\command") as h:
            winreg.SetValueEx(h, "", 0, winreg.REG_SZ, cmd)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{base}\DownloadDeck.torrent") as h:
        winreg.SetValueEx(h, "", 0, winreg.REG_SZ, "Torrent file")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{base}\.torrent") as h:
        winreg.SetValueEx(h, "", 0, winreg.REG_SZ, "DownloadDeck.torrent")
    try:
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)   # SHCNE_ASSOCCHANGED
    except Exception:  # noqa: BLE001
        pass
