"""Tema oscuro tomado de ORION Edu Platform (src/styles/theme-dark.css,
"Neutral Graphite"): 3 niveles de fondo, texto al ~90/72/52 %, bordes tenues."""

BG_BASE = "#141414"
BG_SURFACE = "#202020"
BG_ELEVATED = "#272727"
TEXT = "#e6e6e6"
TEXT_2 = "rgba(230,230,230,0.72)"
TEXT_MUTED = "rgba(230,230,230,0.52)"
TEXT_DIM = "rgba(230,230,230,0.36)"
# Equivalentes opacos (para HTML de Qt, que no entiende rgba)
H_TEXT_2 = "#ababab"
H_MUTED = "#818181"
H_DIM = "#5c5c5c"
BORDER_SOFT = "rgba(180,180,180,0.13)"
BORDER = "rgba(180,180,180,0.17)"
HOVER = "rgba(180,180,180,0.05)"
ACTIVE = "rgba(180,180,180,0.09)"
ACCENT = "#cbcbcb"
ACCENT_HOVER = "#a8a8a8"
ACCENT_FG = "#141414"
OK = "#4ade80"
WARN = "#d4a070"
ERR = "#f87171"

# Colores de las curvas (paleta de código de ORION)
C_REF = "#cbcbcb"   # referencia: gris claro, punteada
C_Y = "#7da8e0"     # salida y: azul
C_U = "#d4a070"     # entrada u: ámbar
C_E = "#c4a0e8"     # error: violeta

FONT = '"Inter", "Segoe UI", -apple-system, "Helvetica Neue", Arial, sans-serif'
MONO = '"JetBrains Mono", "Cascadia Mono", Consolas, "Menlo", monospace'

import os as _os
_CHECK = _os.path.join(_os.path.dirname(__file__), "check.svg").replace("\\", "/")

QSS = f"""
* {{ font-family: {FONT}; font-size: 13px; color: {TEXT}; }}
QMainWindow, QWidget#root {{ background: {BG_BASE}; }}
QWidget {{ background: transparent; }}
QToolTip {{ background: {BG_ELEVATED}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px 6px; }}

/* Top bar */
QFrame#topbar {{ background: {BG_BASE}; border-bottom: 1px solid {BORDER_SOFT}; }}
QLabel#brand {{ font-size: 15px; font-weight: 600; letter-spacing: 0.3px; }}
QLabel#brandSub {{ color: {TEXT_MUTED}; font-size: 12px; }}
QLabel#pill {{ background: {BG_SURFACE}; border: 1px solid {BORDER}; border-radius: 11px;
              padding: 0 12px; color: {TEXT_2}; font-size: 12px; min-height: 24px; max-height: 24px; }}

/* Sidebar & cards */
QFrame#sidebar {{ background: {BG_BASE}; border-right: 1px solid {BORDER_SOFT}; }}
QFrame#card {{ background: {BG_SURFACE}; border: 1px solid {BORDER_SOFT}; border-radius: 10px; }}
QLabel#cardTitle {{ color: {TEXT_MUTED}; font-size: 11px; font-weight: 600;
                   letter-spacing: 0.8px; text-transform: uppercase; }}
QLabel#muted {{ color: {TEXT_MUTED}; font-size: 12px; }}
QLabel#statVal {{ font-family: {MONO}; font-size: 18px; font-weight: 600; }}
QLabel#statKey {{ color: {TEXT_MUTED}; font-size: 11px; }}

/* Inputs */
QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit {{
    background: {BG_BASE}; border: 1px solid {BORDER}; border-radius: 7px;
    padding: 5px 8px; min-height: 18px; selection-background-color: {ACTIVE};
}}
QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover, QLineEdit:hover {{ border-color: rgba(180,180,180,0.28); }}
QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus, QLineEdit:focus {{ border-color: rgba(203,203,203,0.55); }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{ background: {BG_ELEVATED}; border: 1px solid {BORDER};
    selection-background-color: {ACTIVE}; outline: none; padding: 4px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 0; border: none; }}

/* Buttons */
QPushButton {{ background: {BG_SURFACE}; border: 1px solid {BORDER}; border-radius: 7px;
              padding: 6px 12px; color: {TEXT}; }}
QPushButton:hover {{ background: {BG_ELEVATED}; }}
QPushButton:pressed {{ background: {ACTIVE}; }}
QPushButton:disabled {{ color: {TEXT_DIM}; border-color: {BORDER_SOFT}; }}
QPushButton:checked {{ background: {ACCENT}; color: {ACCENT_FG}; border-color: {ACCENT}; }}
QPushButton#primary {{ background: {ACCENT}; color: {ACCENT_FG}; border-color: {ACCENT}; font-weight: 600; }}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#danger {{ background: rgba(248,113,113,0.10); color: {ERR}; border-color: rgba(248,113,113,0.35); font-weight: 600; }}
QPushButton#danger:hover {{ background: rgba(248,113,113,0.18); }}
QPushButton#ghost {{ background: transparent; border-color: transparent; color: {TEXT_2}; padding: 4px 8px; }}
QPushButton#ghost:hover {{ background: {HOVER}; color: {TEXT}; }}
QPushButton#ghost:checked {{ background: {ACTIVE}; color: {TEXT}; }}
QPushButton#seg {{ border-radius: 0; padding: 6px 10px; }}
QPushButton#segL {{ border-top-right-radius: 0; border-bottom-right-radius: 0; padding: 6px 10px; }}
QPushButton#segR {{ border-top-left-radius: 0; border-bottom-left-radius: 0; padding: 6px 10px; border-left: none; }}
QPushButton#pad {{ font-size: 16px; min-width: 46px; min-height: 40px; padding: 0; border-radius: 9px; }}

QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}

QCheckBox {{ color: {TEXT_2}; spacing: 6px; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {BORDER}; border-radius: 4px; background: {BG_BASE}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url({_CHECK}); }}

QPlainTextEdit#console {{ background: {BG_BASE}; border: 1px solid {BORDER_SOFT}; border-radius: 8px;
    font-family: {MONO}; font-size: 12px; color: {TEXT_2}; padding: 4px; }}

QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 4px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; }}
QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 4px; }}
QSplitter::handle {{ background: {BORDER_SOFT}; }}

/* Tabs */
QTabWidget::pane {{ border: none; top: -1px; }}
QTabBar {{ qproperty-drawBase: 0; }}
QTabBar::tab {{ background: transparent; color: {TEXT_2}; padding: 8px 14px; margin-right: 2px;
               border: none; border-bottom: 2px solid transparent; font-weight: 500; }}
QTabBar::tab:hover {{ color: {TEXT}; background: {HOVER}; border-radius: 6px; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}

/* Tablas y listas */
QTableWidget, QListWidget, QTreeWidget {{ background: {BG_SURFACE}; border: 1px solid {BORDER_SOFT};
    border-radius: 8px; gridline-color: {BORDER_SOFT}; alternate-background-color: #242424;
    selection-background-color: rgba(203,203,203,0.16); selection-color: {TEXT}; outline: none; }}
QListWidget::item {{ padding: 8px 10px; border-bottom: 1px solid {BORDER_SOFT}; }}
QListWidget::item:selected {{ background: rgba(203,203,203,0.14); }}
QHeaderView::section {{ background: {BG_BASE}; color: {TEXT_MUTED}; border: none;
    border-bottom: 1px solid {BORDER_SOFT}; padding: 6px 8px; font-size: 11px; font-weight: 600; }}
QTableCornerButton::section {{ background: {BG_BASE}; border: none; }}
QTableWidget QLineEdit, QTableWidget QComboBox, QTableWidget QDoubleSpinBox {{ border-radius: 4px; padding: 2px 6px; }}

QProgressBar {{ background: {BG_BASE}; border: 1px solid {BORDER_SOFT}; border-radius: 5px;
    height: 10px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 4px; }}

QPushButton#rec {{ background: rgba(248,113,113,0.12); color: {ERR}; border-color: rgba(248,113,113,0.40);
    font-weight: 600; }}
QPushButton#rec:hover {{ background: rgba(248,113,113,0.20); }}
QPushButton#rec:checked {{ background: {ERR}; color: #141414; border-color: {ERR}; }}
QPushButton#play {{ background: rgba(74,222,128,0.10); color: {OK}; border-color: rgba(74,222,128,0.35); font-weight: 600; }}
QPushButton#play:hover {{ background: rgba(74,222,128,0.18); }}
QPushButton#seg3 {{ border-radius: 0; padding: 6px 8px; border-left: none; }}

QLabel#recPill {{ background: rgba(248,113,113,0.14); color: {ERR}; border: 1px solid rgba(248,113,113,0.4);
    border-radius: 11px; padding: 0 10px; min-height: 22px; max-height: 22px; font-weight: 600; font-size: 12px; }}
QLabel#playPill {{ background: rgba(74,222,128,0.12); color: {OK}; border: 1px solid rgba(74,222,128,0.35);
    border-radius: 11px; padding: 0 10px; min-height: 22px; max-height: 22px; font-weight: 600; font-size: 12px; }}
QLabel#chip {{ background: {BG_BASE}; border: 1px solid {BORDER_SOFT}; border-radius: 6px; padding: 3px 6px;
    font-size: 11px; color: {TEXT_2}; }}
QLabel#h2 {{ font-size: 15px; font-weight: 600; }}
QLabel#big {{ font-size: 40px; font-weight: 700; }}

QDialog, QMessageBox, QInputDialog {{ background: {BG_SURFACE}; }}
QTextBrowser {{ background: {BG_BASE}; border: none; padding: 8px 18px; }}
QMenu {{ background: {BG_ELEVATED}; border: 1px solid {BORDER}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 5px; }}
QMenu::item:selected {{ background: {ACTIVE}; }}
"""
