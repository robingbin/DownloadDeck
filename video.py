"""Video-site downloads (YouTube and others) via yt-dlp + bundled ffmpeg/deno."""
from __future__ import annotations

import os
import re
import shutil
import sys
import threading
import time
import urllib.parse

import engine

VIDEO_HOSTS = ("youtube.com", "youtu.be", "youtube-nocookie.com", "vimeo.com", "dailymotion.com",
               "facebook.com", "fb.watch", "instagram.com", "twitter.com", "x.com", "tiktok.com",
               "reddit.com", "twitch.tv", "soundcloud.com", "bilibili.com", "streamable.com")


STREAM_EXTS = (".m3u8", ".mpd")


def is_stream_url(url: str) -> bool:
    """HLS (.m3u8) or DASH (.mpd) manifest: needs yt-dlp/ffmpeg, not a plain file download."""
    try:
        return urllib.parse.urlparse(url).path.lower().endswith(STREAM_EXTS)
    except ValueError:
        return False


def is_video_url(url: str) -> bool:
    try:
        u = urllib.parse.urlparse(url)
    except ValueError:
        return False
    if u.path.lower().endswith(STREAM_EXTS):
        return True
    host = (u.hostname or "").lower()
    if not any(host == h or host.endswith("." + h) for h in VIDEO_HOSTS):
        return False
    if "youtube" in host:
        return (bool(re.search(r"/(watch|shorts/|live/|embed/|v/|playlist)", u.path + "/"))
                or "v=" in u.query or "list=" in u.query)
    return True


def _tool(name):
    here = os.path.dirname(sys.executable)
    for cand in (os.path.join(here, name + ".exe"), os.path.join(here, "Scripts", name + ".exe")):
        if os.path.exists(cand):
            return cand
    return shutil.which(name)


class _QuietLog:
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass


_patched = False


def _patch_duration():
    """yt-dlp reads a file's duration with ffprobe (SponsorBlock, chapters). We ship only ffmpeg,
    which prints the same 'Duration: hh:mm:ss.xx' - use that when ffprobe is missing."""
    global _patched
    if _patched:
        return
    _patched = True
    import subprocess
    from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor, PostProcessingError
    orig = FFmpegPostProcessor._get_real_video_duration

    def duration(self, filepath, fatal=True):
        if self.probe_available:
            return orig(self, filepath, fatal)
        try:
            r = subprocess.run([self.executable, "-hide_banner", "-i", filepath], capture_output=True,
                               text=True, errors="replace", creationflags=0x08000000)
            m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
            if not m:
                raise PostProcessingError("ffmpeg could not read the duration")
            return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
        except (OSError, PostProcessingError) as e:
            if fatal:
                raise PostProcessingError(f"Unable to determine video duration: {e}") from e
            return None

    FFmpegPostProcessor._get_real_video_duration = duration


def base_opts() -> dict:
    _patch_duration()
    ffmpeg = _tool("ffmpeg")
    if not ffmpeg:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    o = {"logger": _QuietLog(), "quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True,
         "ffmpeg_location": ffmpeg}
    deno = _tool("deno")
    if deno:
        o["js_runtimes"] = {"deno": {"path": deno}}
    return o


INFO_CACHE: dict = {}      # url -> (time, raw info, display info); stream links stay valid for hours
CACHE_SECS = 1800


def cached_info(url: str):
    """Display-safe (sanitized) info, for titles and quality lists."""
    hit = INFO_CACHE.get(url)
    return hit[2] if hit and time.time() - hit[0] < CACHE_SECS else None


def cached_raw(url: str):
    """Original yt-dlp info, needed to download without a second lookup
    (sanitizing drops internals some YouTube streams rely on -> HTTP 403)."""
    hit = INFO_CACHE.get(url)
    return hit[1] if hit and time.time() - hit[0] < CACHE_SECS else None


def fetch_info(url: str, use_cache: bool = True) -> dict:
    import yt_dlp
    if use_cache and (info := cached_info(url)):
        return info
    with yt_dlp.YoutubeDL(base_opts()) as y:
        raw = y.extract_info(url, download=False)
        info = y.sanitize_info(raw)
    INFO_CACHE[url] = (time.time(), raw, info)
    return info


def playlist_url(url: str) -> str | None:
    """Playlist address if the link belongs to one (YouTube list=, or other sites' playlists)."""
    try:
        u = urllib.parse.urlparse(url)
    except ValueError:
        return None
    host = (u.hostname or "").lower()
    lid = urllib.parse.parse_qs(u.query).get("list", [None])[0]
    if "youtube" in host or host == "youtu.be":
        # RD... lists are endless auto-generated "mixes"; treat as a single video
        if lid and not lid.startswith("RD"):
            return f"https://www.youtube.com/playlist?list={lid}"
        return None
    if re.search(r"/(playlist|playlists|sets|album|showcase|channels)/", u.path + "/"):
        return url
    return None


def is_playlist_only(url: str) -> bool:
    """True when the link is a playlist page rather than one video inside it."""
    u = urllib.parse.urlparse(url)
    if "youtube" in (u.hostname or ""):
        return u.path.rstrip("/").endswith("/playlist")
    return playlist_url(url) == url


def fetch_playlist(url: str) -> dict:
    """Fast listing (no per-video lookups): {'title', 'entries': [{url,title,duration,ok}]}."""
    import yt_dlp
    opts = base_opts()
    opts.update(extract_flat="in_playlist", noplaylist=False)
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.sanitize_info(y.extract_info(url, download=False))
    entries = []
    for e in info.get("entries") or []:
        if not e:
            continue
        eu = e.get("url") or e.get("webpage_url")
        if eu and not eu.startswith("http") and e.get("id"):
            eu = f"https://www.youtube.com/watch?v={e['id']}"
        title = e.get("title") or e.get("id") or "video"
        ok = bool(eu) and title not in ("[Private video]", "[Deleted video]")
        entries.append({"url": eu, "title": title, "duration": e.get("duration") or 0, "ok": ok})
    return {"title": info.get("title") or "Playlist", "uploader": info.get("uploader") or info.get("channel") or "",
            "entries": entries}


AUDIO_FORMATS = ["MP3", "M4A", "OPUS", "FLAC", "WAV"]
QUICK_AUDIO = ["MP3", "M4A"]                    # the short in-page menu only offers these
# (extension, label) - what a video is saved as
CONTAINERS = [("mp4", "MP4  - plays everywhere"), ("mkv", "MKV  - any codec, keeps subtitles"),
              ("mov", "MOV  - Apple devices, video editors"), ("webm", "WEBM  - web (VP9/AV1)"),
              ("avi", "AVI  - older players")]
GENERIC_QUALITIES = ["Best available", "4320p", "2160p", "1440p", "1080p", "720p", "480p", "360p", "240p", "144p"] + \
                    [f"Audio only ({a})" for a in AUDIO_FORMATS]


def audio_codec(label: str) -> str | None:
    """'Audio only (FLAC)' -> 'flac'; None for video labels."""
    m = re.match(r"Audio only \((\w+)\)", label or "")
    return m.group(1).lower() if m else None


def output_ext(label: str, vo: dict | None = None) -> str:
    """Final file extension for a quality label and video options."""
    a = audio_codec(label)
    if a:
        return a
    c = str((vo or {}).get("container") or "mp4").lower()
    return c if c in dict(CONTAINERS) else "mp4"


def _fsize(f, duration):
    s = f.get("filesize") or f.get("filesize_approx")
    if not s and f.get("tbr") and duration:
        s = f["tbr"] * 125 * duration
    return int(s or 0)


def quality_choices(info: dict, all_audio: bool = False) -> list[tuple[str, int]]:
    """[(label, estimated bytes)] best first, then audio-only options."""
    fmts = info.get("formats") or []
    dur = info.get("duration") or 0
    vids = [f for f in fmts if f.get("vcodec") not in (None, "none") and f.get("height")]
    auds = [f for f in fmts if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")]
    best_a = max(auds, key=lambda f: (f.get("ext") == "m4a", f.get("abr") or 0), default=None)
    a_size = _fsize(best_a, dur) if best_a else 0
    out = []
    heights = sorted({f["height"] for f in vids}, reverse=True)
    for h in heights:
        cands = [f for f in vids if f["height"] == h]
        f = max(cands, key=lambda f: (str(f.get("vcodec", "")).startswith("avc"), f.get("tbr") or 0))
        size = _fsize(f, dur) + (a_size if f.get("acodec") in (None, "none") else 0)
        out.append((f"{h}p", size))
    if out:
        out.insert(0, ("Best available", out[0][1]))
    else:
        out.append(("Best available", _fsize(info, dur)))
    if best_a or not vids:
        for a in (AUDIO_FORMATS if all_audio else QUICK_AUDIO):
            # lossless formats are decoded from the same stream, so they come out ~5-10x bigger
            out.append((f"Audio only ({a})", a_size * (8 if a in ("FLAC", "WAV") else 1)))
    return out


SPONSOR_CATS = ["sponsor", "selfpromo", "interaction", "intro", "outro", "preview", "music_offtopic"]
DEFAULT_VIDEO_OPTS = {"subs": False, "sub_langs": "en", "auto_subs": True, "embed_subs": True,
                      "chapters": True, "sponsorblock": "off", "best_codec": False, "container": "mp4"}


def extra_opts(vo: dict | None, audio_only: bool) -> dict:
    """yt-dlp options for subtitles, chapters and SponsorBlock (vo = DEFAULT_VIDEO_OPTS-like dict)."""
    vo = {**DEFAULT_VIDEO_OPTS, **(vo or {})}
    o, pps = {}, []
    sb = vo.get("sponsorblock", "off")
    cats = ["sponsor", "selfpromo", "interaction"]
    if sb in ("mark", "remove"):
        pps.append({"key": "SponsorBlock", "categories": SPONSOR_CATS, "when": "after_filter"})
    if vo.get("subs") and not audio_only:
        langs = [x.strip() for x in str(vo.get("sub_langs") or "en").split(",") if x.strip()]
        o.update(writesubtitles=True, writeautomaticsub=bool(vo.get("auto_subs")),
                 subtitleslangs=[x for lang in langs for x in ((lang,) if lang == "all" else (lang, f"{lang}-orig"))]
                 or ["en", "en-orig"])
        if vo.get("embed_subs", True):
            pps.append({"key": "FFmpegEmbedSubtitle", "already_have_subtitle": False})
        else:
            o["subtitlesformat"] = "srt/best"
            pps.append({"key": "FFmpegSubtitlesConvertor", "format": "srt", "when": "before_dl"})
    if sb in ("mark", "remove"):
        pps.append({"key": "ModifyChapters", "remove_chapters_patterns": [],
                    "remove_sponsor_segments": cats if sb == "remove" else [], "remove_ranges": [],
                    "sponsorblock_chapter_title": "[SponsorBlock]: %(category_names)l",
                    "force_keyframes": False})
    if vo.get("chapters") or sb == "mark":
        pps.append({"key": "FFmpegMetadata", "add_chapters": True, "add_metadata": True})
    o["postprocessors"] = pps
    return o


def format_opts(label: str, best_codec: bool = False, container: str = "mp4"):
    """yt-dlp options for a quality label, plus the extension yt-dlp's file will have.
    best_codec: allow VP9/AV1 and HDR (top quality, 8K) instead of preferring H.264.
    MOV / WEBM / AVI are made afterwards from that file by convert_container()."""
    a = audio_codec(label)
    if a:
        pp = {"key": "FFmpegExtractAudio", "preferredcodec": a}
        if a in ("mp3", "m4a", "opus"):
            pp["preferredquality"] = "192"
        # opus source for OPUS (no re-encode), m4a otherwise
        return {"format": "ba[acodec=opus]/ba/b" if a == "opus" else "ba[ext=m4a]/ba/b",
                "postprocessors": [pp]}, a
    if label == "Best available" or not label[:-1].isdigit():
        fmt = "bv*+ba/b"
    else:
        h = int(label[:-1])
        fmt = f"bv*[height<={h}]+ba/b[height<={h}]/b"
    if best_codec:     # highest quality: HDR / AV1 / VP9 allowed
        sort = ["res", "hdr", "fps", "vbr"]
    elif container == "webm":
        sort = ["res", "fps", "vcodec:vp9", "acodec:opus"]      # streams that fit WEBM as-is
    else:
        # prefer H.264/AAC where the resolution allows it: plays everywhere, fits MP4/MOV/AVI
        sort = ["res", "fps", "vcodec:h264", "acodec:aac"]
    if container == "mkv" or (best_codec and container != "mp4"):
        merge = "mkv"                  # holds any codec mix; converted afterwards if needed
    elif container == "mp4":
        merge = "mp4"
    else:
        merge = "mkv"
    return {"format": fmt, "merge_output_format": merge, "format_sort": sort}, merge


# ffmpeg settings per container: subtitle codec for a straight copy, and the re-encode
# used only when the video's codecs can't go into that container as they are
_CONVERT = {
    "mp4": {"subs": "mov_text", "encode": ["-c:v", "libx264", "-crf", "18", "-preset", "fast",
                                           "-c:a", "aac", "-b:a", "192k"]},
    "mov": {"subs": "mov_text", "encode": ["-c:v", "libx264", "-crf", "18", "-preset", "fast",
                                           "-c:a", "aac", "-b:a", "192k"]},
    "webm": {"subs": "webvtt", "encode": ["-c:v", "libvpx-vp9", "-crf", "31", "-b:v", "0", "-row-mt", "1",
                                          "-deadline", "good", "-cpu-used", "4", "-c:a", "libopus", "-b:a", "160k"]},
    "avi": {"subs": None, "encode": ["-c:v", "libx264", "-crf", "18", "-preset", "fast",
                                     "-c:a", "libmp3lame", "-b:a", "192k"]},
    "mkv": {"subs": "copy", "encode": ["-c:v", "libx264", "-crf", "18", "-preset", "fast", "-c:a", "aac"]},
}


def convert_container(src: str, ext: str, duration: float = 0, stop=None, progress=None) -> str:
    """Turn src into the same video with extension `ext`. Copies the streams when the container
    can hold them (seconds); re-encodes otherwise. progress(fraction, encoding) is called while
    it runs. Returns the new path; raises RuntimeError on failure, InterruptedError if stopped."""
    import subprocess
    dst = os.path.splitext(src)[0] + "." + ext
    if os.path.normcase(dst) == os.path.normcase(src):
        return src
    tmp = os.path.splitext(src)[0] + ".convert." + ext
    ff = base_opts()["ffmpeg_location"]
    cfg = _CONVERT.get(ext, _CONVERT["mkv"])
    subs = ["-c:s", cfg["subs"]] if cfg["subs"] else ["-sn"]
    attempts = [
        ["-map", "0:v:0", "-map", "0:a?", "-map", "0:s?", "-c:v", "copy", "-c:a", "copy"] + subs,   # copy all
        ["-map", "0:v:0", "-map", "0:a?", "-c:v", "copy", "-c:a", "copy", "-sn"],                   # without subs
        ["-map", "0:v:0", "-map", "0:a?", "-sn"] + cfg["encode"],                                  # re-encode
    ]
    if ext == "avi":
        attempts.insert(2, ["-map", "0:v:0", "-map", "0:a?", "-c:v", "copy", "-sn", "-c:a", "libmp3lame",
                            "-b:a", "192k"])                                          # avi + opus audio
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    last = ""
    for i, args in enumerate(attempts):
        encoding = "-c:v" in args and args[args.index("-c:v") + 1] != "copy"
        cmd = [ff, "-y", "-hide_banner", "-nostdin", "-loglevel", "error", "-i", src, *args,
               "-map_metadata", "0", "-map_chapters", "0"]
        if ext in ("mp4", "mov"):
            cmd += ["-movflags", "+faststart"]
            if encoding:
                cmd += ["-pix_fmt", "yuv420p"]
        cmd += ["-progress", "pipe:1", "-nostats", tmp]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             encoding="utf-8", errors="replace", creationflags=flags)
        err = []
        threading.Thread(target=lambda: err.extend(p.stderr), daemon=True).start()
        for line in p.stdout:
            if stop is not None and stop.is_set():
                p.kill(); p.wait()
                _rm(tmp)
                raise InterruptedError("stopped")
            if line.startswith("out_time_us=") and duration and progress:
                try:
                    progress(min(1.0, int(line.split("=")[1]) / 1e6 / duration), encoding)
                except ValueError:
                    pass
        p.wait()
        if p.returncode == 0 and os.path.exists(tmp) and os.path.getsize(tmp) > 0:
            os.replace(tmp, dst)
            if os.path.normcase(dst) != os.path.normcase(src):
                _rm(src)
            return dst
        last = "".join(err).strip().splitlines()[-1:] or [f"ffmpeg exit {p.returncode}"]
        last = last[0]
        _rm(tmp)
    raise RuntimeError(f"Couldn't convert to {ext.upper()}: {last}")


def _rm(path):
    try:
        os.remove(path)
    except OSError:
        pass


_PARTIAL = re.compile(r"^(\.f[\w-]+)?\.\w+(\.part(-Frag\d+)?|\.ytdl)$|^\.f[\w-]+\.\w+$|^\.temp\.\w+$")


def remove_partials(dl):
    stem = os.path.splitext(os.path.basename(dl.path))[0]
    try:
        names = os.listdir(dl.save_dir)
    except OSError:
        return
    for n in names:
        if n.startswith(stem + ".") and _PARTIAL.match(n[len(stem):]):
            try:
                os.remove(os.path.join(dl.save_dir, n))
            except OSError:
                pass


class VideoTask(threading.Thread):
    def __init__(self, dl, manager):
        super().__init__(daemon=True, name=f"vid-{dl.id}")
        self.dl, self.mgr = dl, manager
        self.stop_evt = threading.Event()
        self.planned = 0

    def stop(self):
        self.stop_evt.set()

    def _hook(self, d):
        from yt_dlp.utils import DownloadCancelled
        if self.stop_evt.is_set():
            raise DownloadCancelled("Paused")
        dl = self.dl
        fn = d.get("filename") or "?"
        info = d.get("info_dict") or {}
        label = info.get("format_note") or info.get("format_id") or "stream"
        kind = "audio" if info.get("vcodec") == "none" else "video"
        with dl.lock:
            if d["status"] == "downloading":
                done = d.get("downloaded_bytes") or 0
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                dl.vfiles[fn] = [done, total]
                dl.speed = d.get("speed") or 0
                dl.status = "Downloading"
                st = f"Receiving data... ({label} {kind})"
            elif d["status"] == "finished":
                v = dl.vfiles.get(fn, [0, 0])
                tot = d.get("total_bytes") or v[1] or v[0]
                dl.vfiles[fn] = [tot, tot]
                st = f"Complete ({label} {kind})"
            else:
                return
            dl.size = max(self.planned, sum(v[1] for v in dl.vfiles.values()))
            names = list(dl.vfiles)
            while len(dl.conns) < len(names):
                dl.conns.append(engine.ConnInfo(None))
            ci = dl.conns[names.index(fn)]
            ci.status, ci.downloaded = st, dl.vfiles[fn][0]

    def _pp_hook(self, d):
        if d.get("status") == "started":
            self.dl.status = "Merging" if d.get("postprocessor") == "Merger" else "Converting"
            self.dl.speed = 0

    def _convert(self, src, ext, duration):
        """MOV / WEBM / AVI (or MP4 from a top-quality MKV): repackage, re-encoding only if needed."""
        dl = self.dl
        dl.status, dl.speed = "Converting", 0
        while len(dl.conns) < 1:
            dl.conns.append(engine.ConnInfo(None))
        ci = dl.conns[-1]

        def prog(frac, encoding):
            ci.status = f"{'Re-encoding' if encoding else 'Repackaging'} as {ext.upper()}... {frac * 100:.0f}%"
        ci.status = f"Repackaging as {ext.upper()}..."
        try:
            return convert_container(src, ext, duration, self.stop_evt, prog)
        except InterruptedError:
            return None

    def _download(self, opts):
        import yt_dlp
        with yt_dlp.YoutubeDL(opts) as y:
            # always a fresh lookup: YouTube ties stream links to the session that fetched
            # them, so reusing the quality menu's lookup gives HTTP 403
            info = y.extract_info(self.dl.url, download=False)
            if self.stop_evt.is_set():
                return None
            parts = info.get("requested_formats") or [info]
            self.planned = sum(_fsize(f, info.get("duration")) for f in parts)
            if self.planned:
                self.dl.size = self.planned
            return y.process_ie_result(info, download=True)

    def run(self):
        import yt_dlp  # noqa: F401
        from yt_dlp.utils import DownloadCancelled, DownloadError
        dl = self.dl
        dl.status, dl.error, dl.last_try = "Connecting", "", time.time()
        dl.resumable = True
        dl.conns = []
        try:
            label = dl.video_format or "Best available"
            vo = {**DEFAULT_VIDEO_OPTS, **(dl.video_opts or {})}
            want = output_ext(label, vo)
            fopts, ext = format_opts(label, bool(vo.get("best_codec")), want)
            xopts = extra_opts(vo, label.startswith("Audio"))
            stem = os.path.splitext(dl.path)[0].replace("%", "%%")
            os.makedirs(dl.save_dir, exist_ok=True)
            opts = base_opts()
            opts.update(fopts)
            # format's own post-processors (audio extraction) first, then SponsorBlock/subs/chapters
            # (SponsorBlock must run early, so it goes first of all)
            pps = list(fopts.get("postprocessors", []))
            xpps = xopts.pop("postprocessors")
            sb = [p for p in xpps if p["key"] == "SponsorBlock"]
            opts.update(xopts)
            opts["postprocessors"] = sb + pps + [p for p in xpps if p["key"] != "SponsorBlock"]
            rates = [r for r in (dl.limiter.rate, self.mgr.limiter.rate) if r > 0]
            opts.update(outtmpl={"default": stem + ".%(ext)s", "subtitle": stem + ".%(ext)s"},
                        progress_hooks=[self._hook],
                        postprocessor_hooks=[self._pp_hook], continuedl=True, retries=10,
                        fragment_retries=10, concurrent_fragment_downloads=max(1, dl.connections),
                        http_chunk_size=10 * 1024 * 1024, ratelimit=min(rates) if rates else None)
            try:
                info = self._download(opts)
            except DownloadError as e:
                if not opts.get("writesubtitles") or "subtitle" not in str(e).lower() or self.stop_evt.is_set():
                    raise
                # subtitles unavailable / rate-limited: still get the video
                opts.update(writesubtitles=False, writeautomaticsub=False)
                opts["postprocessors"] = [p for p in opts["postprocessors"]
                                          if p["key"] not in ("FFmpegEmbedSubtitle", "FFmpegSubtitlesConvertor")]
                info = self._download(opts)
                dl.description = (dl.description + "  " if dl.description else "") + "(subtitles unavailable)"
            if info is None:
                dl.status = "Paused"
                return
            final = None
            for rd in info.get("requested_downloads") or []:
                final = rd.get("filepath") or rd.get("_filename")
            if not final or not os.path.exists(final):
                final = os.path.splitext(dl.path)[0] + "." + ext
            if not audio_codec(label) and os.path.exists(final) and \
                    os.path.splitext(final)[1].lower() != "." + want:
                final = self._convert(final, want, info.get("duration") or 0)
                if final is None:
                    dl.status = "Paused"
                    return
            dl.save_dir, dl.filename = os.path.split(final)
            dl.size = dl._done_bytes = os.path.getsize(final)
            dl.status, dl.finished_at, dl.in_queue = "Complete", time.time(), False
            for c in dl.conns:
                c.status = "Complete"
            self.mgr._event("complete", dl)
        except DownloadCancelled:
            dl.status = "Paused"
        except (DownloadError, OSError, Exception) as e:  # noqa: BLE001
            if self.stop_evt.is_set():
                dl.status = "Paused"
            else:
                msg = re.sub(r"^ERROR:\s*", "", str(e)).replace("\x1b[0;31m", "").replace("\x1b[0m", "")
                dl.status, dl.error = "Error", msg.strip()[:240]
                self.mgr._event("error", dl)
        finally:
            dl.speed = 0
            self.mgr.save()
