"""Ventana del manual de usuario (lee manual/MANUAL.md)."""
from __future__ import annotations

import os

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QPalette, QTextDocument
from PySide6.QtWidgets import QDialog, QHBoxLayout, QTextBrowser, QVBoxLayout

from . import theme as T
from .ui_common import button

MANUAL_DIR = os.path.join(os.path.dirname(__file__), "manual")
MANUAL = os.path.join(MANUAL_DIR, "MANUAL.md")

CSS = f"""
body {{ color: #e6e6e6; font-family: 'Inter','Segoe UI',sans-serif; font-size: 14px; }}
h1 {{ font-size: 26px; font-weight: 700; margin-top: 4px; }}
h2 {{ font-size: 19px; font-weight: 650; margin-top: 26px; border-bottom: 1px solid #333; }}
h3 {{ font-size: 15px; font-weight: 650; margin-top: 18px; }}
a {{ color: {T.C_Y}; }}
code {{ font-family: 'Cascadia Mono','Consolas',monospace; color: #d4c88a; }}
pre {{ background: #101010; padding: 8px; }}
th {{ background: #1c1c1c; color: #aaaaaa; font-weight: 600; }}
td, th {{ padding: 4px 8px; }}
blockquote {{ color: #bbbbbb; background: #1d1d1d; }}
"""


class ManualDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Manual de usuario — GUI Beatrix")
        self.resize(980, 760)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 10)
        self.tb = QTextBrowser()
        self.tb.setOpenExternalLinks(True)
        pal = self.tb.palette()
        pal.setColor(QPalette.Link, QColor(T.C_Y))
        pal.setColor(QPalette.LinkVisited, QColor(T.C_E))
        self.tb.setPalette(pal)
        self.tb.document().setDefaultStyleSheet(CSS)
        self.tb.setSearchPaths([MANUAL_DIR])
        if os.path.exists(MANUAL):
            self.tb.setSource(QUrl.fromLocalFile(MANUAL), QTextDocument.MarkdownResource)
        else:
            self.tb.setMarkdown("# Manual\n\nNo se encontró `manual/MANUAL.md`.")
        v.addWidget(self.tb, 1)
        h = QHBoxLayout()
        h.setContentsMargins(12, 0, 12, 0)
        h.addWidget(button("Inicio", "ghost", slot=lambda: self.tb.setSource(QUrl.fromLocalFile(MANUAL),
                                                                            QTextDocument.MarkdownResource)))
        h.addWidget(button("◀ Atrás", "ghost", slot=self.tb.backward))
        h.addStretch(1)
        h.addWidget(button("Cerrar", "primary", slot=self.close))
        v.addLayout(h)
