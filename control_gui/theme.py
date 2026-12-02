"""Tema oscuro de ORION.

Colores: "Neutral Graphite" de ORION Edu Platform (src/styles/theme-dark.css):
3 niveles de fondo (#141414 / #202020 / #272727), texto al 90/72/52 %, bordes
grises tenues y acento gris claro.
Forma: app kit de ORION x FrED (src/lib/apps/ui/orionApp.css): tarjetas de 12 px
sin borde, píldoras para pestañas, estados y selectores; escala 18/20/13/12 px.
"""
import os as _os

_HERE = _os.path.dirname(__file__)

# ---- tokens grafito (theme-dark.css de ORION)
BG_BASE = "#141414"      # --bg-base / --bg-chrome
BG_SURFACE = "#202020"   # --bg-surface: tarjetas, escenario, gráficas
BG_ELEVATED = "#272727"  # --bg-elevated
BORDER = "#303030"       # --border-base (rgba(180,180,180,.17) sobre #141414)
BORDER_SOFT = "#2a2a2a"  # --border-soft
TEXT = "#e6e6e6"         # --text-primary
MUTED = "#adadad"        # --text-secondary (72 %)
FAINT = "#818181"        # --text-muted (52 %)
OK = "#4ade80"
WARN = "#d4a070"
ERR = "#f87171"
ACCENT = "#cbcbcb"       # --accent (gris claro)
SELECTED = "rgba(180,180,180,0.09)"  # --active-overlay
HOVER = "#232323"        # --hover-overlay

# alias usados en el resto del código
TEXT_2 = MUTED
TEXT_MUTED = MUTED
TEXT_DIM = FAINT
H_TEXT_2 = "#c8c8c8"
H_MUTED = MUTED
H_DIM = FAINT
ACCENT_FG = BG_BASE

# ---- curvas (paleta de código de ORION)
C_REF = "#cbcbcb"   # referencia: gris claro punteada
C_Y = "#7da8e0"     # salida: azul
C_U = "#d4a070"     # entrada: ámbar
C_E = "#c4a0e8"     # error / rutina: violeta

FONT = '"Inter Variable", "Inter", "Segoe UI", -apple-system, "Helvetica Neue", Arial, sans-serif'
MONO = '"JetBrains Mono", "Cascadia Mono", Consolas, "Menlo", monospace'


def _asset(name: str) -> str:
    return _os.path.join(_HERE, name).replace("\\", "/")


_CHECK = _asset("check.svg")
_CHEV = _asset("chevron.svg")

QSS = f"""
* {{ font-family: {FONT}; font-size: 13px; color: {TEXT}; }}
QMainWindow, QWidget#root, QDialog {{ background: {BG_BASE}; }}
QWidget {{ background: transparent; }}
QToolTip {{ background: {BG_ELEVATED}; color: {TEXT}; border: 1px solid {BORDER}; padding: 5px 8px; border-radius: 6px; }}

/* ---------- barra superior */
QFrame#topbar {{ background: {BG_BASE}; border-bottom: 1px solid {BORDER}; }}
QLabel#appTitle {{ font-size: 18px; font-weight: 500; }}
QLabel#device {{ color: {MUTED}; font-size: 13px; }}
QLabel#status {{ background: {BG_ELEVATED}; border-radius: 11px; padding: 0 10px; min-height: 22px; max-height: 22px;
                 font-size: 12px; font-weight: 500; }}
QLabel#meta {{ color: {MUTED}; font-size: 12px; }}
QPushButton#tab {{ background: transparent; border: none; border-radius: 8px; padding: 5px 12px;
                   font-size: 14px; color: {MUTED}; }}
QPushButton#tab:hover {{ background: {HOVER}; color: {TEXT}; }}
QPushButton#tab:checked {{ background: {SELECTED}; color: {TEXT}; }}
QPushButton#icon {{ background: transparent; border: none; border-radius: 8px; padding: 4px; min-width: 20px; min-height: 20px; }}
QPushButton#icon:hover {{ background: {HOVER}; }}
QPushButton#icon:checked {{ background: {SELECTED}; }}
QLabel#recPill {{ background: rgba(248,113,113,0.14); color: {ERR}; border-radius: 11px; padding: 0 10px;
                  min-height: 22px; max-height: 22px; font-weight: 500; font-size: 12px; }}
QLabel#playPill {{ background: rgba(74,222,128,0.12); color: {OK}; border-radius: 11px; padding: 0 10px;
                   min-height: 22px; max-height: 22px; font-weight: 500; font-size: 12px; }}
QLabel#warnPill {{ background: rgba(212,160,112,0.14); color: {WARN}; border-radius: 11px; padding: 0 10px;
                   min-height: 22px; max-height: 22px; font-weight: 500; font-size: 12px; }}

/* ---------- columna de detalle */
QFrame#detail {{ background: {BG_BASE}; border-left: 1px solid {BORDER}; }}
QFrame#estopBar {{ background: {BG_BASE}; border-top: 1px solid {BORDER}; }}
QPushButton#estop {{ background: transparent; border: none; border-radius: 8px; padding: 9px 10px; text-align: left;
                     color: {ERR}; font-size: 13px; font-weight: 500; }}
QPushButton#estop:hover {{ background: {HOVER}; }}
QPushButton#estop:pressed {{ background: rgba(248,113,113,0.16); }}

/* ---------- tarjetas, KPIs, notas */
QFrame#card {{ background: {BG_SURFACE}; border: none; border-radius: 12px; }}
QLabel#cardTitle {{ color: {MUTED}; font-size: 13px; }}
QLabel#cardMeta {{ color: {MUTED}; font-size: 12px; }}
QLabel#section {{ color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1px; }}
QFrame#kpi {{ background: {BG_SURFACE}; border-radius: 12px; }}
QLabel#kpiLabel {{ color: {MUTED}; font-size: 13px; }}
QLabel#kpiValue {{ font-size: 20px; font-weight: 500; }}
QLabel#kpiSub {{ color: {MUTED}; font-size: 12px; }}
QLabel#note {{ color: {MUTED}; font-size: 13px; }}
QLabel#muted {{ color: {MUTED}; font-size: 12px; }}
QLabel#faint {{ color: {FAINT}; font-size: 12px; }}
QLabel#h2 {{ font-size: 15px; font-weight: 500; }}
QLabel#statKey {{ color: {MUTED}; font-size: 12px; }}
QLabel#statVal {{ font-size: 20px; font-weight: 500; }}
QLabel#chip {{ background: {BG_BASE}; border: 1px solid {BORDER}; border-radius: 7px; padding: 2px 4px;
               font-size: 11px; color: {MUTED}; }}

/* ---------- botones (píldoras, como en FrED) */
QPushButton {{ background: {BG_BASE}; border: 1px solid {BORDER}; border-radius: 15px; padding: 5px 14px;
               min-height: 18px; color: {TEXT}; }}
QPushButton:hover {{ background: {HOVER}; }}
QPushButton:pressed {{ background: #2c2c2c; }}
QPushButton:disabled {{ color: {FAINT}; border-color: {BORDER_SOFT}; }}
QPushButton#primary {{ background: {TEXT}; color: {BG_BASE}; border-color: {TEXT}; font-weight: 500; }}
QPushButton#primary:hover {{ background: #a8a8a8; border-color: #a8a8a8; }}
QPushButton#primary:disabled {{ background: {BG_ELEVATED}; color: {FAINT}; border-color: {BG_ELEVATED}; }}
QPushButton#ghost {{ background: transparent; border: none; border-radius: 8px; color: {MUTED}; padding: 5px 10px; }}
QPushButton#ghost:hover {{ background: {HOVER}; color: {TEXT}; }}
QPushButton#ghost:checked {{ background: {SELECTED}; color: {TEXT}; }}
QPushButton#danger {{ color: {ERR}; }}
QPushButton#danger:hover {{ background: rgba(248,113,113,0.12); border-color: rgba(248,113,113,0.35); }}
QPushButton#rec {{ color: {ERR}; font-weight: 500; }}
QPushButton#rec:hover {{ background: rgba(248,113,113,0.12); border-color: rgba(248,113,113,0.35); }}
QPushButton#rec:checked {{ background: {ERR}; color: {BG_BASE}; border-color: {ERR}; }}
QPushButton#play {{ color: {OK}; font-weight: 500; }}
QPushButton#play:hover {{ background: rgba(74,222,128,0.10); border-color: rgba(74,222,128,0.35); }}
QPushButton#pad {{ background: {BG_BASE}; border: 1px solid {BORDER}; border-radius: 10px; padding: 0;
                   min-width: 46px; min-height: 40px; max-width: 46px; max-height: 40px; }}
QPushButton#pad:hover {{ background: {HOVER}; }}
QPushButton#pad[active="true"], QPushButton#pad:pressed {{ background: {TEXT}; border-color: {TEXT}; }}

/* segmentado (píldora dentro de píldora) */
QFrame#segmented {{ background: {BG_ELEVATED}; border-radius: 16px; }}
QPushButton#seg {{ background: transparent; border: none; border-radius: 13px; padding: 4px 10px; min-height: 18px;
                   font-size: 12px; font-weight: 500; color: {MUTED}; }}
QPushButton#seg:hover {{ color: {TEXT}; }}
QPushButton#seg:checked {{ background: {BG_BASE}; color: {TEXT}; }}

/* ---------- entradas */
QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit {{
    background: {BG_BASE}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px 8px; min-height: 20px;
    selection-background-color: rgba(203,203,203,0.25);
}}
QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover, QLineEdit:hover {{ border-color: #3a3a3a; }}
QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus, QLineEdit:focus {{ border-color: {FAINT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: url({_CHEV}); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: {BG_ELEVATED}; border: 1px solid {BORDER}; border-radius: 8px;
    selection-background-color: {SELECTED}; outline: none; padding: 4px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 0; border: none; }}

QSlider::groove:horizontal {{ height: 4px; background: {BG_ELEVATED}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {TEXT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {TEXT}; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}

QCheckBox {{ color: {MUTED}; spacing: 7px; }}
QCheckBox:hover {{ color: {TEXT}; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid #3a3a3a; border-radius: 4px; background: {BG_BASE}; }}
QCheckBox::indicator:checked {{ background: {TEXT}; border-color: {TEXT}; image: url({_CHECK}); }}
QCheckBox:disabled {{ color: {FAINT}; }}
QCheckBox::indicator:disabled {{ border-color: {BORDER}; }}
QCheckBox::indicator:checked:disabled {{ background: {FAINT}; border-color: {FAINT}; }}

/* ---------- tablas y listas */
QTableWidget, QListWidget {{ background: transparent; border: none; gridline-color: {BORDER_SOFT};
    alternate-background-color: rgba(180,180,180,0.025); selection-background-color: {SELECTED};
    selection-color: {TEXT}; outline: none; }}
QListWidget::item {{ padding: 9px 10px; border-radius: 8px; margin: 1px 0; }}
QListWidget::item:hover {{ background: {HOVER}; }}
QListWidget::item:selected {{ background: {SELECTED}; }}
QHeaderView::section {{ background: transparent; color: {MUTED}; border: none; border-bottom: 1px solid {BORDER};
    padding: 6px 8px; font-size: 12px; font-weight: 500; }}
QTableCornerButton::section {{ background: transparent; border: none; }}
QTableWidget QLineEdit, QTableWidget QComboBox {{ border-radius: 6px; padding: 2px 6px; }}

QProgressBar {{ background: {BG_ELEVATED}; border: none; border-radius: 3px; max-height: 6px; min-height: 6px;
    text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}

QPlainTextEdit#console {{ background: {BG_SURFACE}; border: none; border-radius: 10px; font-family: {MONO};
    font-size: 12px; color: {MUTED}; padding: 6px; }}
QTextBrowser {{ background: {BG_BASE}; border: none; padding: 8px 18px; }}

QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #3a3a3a; border-radius: 3px; min-height: 28px; }}
QScrollBar::handle:vertical:hover {{ background: {FAINT}; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #3a3a3a; border-radius: 3px; min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; width: 0; background: none; }}
QSplitter::handle {{ background: transparent; }}
QMenu {{ background: {BG_ELEVATED}; border: 1px solid {BORDER}; padding: 4px; border-radius: 8px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: {SELECTED}; }}
QMessageBox QLabel {{ font-size: 13px; }}
"""


def load_fonts() -> None:
    """Registra Inter (incluida en control_gui/fonts, licencia OFL)."""
    from PySide6.QtGui import QFontDatabase
    d = _os.path.join(_HERE, "fonts")
    if _os.path.isdir(d):
        for fn in sorted(_os.listdir(d)):
            if fn.lower().endswith(".ttf"):
                QFontDatabase.addApplicationFont(_os.path.join(d, fn))
