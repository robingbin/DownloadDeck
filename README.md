# DownloadDeck

A fast, multi-connection download manager for Windows. It splits every file across up to 32 connections, resumes after crashes or reboots, and catches downloads straight from your browser. It also downloads videos and whole playlists from YouTube and other sites in the quality you pick, plus torrents and magnet links, with light and dark themes.

![DownloadDeck main window](docs/screenshots/main-window.png)

**[⬇ Download the latest version](../../releases/latest)**, then follow the [installation guide](#installation).

---

## Features

**Faster downloads**
- Splits each file into up to 32 parallel connections (default 8). When one connection finishes its part, it takes over half of the biggest part still left, so all connections stay busy to the end.
- Pause and resume at any time, even after closing the app or restarting the PC.
- Retries dropped connections automatically. If a server limits how many connections you can open, the extra ones close, the rest carry on, and DownloadDeck remembers the limit for that server.
- Safe resume: if the file on the server changed since you paused (checked with ETag / Last-Modified and `If-Range`), DownloadDeck starts it again instead of joining two different files.
- **Verify** a finished file against the MD5 / SHA-1 / SHA-256 / SHA-512 checksum from the website (paste it in, the type is detected automatically).

**Video downloads, one click from the page**

Hover over any video and a green **Download this video ▼** button appears. Click it to see every quality with its file size. Pick one and the download starts.

![Quality menu on a video](docs/screenshots/in-page-menu.png)

- Qualities from 144p to 8K, or audio only as MP3 / M4A.
- Save videos as **MP4, MKV, MOV, WEBM or AVI**, and audio as **MP3, M4A, OPUS, FLAC or WAV**. Streams are repackaged without quality loss; DownloadDeck only re-encodes when a file type can't hold the video's codec.
- Choose **Top quality** for HDR / AV1 / VP9, up to 8K (best kept as MKV or MP4).
- **Subtitles** in the languages you choose (put inside the video or saved as .srt), **chapters**, and **SponsorBlock** to mark or cut out sponsor segments.
- HLS (`.m3u8`) and DASH (`.mpd`) stream links download like any other video.
- Works on YouTube, Vimeo, Facebook, Instagram, X, TikTok, Reddit, Twitch, SoundCloud and many more sites.

**Whole playlists**
- Open a playlist, or a video that's part of one, to see every video in it with tick boxes.
- Picked videos join the download queue as numbered files: `01 - title.mp4`, `02 - …`
- Running the same playlist again skips the videos you already have, so you only get the new ones.

| Video window | Playlist window |
|---|---|
| ![Video quality window](docs/screenshots/video-quality-dialog.png) | ![Playlist window](docs/screenshots/playlist-dialog.png) |

**Torrents and magnet links**
- Click a magnet link in the browser, open a `.torrent` file, or paste a magnet link: pick the files you want and where to save them.
- Pause and resume like any other download; optionally keep seeding when it finishes.
- Optionally make DownloadDeck the default app for magnet links and `.torrent` files (Options → Torrents).

**Site Grabber**
- Lists every file linked from a page (or from the pages it links to), filtered by type: images, video, music, documents, archives, programs. Tick what you want and it all goes to the queue.
- Right-click any page → *Grab all files from this page with DownloadDeck*.

![Site Grabber](docs/screenshots/site-grabber.png)

**Looks**

| Dark | Light |
|---|---|
| ![Dark theme](docs/screenshots/main-window.png) | ![Light theme](docs/screenshots/main-window-light.png) |

- Light and dark themes (or follow Windows), six accent colours, progress bars right in the list, and an always-on-top **mini window** with speed and progress.

**Stays up to date**
- Checks for new versions and installs them in a click (installed copies).
- Keeps yt-dlp, the part that talks to YouTube, up to date on its own, so videos keep working when YouTube changes.

**See every connection**

![Per-connection progress](docs/screenshots/progress-connections.png)

**Organized and scheduled**
- Files sort into categories (Compressed, Documents, Music, Programs, Video), each with its own folder if you want.
- **Download Later** adds a file to the queue, which downloads a set number of files at a time.
- The scheduler can start and stop the queue at set times and days. When the queue finishes, it can exit the app or turn off the PC, with a 60-second warning you can cancel.
- Speed limiter for all downloads, or per download.
- Clipboard watching: copy a download or video link and DownloadDeck offers to grab it.
- Waits in the system tray and can start with Windows.
- Works with Chrome, Edge, Brave, Opera and Vivaldi (Firefox package included for Mozilla signing).

| Scheduler | Options |
|---|---|
| ![Scheduler](docs/screenshots/scheduler.png) | ![Options](docs/screenshots/options.png) |

---

## Installation

**Requires:** Windows 10 or 11 (64-bit), plus Chrome, Edge or Brave for browser integration.

### 1. Install the app

1. Download **`DownloadDeck-Setup-….exe`** from the [latest release](../../releases/latest).
2. Run it. If Windows shows **"Windows protected your PC"**, click **More info → Run anyway** (the app isn't code-signed).
3. Pick the shortcuts you want and click **Install**. No admin rights are needed; it installs for your Windows user only.

DownloadDeck opens when it's done. From then on it updates itself: when a new version is out it asks, and **Update now** does the rest.

> Prefer no installer? Download `DownloadDeck-…-win64.zip`, extract it somewhere permanent (for example `C:\Apps\DownloadDeck`), and run `DownloadDeck.exe`. The portable copy tells you about new versions but you replace it yourself.

### 2. Connect your browser

On first start DownloadDeck opens **Connect your browser** (later: *Help → Set up browser extension*). It lists the browsers on your PC:

![Connect your browser](docs/screenshots/extension-setup.png)

1. Click **Set up** next to your browser. Its Extensions page opens.
2. Turn on **Developer mode** on that page.
3. **Drag the DownloadDeck box** from the setup window onto the Extensions page and let go.
4. A green **✓ Installed** appears in DownloadDeck. Pin **DownloadDeck Integration** from the puzzle icon 🧩 and refresh open tabs.

That's it. Hover over a video to see the download button; files you download in the browser go to DownloadDeck; magnet links open in DownloadDeck. If DownloadDeck is closed, the extension starts it.

> The browser talks to DownloadDeck through native messaging, the standard way desktop apps and extensions talk to each other. DownloadDeck registers it for your Windows user every time it starts. Nothing is installed system-wide.

### Uninstall

1. Remove **DownloadDeck Integration** on your browser's Extensions page.
2. **Installed copy:** Windows Settings → Apps → DownloadDeck → Uninstall.
   **Portable copy:** right-click the tray icon → **Exit**, then delete the folder, the desktop shortcut and `DownloadDeck.lnk` in your Startup folder (`Win + R` → `shell:startup`).
3. Optional: delete your settings and download list in `%APPDATA%\DownloadDeck` and `%LOCALAPPDATA%\DownloadDeck`.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| No green button on videos | Make sure the extension is enabled on `chrome://extensions`, then refresh the page. |
| Button says "DownloadDeck not reachable" | Start DownloadDeck once, wait 15 seconds, then try again. DownloadDeck registers the browser connection when it runs. |
| Magnet link finds no file list | The torrent has no reachable peers right now, or your network blocks BitTorrent. Try again later. |
| "Not a valid .torrent file" | The site wants you logged in, or the link expired. Download it from the page again while logged in. |
| Extension gone after restarting Chrome | Keep Developer mode on, and don't move or rename the DownloadDeck folder. Load the extension again if needed. |
| YouTube videos fail | YouTube changes often. DownloadDeck updates yt-dlp by itself (Options → General); *Help → Check for updates* forces a check, and the new yt-dlp is used from the next start. |
| Logs | `%APPDATA%\DownloadDeck\bridge.log` |

---

## Building from source

You need Python 3.12+ on Windows.

```powershell
git clone <this repository>
cd DownloadDeck
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py
```

To build the installer, the portable zip, the browser-store packages and `SHA256SUMS.txt` (they land in `release\`; needs [Inno Setup 6](https://jrsoftware.org/isinfo.php)):

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

**Project layout**

| File | What it does |
|---|---|
| `engine.py` | Multi-connection download engine, queue, persistence (no GUI) |
| `video.py` | Video sites through yt-dlp (qualities, playlists, subtitles, SponsorBlock, merging) |
| `torrent.py` / `torrent_dialog.py` | BitTorrent and magnet downloads (libtorrent) |
| `sitegrab.py` | Site Grabber |
| `theme.py` | Light / dark themes and accent colours |
| `updater.py` | App and yt-dlp updates (checksum-verified) |
| `extension_setup.py` | "Connect your browser" assistant |
| `installer.iss` | Inno Setup installer |
| `app.py` | Main window, tray, scheduler, clipboard, local bridge server |
| `dialogs.py` | All dialogs (add URL, file info, progress, video/playlist, options, scheduler) |
| `native_host.py` / `native_reg.py` | Browser ↔ app bridge (native messaging) and its registration |
| `chrome-extension/` | Browser extension: download capture and the in-page video button |
| `tools/` | README screenshots and browser-store packages |

---

## Please download responsibly

Only download content you have the right to download: your own uploads, Creative Commons or public-domain works, or content whose owner allows it. Downloading videos may be against a site's terms of service. You are responsible for how you use this tool.

## License

DownloadDeck is released under the [MIT License](LICENSE). Bundled third-party components keep their own licenses; see [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
