"""Site grabber: list every downloadable file linked from a page (optionally one level deeper)
and add the ticked ones to the queue."""
from __future__ import annotations

import os
import re
import threading
import urllib.parse
from html.parser import HTMLParser

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

import engine
from ui_common import tool_icon

TYPES = {
    "Images": {"jpg", "jpeg", "png", "gif", "webp", "bmp", "svg", "avif", "tif", "tiff", "ico", "heic"},
    "Video": {"mp4", "mkv", "webm", "avi", "mov", "wmv", "flv", "m4v", "mpg", "mpeg", "3gp", "ts", "m3u8"},
    "Music": {"mp3", "m4a", "aac", "flac", "wav", "ogg", "opus", "wma"},
    "Documents": {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "csv", "epub", "odt", "rtf"},
    "Archives": {"zip", "rar", "7z", "tar", "gz", "bz2", "xz", "iso", "torrent"},
    "Programs": {"exe", "msi", "apk", "dmg", "deb", "rpm", "appimage", "msix", "bat"},
}
ALL_KNOWN = set().union(*TYPES.values())


def ext_of(url: str) -> str:
    path = urllib.parse.urlsplit(url).path
    name = urllib.parse.unquote(path.rsplit("/", 1)[-1])
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def name_of(url: str) -> str:
    path = urllib.parse.urlsplit(url).path.rstrip("/")
    return engine.sanitize(urllib.parse.unquote(path.rsplit("/", 1)[-1])) or "download"


def kind_of(url: str) -> str:
    e = ext_of(url)
    for k, exts in TYPES.items():
        if e in exts:
            return k
    return "Other"


class _Links(HTMLParser):
    ATTRS = {"href", "src", "data-src", "data-original", "poster", "content", "data-href", "data-url"}

    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.links, self.pages = base, [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "base" and a.get("href"):
            self.base = urllib.parse.urljoin(self.base, a["href"])
        for k, v in attrs:
            if not v:
                continue
            if k in ("srcset", "data-srcset"):
                for part in v.split(","):
                    u = part.strip().split(" ")[0]
                    if u:
                        self.links.append(urllib.parse.urljoin(self.base, u))
            elif k in self.ATTRS and (k != "content" or tag == "meta"):
                u = urllib.parse.urljoin(self.base, v.strip())
                if u.startswith(("http://", "https://")):
                    self.links.append(u)
                    if tag == "a" and k == "href":
                        self.pages.append(u)


def scan(url, headers=None, depth=0, stop: threading.Event | None = None, progress=None, extra_links=()):
    """Return {file_url: referrer_page} for every file-looking link (depth 0 = this page only,
    1 = also pages it links to on the same site)."""
    import requests
    s = requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) DownloadDeck"})
    s.headers.update(headers or {})
    host = urllib.parse.urlsplit(url).hostname
    found: dict[str, str] = {}
    for u in extra_links:                    # links the browser already saw (JS-built pages)
        if ext_of(u) in ALL_KNOWN:
            found.setdefault(u.split("#")[0], url)
    seen, todo = set(), [(url, 0)]
    pages_done = 0
    while todo and not (stop and stop.is_set()):
        page, d = todo.pop(0)
        page = page.split("#")[0]
        if page in seen or pages_done >= 60:
            continue
        seen.add(page)
        try:
            r = s.get(page, timeout=20)
            ctype = r.headers.get("Content-Type", "")
            if "html" not in ctype:
                continue
            html = r.text[:5_000_000]
        except requests.RequestException:
            continue
        pages_done += 1
        if progress:
            progress(f"Scanned {pages_done} page(s), found {len(found)} file(s)...")
        p = _Links(r.url)
        try:
            p.feed(html)
        except Exception:  # noqa: BLE001
            pass
        # direct media URLs inside scripts / JSON (common on galleries)
        for m in re.finditer(r'https?:\\?/\\?/[^\s"\'<>]+?\.(?:' + "|".join(sorted(ALL_KNOWN)) + r')\b', html, re.I):
            p.links.append(m.group(0).replace("\\/", "/"))
        for link in p.links:
            link = link.split("#")[0]
            if ext_of(link) in ALL_KNOWN:
                found.setdefault(link, page)
        if d < depth:
            for nxt in p.pages:
                if urllib.parse.urlsplit(nxt).hostname == host and ext_of(nxt) in ("", "html", "htm", "php", "asp", "aspx"):
                    todo.append((nxt, d + 1))
    return found


class ScanThread(QThread):
    done = Signal(dict)
    status = Signal(str)

    def __init__(self, url, headers, depth, extra):
        super().__init__()
        self.url, self.headers, self.depth, self.extra = url, headers, depth, extra
        self.stop = threading.Event()

    def run(self):
        self.done.emit(scan(self.url, self.headers, self.depth, self.stop, self.status.emit, self.extra))


class SiteGrabberDialog(QDialog):
    def __init__(self, mgr, url="", headers=None, links=(), parent=None):
        super().__init__(parent)
        self.mgr, self.headers, self.extra = mgr, headers or {}, list(links)
        self.thread = None
        self.result: list[tuple[str, str, str]] = []      # (url, path, referrer)
        self.setWindowTitle("Site Grabber")
        self.setWindowIcon(tool_icon("app"))
        self.setMinimumSize(820, 540)
        lay = QVBoxLayout(self)
        t = QLabel("Site Grabber"); t.setObjectName("title"); lay.addWidget(t)
        sub = QLabel("Lists every file linked from a web page, so you can pick what to download.")
        sub.setObjectName("muted"); lay.addWidget(sub)

        row = QHBoxLayout()
        self.url = QLineEdit(url); self.url.setPlaceholderText("https://example.com/gallery")
        self.depth = QComboBox()
        self.depth.addItem("This page only", 0); self.depth.addItem("+ pages it links to (same site)", 1)
        self.go = QPushButton("Scan"); self.go.setDefault(True)
        self.go.clicked.connect(self._scan); self.url.returnPressed.connect(self._scan)
        row.addWidget(self.url, 1); row.addWidget(self.depth); row.addWidget(self.go)
        lay.addLayout(row)

        frow = QHBoxLayout()
        self.filters = {}
        for k in list(TYPES) + ["Other"]:
            cb = QCheckBox(k); cb.setChecked(k != "Other")
            cb.toggled.connect(self._apply_filter)
            self.filters[k] = cb; frow.addWidget(cb)
        frow.addStretch(1)
        self.find = QLineEdit(); self.find.setPlaceholderText("Filter by name..."); self.find.setMaximumWidth(220)
        self.find.textChanged.connect(self._apply_filter)
        frow.addWidget(self.find)
        lay.addLayout(frow)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["File", "Type", "Address"])
        self.tree.setRootIsDecorated(False)
        self.tree.setSortingEnabled(True)
        h = self.tree.header()
        h.setSectionResizeMode(0, QHeaderView.Interactive); h.resizeSection(0, 300)
        h.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        h.setStretchLastSection(True)
        self.tree.itemChanged.connect(lambda *_: self._count())
        lay.addWidget(self.tree, 1)

        r2 = QHBoxLayout()
        sa, sn = QPushButton("Select all shown"), QPushButton("Select none")
        sa.clicked.connect(lambda: self._all(True)); sn.clicked.connect(lambda: self._all(False))
        self.info = QLabel(); self.info.setObjectName("muted")
        r2.addWidget(sa); r2.addWidget(sn); r2.addStretch(1); r2.addWidget(self.info)
        lay.addLayout(r2)

        r3 = QHBoxLayout()
        self.subfolder = QCheckBox("Save into a folder named after the site")
        self.subfolder.setChecked(True)
        self.startnow = QCheckBox("Start downloading now")
        self.startnow.setChecked(True)
        r3.addWidget(self.subfolder); r3.addWidget(self.startnow); r3.addStretch(1)
        self.add = QPushButton("Add selected to queue"); self.add.setEnabled(False)
        cancel = QPushButton("Close")
        self.add.clicked.connect(self._finish); cancel.clicked.connect(self.reject)
        r3.addWidget(self.add); r3.addWidget(cancel)
        lay.addLayout(r3)
        if url:
            self._scan()

    def _scan(self):
        u = self.url.text().strip()
        if not u.lower().startswith(("http://", "https://")):
            u = "https://" + u if u else ""
            self.url.setText(u)
        if not u:
            return
        if self.thread and self.thread.isRunning():
            self.thread.stop.set()
        self.tree.clear()
        self.go.setEnabled(False); self.info.setText("Scanning...")
        self.thread = ScanThread(u, self.headers, self.depth.currentData(), self.extra)
        self.thread.status.connect(self.info.setText)
        self.thread.done.connect(self._loaded)
        self.thread.start()

    def _loaded(self, found):
        self.go.setEnabled(True)
        self.tree.setSortingEnabled(False)
        self.tree.blockSignals(True)
        for link, ref in found.items():
            it = QTreeWidgetItem([name_of(link), kind_of(link), link])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Unchecked)
            it.setData(0, Qt.UserRole, ref)
            it.setToolTip(2, link)
            self.tree.addTopLevelItem(it)
        self.tree.blockSignals(False)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(1, Qt.AscendingOrder)
        self._apply_filter()
        if not found:
            self.info.setText("No downloadable files found on this page.")

    def _apply_filter(self):
        q = self.find.text().strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            show = self.filters[it.text(1)].isChecked() and (not q or q in it.text(0).lower())
            it.setHidden(not show)
        self._count()

    def _all(self, on):
        self.tree.blockSignals(True)
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            if not it.isHidden() or not on:
                it.setCheckState(0, Qt.Checked if on else Qt.Unchecked)
        self.tree.blockSignals(False)
        self._count()

    def _checked(self):
        return [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())
                if self.tree.topLevelItem(i).checkState(0) == Qt.Checked and not self.tree.topLevelItem(i).isHidden()]

    def _count(self):
        n = self.tree.topLevelItemCount()
        shown = sum(1 for i in range(n) if not self.tree.topLevelItem(i).isHidden())
        sel = len(self._checked())
        if n:
            self.info.setText(f"{sel} selected   •   {shown} shown of {n} found")
        self.add.setEnabled(sel > 0)

    def _finish(self):
        items = self._checked()
        site = engine.sanitize(urllib.parse.urlsplit(self.url.text()).hostname or "site")
        used = set()
        self.result = []
        for it in items:
            link, ref = it.text(2), it.data(0, Qt.UserRole)
            cat = engine.category_for(it.text(0))
            folder = self.mgr.folder_for(cat)
            if self.subfolder.isChecked():
                folder = os.path.join(folder, site)
            path = os.path.join(folder, it.text(0))
            base, ext = os.path.splitext(path)
            n = 2
            while os.path.normcase(path) in used or os.path.exists(path):
                path = f"{base} ({n}){ext}"; n += 1
            used.add(os.path.normcase(path))
            self.result.append((link, path, ref))
        if not self.result:
            QMessageBox.information(self, "Site Grabber", "Tick at least one file.")
            return
        self.accept()

    def done(self, r):
        if self.thread and self.thread.isRunning():
            self.thread.stop.set()
        super().done(r)

