"""Self-updating: DownloadDeck itself (GitHub releases -> Setup.exe) and yt-dlp (the part that
breaks when YouTube changes). Every download is checked against the release's SHA-256 list."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
import time

import requests

REPO = "robingbin/DownloadDeck"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
UA = {"User-Agent": "DownloadDeck-updater", "Accept": "application/vnd.github+json"}
LOCAL = os.path.join(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()), "DownloadDeck")
YTDLP_ZIP = os.path.join(LOCAL, "yt-dlp.zip")
YTDLP_API = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"


def _ver(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v)[:4]) or (0,)


def newer(remote: str, local: str) -> bool:
    return _ver(remote) > _ver(local)


def installed_copy(here: str) -> bool:
    """True when this copy came from the Setup installer (it can update itself in place)."""
    return os.path.isfile(os.path.join(here, "installed.txt"))


# ------------------------------------------------------------------ app
class Release:
    def __init__(self, data):
        self.tag = data.get("tag_name", "")
        self.version = self.tag.lstrip("vV")
        self.notes = (data.get("body") or "").strip()
        self.url = data.get("html_url", f"https://github.com/{REPO}/releases/latest")
        self.assets = {a["name"]: a for a in data.get("assets", [])}

    def asset(self, pattern):
        for name, a in self.assets.items():
            if re.fullmatch(pattern, name, re.I):
                return a
        return None


def latest_release(timeout=15) -> Release:
    r = requests.get(API, headers=UA, timeout=timeout)
    r.raise_for_status()
    return Release(r.json())


def _sums(release: Release) -> dict:
    a = release.asset(r"SHA256SUMS(\.txt)?")
    if not a:
        return {}
    txt = requests.get(a["browser_download_url"], headers=UA, timeout=20).text
    out = {}
    for line in txt.splitlines():
        m = re.match(r"([0-9a-fA-F]{64})\s+\*?(.+)", line.strip())
        if m:
            out[m[2].strip()] = m[1].lower()
    return out


def download(url, dest, expected_sha=None, progress=None, cancel=None):
    h = hashlib.sha256()
    tmp = dest + ".part"
    with requests.get(url, headers={"User-Agent": UA["User-Agent"]}, stream=True, timeout=30) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length") or 0)
        done = 0
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(256 * 1024):
                if cancel and cancel():
                    raise RuntimeError("cancelled")
                f.write(chunk); h.update(chunk); done += len(chunk)
                if progress:
                    progress(done, total)
    if expected_sha and h.hexdigest() != expected_sha:
        os.remove(tmp)
        raise RuntimeError("The download is damaged (checksum mismatch). Please try again.")
    os.replace(tmp, dest)
    return dest


def fetch_installer(release: Release, progress=None, cancel=None) -> str:
    a = release.asset(r"DownloadDeck-Setup-.*\.exe")
    if not a:
        raise RuntimeError("This release has no installer.")
    sha = _sums(release).get(a["name"])
    if not sha:
        raise RuntimeError("This release has no checksum for the installer, so it can't be verified.")
    dest = os.path.join(tempfile.gettempdir(), a["name"])
    return download(a["browser_download_url"], dest, sha, progress, cancel)


def run_installer(path: str):
    """Silent upgrade in place (keeps the shortcuts the user picked last time);
    the installer starts DownloadDeck again when it's done."""
    import subprocess
    subprocess.Popen([path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], close_fds=True,
                     creationflags=0x00000008 | 0x00000200)   # detached: survives our exit


# ------------------------------------------------------------------ yt-dlp
class _ZipFirst:
    """Meta-path finder placed before PyInstaller's: every yt_dlp.* module comes from the
    downloaded zip, never a mix of old (bundled) and new modules."""

    def __init__(self, zip_path):
        self.zip = zip_path

    def find_spec(self, name, path=None, target=None):
        if name != "yt_dlp" and not name.startswith("yt_dlp."):
            return None
        import zipimport
        parts = name.split(".")
        zi = zipimport.zipimporter(os.path.join(self.zip, *parts[:-1]) if len(parts) > 1 else self.zip)
        try:
            return zi.find_spec(name, target)
        except Exception:  # noqa: BLE001
            return None

    def invalidate_caches(self):
        pass


def bundled_ytdlp_version(here: str) -> str:
    try:
        with open(os.path.join(here, "ytdlp_version.txt"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "0"


def activate_ytdlp(here: str):
    """Use a newer yt-dlp downloaded by update_ytdlp() instead of the bundled one (frozen app only).
    Must run before anything imports yt_dlp."""
    if not getattr(sys, "frozen", False) or not os.path.isfile(YTDLP_ZIP) or "yt_dlp" in sys.modules:
        return None
    try:
        with open(YTDLP_ZIP + ".json", encoding="utf-8") as f:
            meta = json.load(f)
        with open(YTDLP_ZIP, "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() != meta.get("sha256"):
                return None
    except (OSError, ValueError):
        return None
    if not newer(meta.get("version", "0"), bundled_ytdlp_version(here)):
        return None
    sys.meta_path.insert(0, _ZipFirst(YTDLP_ZIP))
    return meta["version"]


def current_ytdlp_version() -> str:
    try:
        from yt_dlp.version import __version__
        return __version__
    except Exception:  # noqa: BLE001
        return "?"


def update_ytdlp(here: str, force=False) -> str | None:
    """Download the newest yt-dlp (zipimport build) if it's newer than what we run.
    Returns the new version (used from the next start) or None."""
    if not getattr(sys, "frozen", False) and not force:
        return None             # running from source: pip keeps it current
    os.makedirs(LOCAL, exist_ok=True)
    stamp = YTDLP_ZIP + ".checked"
    if not force and os.path.exists(stamp) and time.time() - os.path.getmtime(stamp) < 20 * 3600:
        return None
    r = requests.get(YTDLP_API, headers=UA, timeout=15)
    r.raise_for_status()
    rel = Release(r.json())
    open(stamp, "w").close()
    have = max(current_ytdlp_version(), bundled_ytdlp_version(here), key=_ver)
    try:
        with open(YTDLP_ZIP + ".json", encoding="utf-8") as f:
            have = max(have, json.load(f).get("version", "0"), key=_ver)
    except (OSError, ValueError):
        pass
    if not newer(rel.version, have):
        return None
    a = rel.asset(r"yt-dlp")                       # the cross-platform zipimport build
    sums = rel.asset(r"SHA2-256SUMS")
    if not a or not sums:
        return None
    txt = requests.get(sums["browser_download_url"], headers=UA, timeout=20).text
    sha = next((ln.split()[0].lower() for ln in txt.splitlines()
                if ln.strip().endswith(" yt-dlp") or ln.strip().endswith("*yt-dlp")), None)
    if not sha:
        return None
    download(a["browser_download_url"], YTDLP_ZIP, sha)
    with open(YTDLP_ZIP + ".json", "w", encoding="utf-8") as f:
        json.dump({"version": rel.version, "sha256": sha, "at": time.time()}, f)
    return rel.version
