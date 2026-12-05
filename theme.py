"""Light / dark themes with an accent colour, applied app-wide (Fusion + palette + QSS)."""
from __future__ import annotations

import os
import tempfile

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

ACCENTS = {
    "Green": "#22a35a", "Blue": "#3b82f6", "Purple": "#8b5cf6",
    "Orange": "#f97316", "Pink": "#ec4899", "Teal": "#14b8a6",
}
THEMES = ["System", "Light", "Dark"]

LIGHT = dict(bg="#f4f6f9", panel="#ffffff", alt="#f8fafc", text="#1c2430", muted="#6b7785",
             border="#dde3ea", hover="#e9eef5", input="#ffffff", track="#e6ebf1")
DARK = dict(bg="#16191f", panel="#1d2128", alt="#21262e", text="#e6e9ee", muted="#8d97a5",
            border="#2e343e", hover="#2a313b", input="#232831", track="#2a3039")

# what the rest of the UI reads to paint custom widgets
current = {"dark": False, "accent": ACCENTS["Green"], **LIGHT}
_system_dark: bool | None = None


def accent() -> QColor:
    return QColor(current["accent"])


def is_dark() -> bool:
    return current["dark"]


def _icons(text_col: str) -> dict:
    """Small SVGs the stylesheet needs (check mark, combo arrow)."""
    d = os.path.join(tempfile.gettempdir(), "DownloadDeck-theme")
    os.makedirs(d, exist_ok=True)
    files = {
        "check": '<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 14 14">'
                 '<path d="M3 7.4l2.6 2.6L11 4.4" fill="none" stroke="white" stroke-width="2" '
                 'stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "arrow": '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="6" viewBox="0 0 10 6">'
                 f'<path d="M1 1l4 4 4-4" fill="none" stroke="{text_col}" stroke-width="1.6" '
                 'stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "right": '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20">'
                 f'<path d="M8.5 6.5l3.5 3.5-3.5 3.5" fill="none" stroke="{text_col}" stroke-width="1.6" '
                 'stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "down": '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20">'
                f'<path d="M6.5 8.5l3.5 3.5 3.5-3.5" fill="none" stroke="{text_col}" stroke-width="1.6" '
                'stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "up": '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="6" viewBox="0 0 10 6">'
              f'<path d="M1 5l4-4 4 4" fill="none" stroke="{text_col}" stroke-width="1.6" '
              'stroke-linecap="round" stroke-linejoin="round"/></svg>',
    }
    out = {}
    for name, svg in files.items():
        path = os.path.join(d, f"{name}-{text_col.lstrip('#')}-2.svg")
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as f:
                f.write(svg)
        out[name] = path.replace("\\", "/")
    return out


def apply(app: QApplication, mode: str = "System", accent_name: str = "Green"):
    global _system_dark
    hints = app.styleHints()
    if _system_dark is None:                      # remember Windows' own choice once
        _system_dark = hints.colorScheme() == Qt.ColorScheme.Dark
    dark = _system_dark if mode not in ("Light", "Dark") else mode == "Dark"
    c = DARK if dark else LIGHT
    acc = ACCENTS.get(accent_name, ACCENTS["Green"])
    current.update(c, dark=dark, accent=acc)
    hints.setColorScheme(Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Light)
    app.setStyle("Fusion")

    pal = QPalette()
    for role, col in ((QPalette.Window, c["bg"]), (QPalette.WindowText, c["text"]),
                      (QPalette.Base, c["panel"]), (QPalette.AlternateBase, c["alt"]),
                      (QPalette.Text, c["text"]), (QPalette.Button, c["panel"]),
                      (QPalette.ButtonText, c["text"]), (QPalette.ToolTipBase, c["panel"]),
                      (QPalette.ToolTipText, c["text"]), (QPalette.PlaceholderText, c["muted"]),
                      (QPalette.Highlight, acc), (QPalette.HighlightedText, "#ffffff"),
                      (QPalette.Link, acc), (QPalette.Mid, c["border"]), (QPalette.Midlight, c["hover"])):
        pal.setColor(role, QColor(col))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(c["muted"]))
    app.setPalette(pal)

    a = QColor(acc)
    acc_hover = a.lighter(112).name()
    acc_soft = QColor(a.red(), a.green(), a.blue(), 60 if dark else 40)
    ic = _icons(c["muted"])
    soft = f"rgba({acc_soft.red()},{acc_soft.green()},{acc_soft.blue()},{acc_soft.alpha()})"
    app.setStyleSheet(f"""
    * {{ font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 9.5pt; }}
    QMainWindow, QDialog {{ background: {c['bg']}; }}
    QToolBar {{ background: {c['bg']}; border: none; padding: 6px 8px; spacing: 4px; }}
    QToolBar QToolButton {{ border: 1px solid transparent; border-radius: 10px; padding: 4px 8px;
                           min-width: 70px; color: {c['text']}; }}
    QToolBar QToolButton:hover {{ background: {c['hover']}; border-color: {c['border']}; }}
    QToolBar QToolButton:pressed {{ background: {soft}; }}
    QToolBar QToolButton:disabled {{ color: {c['muted']}; }}
    QMenuBar {{ background: {c['bg']}; }}
    QMenuBar::item {{ padding: 4px 10px; border-radius: 6px; }}
    QMenuBar::item:selected {{ background: {c['hover']}; }}
    QMenu {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 4px; }}
    QMenu::item {{ padding: 6px 22px 6px 22px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {soft}; color: {c['text']}; }}
    QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 8px; }}
    QTreeWidget, QTableView, QListWidget, QTreeView {{ background: {c['panel']}; border: 1px solid {c['border']};
        border-radius: 10px; outline: 0; }}
    QTableView {{ alternate-background-color: {c['alt']}; selection-background-color: {soft};
        selection-color: {c['text']}; }}
    QTableView::item {{ padding: 0 6px; border: none; }}
    QTableView::item:selected {{ background: {soft}; color: {c['text']}; }}
    QTreeWidget::item, QTreeView::item, QListWidget::item {{ padding: 4px 2px; border-radius: 6px; }}
    QTreeWidget::item:selected, QTreeView::item:selected, QListWidget::item:selected {{
        background: {soft}; color: {c['text']}; }}
    QTreeWidget::item:hover, QTreeView::item:hover, QListWidget::item:hover {{ background: {c['hover']}; }}
    QHeaderView::section {{ background: {c['panel']}; color: {c['muted']}; border: none;
        border-bottom: 1px solid {c['border']}; padding: 6px 6px; font-weight: 600; }}
    QHeaderView {{ background: {c['panel']}; border: none; border-top-left-radius: 10px; }}
    QTableCornerButton::section {{ background: {c['panel']}; border: none; }}
    QPushButton {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']};
        border-radius: 8px; padding: 6px 14px; min-height: 18px; }}
    QPushButton:hover {{ background: {c['hover']}; }}
    QPushButton:pressed {{ background: {soft}; }}
    QPushButton:default {{ background: {acc}; color: white; border-color: {acc}; }}
    QPushButton:default:hover {{ background: {acc_hover}; }}
    QPushButton:disabled {{ color: {c['muted']}; background: {c['bg']}; }}
    QLineEdit, QSpinBox, QComboBox, QTimeEdit, QPlainTextEdit, QTextEdit {{ background: {c['input']};
        color: {c['text']}; border: 1px solid {c['border']}; border-radius: 7px; padding: 4px 7px;
        selection-background-color: {acc}; selection-color: white; }}
    QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QTimeEdit:focus, QPlainTextEdit:focus {{
        border: 1px solid {acc}; }}
    QComboBox::drop-down {{ border: none; width: 24px; }}
    QComboBox::down-arrow {{ image: url({ic['arrow']}); width: 10px; height: 6px; }}
    QSpinBox::up-button, QSpinBox::down-button, QTimeEdit::up-button, QTimeEdit::down-button {{ width: 16px;
        border: none; }}
    QSpinBox::up-arrow, QTimeEdit::up-arrow {{ image: url({ic['up']}); width: 8px; height: 5px; }}
    QSpinBox::down-arrow, QTimeEdit::down-arrow {{ image: url({ic['arrow']}); width: 8px; height: 5px; }}
    QComboBox QAbstractItemView {{ background: {c['panel']}; border: 1px solid {c['border']};
        selection-background-color: {soft}; selection-color: {c['text']}; }}
    QCheckBox, QRadioButton {{ spacing: 8px; }}
    QCheckBox::indicator, QTreeView::indicator, QListWidget::indicator, QTableView::indicator {{
        width: 16px; height: 16px; border-radius: 5px; border: 1.5px solid {c['muted']}; background: {c['input']}; }}
    QCheckBox::indicator:hover {{ border-color: {acc}; }}
    QCheckBox::indicator:checked, QTreeView::indicator:checked, QListWidget::indicator:checked,
    QTableView::indicator:checked {{ background: {acc}; border-color: {acc}; image: url({ic['check']}); }}
    QRadioButton::indicator {{ width: 15px; height: 15px; border-radius: 8px; border: 1.5px solid {c['muted']};
        background: {c['input']}; }}
    QRadioButton::indicator:checked {{ border: 5px solid {acc}; background: white; }}
    QTreeView {{ show-decoration-selected: 0; }}
    QTreeView::branch {{ background: transparent; }}
    QTreeView::branch:selected {{ background: transparent; }}
    QTreeView::branch:has-children:closed {{ image: url({ic['right']}); }}
    QTreeView::branch:has-children:open {{ image: url({ic['down']}); }}
    QGroupBox {{ border: 1px solid {c['border']}; border-radius: 10px; margin-top: 14px; padding-top: 8px; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {c['muted']}; }}
    QTabWidget::pane {{ border: 1px solid {c['border']}; border-radius: 10px; background: {c['panel']}; top: -1px; }}
    QTabBar::tab {{ background: transparent; color: {c['muted']}; padding: 7px 14px; border: none;
        border-bottom: 2px solid transparent; }}
    QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 2px solid {acc}; }}
    QTabBar::tab:hover {{ color: {c['text']}; }}
    QProgressBar {{ background: {c['track']}; border: none; border-radius: 5px; text-align: center;
        color: {c['text']}; min-height: 14px; }}
    QProgressBar::chunk {{ background: {acc}; border-radius: 5px; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
    QScrollBar::handle {{ background: {c['border']}; border-radius: 4px; min-height: 24px; min-width: 24px; }}
    QScrollBar::handle:hover {{ background: {c['muted']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QSplitter::handle {{ background: transparent; width: 6px; }}
    QStatusBar {{ background: {c['bg']}; color: {c['muted']}; }}
    QStatusBar::item {{ border: none; }}
    QToolTip {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']};
        border-radius: 6px; padding: 4px 6px; }}
    QLabel#muted {{ color: {c['muted']}; }}
    QLabel#title {{ font-size: 13pt; font-weight: 600; }}
    """)
