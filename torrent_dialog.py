"""Window for a torrent / magnet link: pick files and where to save them."""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

import torrent
from ui_common import fmt_size, tool_icon


class MetaThread(QThread):
    done = Signal(object, bytes)
    failed = Signal(str)

    def __init__(self, url, headers, mgr):
        super().__init__()
        self.url, self.headers, self.mgr = url, headers, mgr
        self.stop = threading.Event()

    def run(self):
        try:
            ti, raw = torrent.load_torrent(self.url, self.headers, stop=self.stop, mgr=self.mgr)
        except Exception as e:  # noqa: BLE001
            if not self.stop.is_set():
                self.failed.emit(str(e)[:300])
            return
        self.done.emit(ti, raw)


class TorrentDialog(QDialog):
    def __init__(self, mgr, url, headers=None, parent=None):
        super().__init__(parent)
        self.mgr, self.url, self.headers = mgr, url, headers or {}
        self.choice = None
        self.ti = None
        self.raw = b""
        self.setWindowTitle("Download torrent")
        self.setWindowIcon(tool_icon("app"))
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setMinimumSize(680, 460)
        lay = QVBoxLayout(self)

        self.title = QLabel(torrent.magnet_name(url) if url.lower().startswith("magnet:")
                            else os.path.basename(url.split("?")[0]) or "Torrent")
        self.title.setObjectName("title"); self.title.setWordWrap(True)
        self.meta = QLabel("Getting the file list..." if url.lower().startswith("magnet:")
                           else "Reading the torrent...")
        self.meta.setObjectName("muted"); self.meta.setWordWrap(True)
        lay.addWidget(self.title); lay.addWidget(self.meta)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["File", "Size"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tree.setRootIsDecorated(False)
        self.tree.itemChanged.connect(lambda *_: self._count())
        lay.addWidget(self.tree, 1)

        row = QHBoxLayout()
        sa, sn = QPushButton("Select all"), QPushButton("Select none")
        sa.clicked.connect(lambda: self._all(True)); sn.clicked.connect(lambda: self._all(False))
        self.count = QLabel()
        row.addWidget(sa); row.addWidget(sn); row.addStretch(1); row.addWidget(self.count)
        lay.addLayout(row)

        prow = QHBoxLayout()
        prow.addWidget(QLabel("Save to folder"))
        self.folder = QLineEdit(self.mgr.folder_for("General"))
        b = QPushButton("..."); b.setFixedWidth(34); b.setStyleSheet("padding:0"); b.clicked.connect(self._browse)
        prow.addWidget(self.folder, 1); prow.addWidget(b)
        lay.addLayout(prow)

        btns = QHBoxLayout(); btns.addStretch(1)
        self.later, self.start = QPushButton("Download Later"), QPushButton("Start Download")
        cancel = QPushButton("Cancel")
        for w in (self.later, self.start, cancel):
            w.setMinimumWidth(120); btns.addWidget(w)
        self.later.setEnabled(False); self.start.setEnabled(False); self.start.setDefault(True)
        self.later.clicked.connect(lambda: self._finish("later"))
        self.start.clicked.connect(lambda: self._finish("start"))
        cancel.clicked.connect(self.reject)
        lay.addLayout(btns)

        self.thread = MetaThread(url, self.headers, mgr)
        self.thread.done.connect(self._loaded); self.thread.failed.connect(self._failed)
        self.thread.start()

    def _loaded(self, ti, raw):
        self.ti, self.raw = ti, raw
        files = torrent.file_list(ti)
        self.title.setText(ti.name())
        self.meta.setText(f"{len(files)} file(s)   •   {fmt_size(ti.total_size())}")
        self.category = torrent.main_category(ti)
        if os.path.normcase(self.folder.text()) == os.path.normcase(self.mgr.folder_for("General")):
            self.folder.setText(self.mgr.folder_for(self.category))
        self.tree.blockSignals(True)
        for i, (path, size) in enumerate(files):
            parts = path.replace("\\", "/").split("/")
            shown = "/".join(parts[1:]) if len(files) > 1 and len(parts) > 1 else path
            it = QTreeWidgetItem([shown, fmt_size(size)])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked)
            it.setData(0, Qt.UserRole, (i, size))
            it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            self.tree.addTopLevelItem(it)
        self.tree.blockSignals(False)
        self._count()
        self.later.setEnabled(True); self.start.setEnabled(True)

    def _failed(self, msg):
        self.meta.setText(msg)
        self.meta.setStyleSheet("color:#e5484d;")

    def _all(self, on):
        for i in range(self.tree.topLevelItemCount()):
            self.tree.topLevelItem(i).setCheckState(0, Qt.Checked if on else Qt.Unchecked)

    def wanted(self) -> list[bool]:
        return [self.tree.topLevelItem(i).checkState(0) == Qt.Checked for i in range(self.tree.topLevelItemCount())]

    def _count(self):
        w = self.wanted()
        size = sum(self.tree.topLevelItem(i).data(0, Qt.UserRole)[1] for i, on in enumerate(w) if on)
        self.count.setText(f"{sum(w)} of {len(w)} selected   •   {fmt_size(size)}")
        ok = self.ti is not None and any(w)
        self.later.setEnabled(ok); self.start.setEnabled(ok)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Save torrent to", self.folder.text())
        if d:
            self.folder.setText(os.path.normpath(d))

    def _finish(self, choice):
        if not self.ti or not self.folder.text().strip():
            return
        self.choice = choice
        # libtorrent writes <folder>/<torrent name>; keep that exact name so "Open" finds it
        self.final_path = os.path.join(self.folder.text().strip(), self.ti.name())
        self.accept()

    def done(self, r):
        self.thread.stop.set()
        super().done(r)
