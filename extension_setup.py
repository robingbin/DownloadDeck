"""Browser extension setup assistant: finds installed browsers, opens each one's Extensions
page, and lets the user drag the extension folder straight onto it. Shows a live tick per
browser once the extension is installed and connected."""
from __future__ import annotations

import os
import subprocess

from PySide6.QtCore import QMimeData, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDrag, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
                               QWidget)

import native_reg
import theme
from ui_common import tool_icon

# name: (exe names to look up, extensions page, how the page is opened)
BROWSERS = {
    "Chrome": (["chrome.exe"], "chrome://extensions"),
    "Edge": (["msedge.exe"], "edge://extensions"),
    "Brave": (["brave.exe"], "brave://extensions"),
    "Opera": (["opera.exe", "launcher.exe"], "opera://extensions"),
    "Vivaldi": (["vivaldi.exe"], "vivaldi://extensions"),
    "Firefox": (["firefox.exe"], "about:addons"),
}
FALLBACK_PATHS = {
    "Chrome": [r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
               r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"],
    "Edge": [r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
             r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"],
    "Brave": [r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe",
              r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"],
    "Opera": [r"%LOCALAPPDATA%\Programs\Opera\launcher.exe", r"%LOCALAPPDATA%\Programs\Opera GX\launcher.exe"],
    "Vivaldi": [r"%LOCALAPPDATA%\Vivaldi\Application\vivaldi.exe", r"%ProgramFiles%\Vivaldi\Application\vivaldi.exe"],
    "Firefox": [r"%ProgramFiles%\Mozilla Firefox\firefox.exe", r"%ProgramFiles(x86)%\Mozilla Firefox\firefox.exe"],
}
FIREFOX_ADDON_URL = ""      # addons.mozilla.org page, once published


def find_exe(name):
    import winreg
    for exe in BROWSERS[name][0]:
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{exe}") as k:
                    path = winreg.QueryValueEx(k, "")[0].strip('"')
                    if os.path.isfile(path):
                        return path
            except OSError:
                pass
    for p in FALLBACK_PATHS.get(name, []):
        p = os.path.expandvars(p)
        if os.path.isfile(p):
            return p
    return None


def is_installed(name) -> bool:
    if name == "Firefox":
        return native_reg.firefox_installed()
    return bool(native_reg.installed_ids(name))


class DragTile(QFrame):
    """Drag this onto the browser's Extensions page to load the extension folder."""

    def __init__(self, folder):
        super().__init__()
        self.folder = folder
        self.setCursor(Qt.OpenHandCursor)
        self.setFixedHeight(92)
        self.setToolTip("Drag me onto the browser's Extensions page")

    def paintEvent(self, _):
        c = theme.current
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(2, 2, -2, -2)
        pen = QPen(theme.accent(), 2, Qt.DashLine); p.setPen(pen)
        p.setBrush(QColor(c["panel"])); p.drawRoundedRect(r, 14, 14)
        tool_icon("app").paint(p, 22, (self.height() - 48) // 2, 48, 48)
        p.setPen(QColor(c["text"]))
        f = p.font(); f.setBold(True); f.setPointSizeF(11); p.setFont(f)
        p.drawText(r.adjusted(86, 18, -10, 0), Qt.AlignLeft | Qt.AlignTop, "DownloadDeck extension")
        f.setBold(False); f.setPointSizeF(9); p.setFont(f); p.setPen(QColor(c["muted"]))
        p.drawText(r.adjusted(86, 44, -10, 0), Qt.AlignLeft | Qt.AlignTop,
                   "Drag this box onto the browser's Extensions page  →")

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(self.folder)])
        drag = QDrag(self)
        drag.setMimeData(md)
        pm = QPixmap(self.size()); pm.fill(Qt.transparent); self.render(pm)
        drag.setPixmap(pm.scaled(QSize(260, 70), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        drag.exec(Qt.CopyAction)


class ExtensionSetupDialog(QDialog):
    def __init__(self, ext_dir, parent=None):
        super().__init__(parent)
        self.ext_dir = ext_dir
        self.setWindowTitle("Set up the browser extension")
        self.setWindowIcon(tool_icon("app"))
        self.setMinimumWidth(640)
        lay = QVBoxLayout(self)
        t = QLabel("Connect your browser"); t.setObjectName("title")
        sub = QLabel("The extension sends downloads to DownloadDeck and adds the download button on videos. "
                     "Pick your browser:")
        sub.setObjectName("muted"); sub.setWordWrap(True)
        lay.addWidget(t); lay.addWidget(sub)

        self.grid = QGridLayout(); self.grid.setHorizontalSpacing(12); self.grid.setVerticalSpacing(8)
        self.rows = {}
        found = [(n, find_exe(n)) for n in BROWSERS]
        found = [(n, p) for n, p in found if p] or [("Chrome", None)]
        for i, (name, exe) in enumerate(found):
            nm = QLabel(f"<b>{name}</b>")
            st = QLabel(); st.setMinimumWidth(170)
            btn = QPushButton("Set up"); btn.setAutoDefault(False)
            btn.clicked.connect(lambda _=False, n=name, x=exe: self._setup(n, x))
            self.grid.addWidget(nm, i, 0); self.grid.addWidget(st, i, 1); self.grid.addWidget(btn, i, 2)
            self.rows[name] = (st, btn, exe)
        self.grid.setColumnStretch(1, 1)
        lay.addLayout(self.grid)

        self.steps = QWidget(); sl = QVBoxLayout(self.steps); sl.setContentsMargins(0, 8, 0, 0)
        self.steps_title = QLabel(); self.steps_title.setObjectName("title")
        self.steps_text = QLabel(); self.steps_text.setWordWrap(True); self.steps_text.setTextFormat(Qt.RichText)
        self.tile = DragTile(ext_dir)
        row = QHBoxLayout()
        self.reopen = QPushButton("Open the Extensions page again"); self.reopen.setAutoDefault(False)
        self._target = (None, None)
        self.reopen.clicked.connect(lambda: self._open(*self._target))
        folder_btn = QPushButton("Show the folder"); folder_btn.setAutoDefault(False)
        folder_btn.clicked.connect(lambda: subprocess.Popen(["explorer", os.path.normpath(ext_dir)]))
        row.addWidget(self.reopen); row.addWidget(folder_btn); row.addStretch(1)
        sl.addWidget(self.steps_title); sl.addWidget(self.steps_text); sl.addWidget(self.tile); sl.addLayout(row)
        self.steps.setVisible(False)
        lay.addWidget(self.steps)

        foot = QHBoxLayout()
        note = QLabel("Already set up? Each browser shows a green tick here once it's connected.")
        note.setObjectName("muted"); note.setWordWrap(True)
        close = QPushButton("Done"); close.setDefault(True); close.clicked.connect(self.accept)
        foot.addWidget(note, 1); foot.addWidget(close)
        lay.addLayout(foot)

        self._current = None
        self._refresh()
        self.timer = QTimer(self, interval=1500, timeout=self._refresh)
        self.timer.start()

    def _refresh(self):
        for name, (st, btn, _exe) in self.rows.items():
            ok = is_installed(name)
            st.setText("✓  Installed" if ok else "Not set up yet")
            st.setStyleSheet(f"color:{'#22a35a' if ok else theme.current['muted']};"
                             + ("font-weight:600;" if ok else ""))
            btn.setText("Set up again" if ok else "Set up")
        if self._current and is_installed(self._current):
            self.steps_title.setText(f"✓  {self._current} is connected")
            self.steps_text.setText("All done. Refresh any tabs that were already open, then hover over a video "
                                    "to see the download button.")
            self.tile.setVisible(False)
            try:
                import native_reg as nr
                nr.register()            # let the browser talk to the app straight away
            except Exception:  # noqa: BLE001
                pass

    def _open(self, name, exe):
        if not name or not exe:
            return
        page = BROWSERS[name][1]
        if name == "Firefox":
            target = os.path.join(os.path.dirname(self.ext_dir), "downloaddeck-firefox.xpi")
            page = target if os.path.isfile(target) else (FIREFOX_ADDON_URL or page)
        subprocess.Popen([exe, page])

    def _setup(self, name, exe):
        self._current = name
        self.steps.setVisible(True)
        self.tile.setVisible(name != "Firefox")
        self.steps_title.setText(f"Set up in {name}")
        self._target = (name, exe)
        if name == "Firefox":
            self.steps_text.setText(
                "Firefox only allows add-ons signed by Mozilla. A Firefox window opens with the DownloadDeck "
                "add-on: click <b>Add</b>, then <b>Okay</b>.<br>If it doesn't open, the Firefox add-on isn't "
                "available in this version yet: use Chrome, Edge, Brave, Opera or Vivaldi for now.")
        else:
            self.steps_text.setText(
                f"{name}'s Extensions page just opened.<ol style='margin-left:-20px'>"
                "<li>Turn on <b>Developer mode</b> (a switch at the top-right or in the sidebar).</li>"
                "<li>Drag the box below onto that page and let go.</li>"
                "<li>Click the puzzle icon 🧩 in the toolbar and pin <b>DownloadDeck Integration</b>.</li></ol>")
        self._open(name, exe)
        self.adjustSize()

    def done(self, r):
        self.timer.stop()
        super().done(r)
