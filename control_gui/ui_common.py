"""Piezas de interfaz compartidas (equivalentes Qt del app kit de ORION)."""
from __future__ import annotations

import math

import pyqtgraph as pg
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import theme as T
from .icons import icon

AXIS_PEN = (180, 180, 180, 60)
TEXT_PEN = (173, 173, 173, 210)


def card(title: str = "", meta: str = "") -> tuple[QFrame, QVBoxLayout]:
    """Tarjeta del kit: fondo subtle, 12 px, título 13 px en gris."""
    f = QFrame(objectName="card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(14, 12, 14, 14)
    lay.setSpacing(10)
    if title or meta:
        h = QHBoxLayout()
        h.setSpacing(8)
        t = QLabel(title, objectName="cardTitle")
        h.addWidget(t)
        h.addStretch(1)
        f.meta = QLabel(meta, objectName="cardMeta")
        h.addWidget(f.meta)
        lay.addLayout(h)
        f.title = t
    return f, lay


def section(text: str) -> QLabel:
    return QLabel(text.upper(), objectName="section")


def field(label: str, w: QWidget) -> QWidget:
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(4)
    lay.addWidget(QLabel(label, objectName="muted"))
    lay.addWidget(w)
    return box


def button(text: str, kind: str = "", tip: str = "", slot=None, checkable: bool = False,
           ico: str | None = None, ico_color: str | None = None) -> QPushButton:
    b = QPushButton((" " + text) if (ico and text) else text, objectName=kind)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    if slot:
        b.clicked.connect(slot)
    if ico:
        col = ico_color or {"primary": T.BG_BASE, "danger": T.ERR, "rec": T.ERR, "play": T.OK}.get(kind, T.MUTED)
        b.setIcon(icon(ico, col))
        b.setIconSize(QSize(15, 15))
    return b


def icon_button(name: str, tip: str, slot=None, checkable: bool = False) -> QPushButton:
    b = QPushButton(objectName="icon")
    b.setIcon(icon(name, T.MUTED, 17))
    b.setIconSize(QSize(17, 17))
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    if slot:
        b.clicked.connect(slot)
    return b


def restyle(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)


def muted(text: str, wrap: bool = True) -> QLabel:
    lb = QLabel(text, objectName="muted")
    lb.setWordWrap(wrap)
    return lb


def faint(text: str, wrap: bool = True) -> QLabel:
    lb = QLabel(text, objectName="faint")
    lb.setWordWrap(wrap)
    return lb


TONE = {"ok": T.OK, "warn": T.WARN, "err": T.ERR, "idle": T.FAINT, "info": T.ACCENT}


class Note(QLabel):
    """Línea de estado del kit: punto de color + texto gris con partes en negritas."""

    def __init__(self, text: str = "", tone: str = "idle") -> None:
        super().__init__(objectName="note")
        self.setTextFormat(Qt.RichText)
        self.setWordWrap(True)
        self._last = None
        self.set(text, tone)

    def set(self, html: str, tone: str = "idle") -> None:
        if self._last == (html, tone):
            return
        self._last = (html, tone)
        c = TONE.get(tone, T.FAINT)
        self.setText(f'<span style="color:{c}; font-size:15px">●</span>&nbsp; {html}')


def b(text: str) -> str:
    return f'<span style="color:{T.TEXT}; font-weight:500">{text}</span>'


class Kpi(QFrame):
    """Lectura del kit: etiqueta 13 px, valor 20 px, sub 12 px."""

    def __init__(self, label: str, color: str | None = None, sub: str = "") -> None:
        super().__init__(objectName="kpi")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 9, 12, 10)
        lay.setSpacing(1)
        self.label = QLabel(label, objectName="kpiLabel")
        self.value = QLabel("—", objectName="kpiValue")
        if color:
            self.value.setStyleSheet(f"color: {color};")
        self.sub = QLabel(sub, objectName="kpiSub")
        self.sub.setVisible(bool(sub))
        lay.addWidget(self.label)
        lay.addWidget(self.value)
        lay.addWidget(self.sub)

    def set(self, x: float | None, fmt: str = "{:+.3f}", sub: str | None = None) -> None:
        self.value.setText("—" if x is None or not math.isfinite(x) else fmt.format(x))
        if sub is not None:
            self.sub.setText(sub)
            self.sub.setVisible(bool(sub))


Stat = Kpi  # compatibilidad


class Segmented(QFrame):
    """Selector en píldora (oa_segmented)."""

    changed = Signal(int)

    def __init__(self, labels: list[str], tips: list[str] | None = None) -> None:
        super().__init__(objectName="segmented")
        h = QHBoxLayout(self)
        h.setContentsMargins(3, 3, 3, 3)
        h.setSpacing(2)
        self.btns: list[QPushButton] = []
        for i, t in enumerate(labels):
            bt = QPushButton(t, objectName="seg")
            bt.setCheckable(True)
            bt.setCursor(Qt.PointingHandCursor)
            if tips:
                bt.setToolTip(tips[i])
            bt.clicked.connect(lambda _c=False, k=i: self.changed.emit(k))
            h.addWidget(bt, 1)
            self.btns.append(bt)
        self.set(0)

    def set(self, i: int) -> None:
        for k, bt in enumerate(self.btns):
            bt.setChecked(k == i)


def style_plot(p: pg.PlotItem, ylabel: str = "", xlabel: str = "") -> None:
    p.showGrid(x=True, y=True, alpha=0.07)
    for ax in ("left", "bottom"):
        a = p.getAxis(ax)
        a.setPen(pg.mkPen(AXIS_PEN))
        a.setTextPen(pg.mkPen(TEXT_PEN))
        a.setStyle(tickLength=-4)
        a.enableAutoSIPrefix(False)
    p.getAxis("left").setWidth(48)
    if ylabel:
        p.setLabel("left", ylabel, color=T.FAINT)
    if xlabel:
        p.setLabel("bottom", xlabel, color=T.FAINT)
    p.hideButtons()


def legend(p: pg.PlotItem, offset=(-10, 8)):
    return p.addLegend(offset=offset, labelTextColor=(200, 200, 200), labelTextSize="9pt",
                       brush=pg.mkBrush(20, 20, 20, 215), pen=pg.mkPen(48, 48, 48))


def plot_widget() -> pg.PlotWidget:
    w = pg.PlotWidget()
    w.setBackground(T.BG_SURFACE)
    return w


def hline() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background: {T.BORDER};")
    return f


def dist_color(d: float, stop: float, slow: float) -> str:
    if not math.isfinite(d):
        return T.FAINT
    if d < stop:
        return T.ERR
    if d < slow:
        return T.WARN
    return T.OK


def scrollable(w: QWidget, width: int | None = None):
    """Envuelve un panel lateral para que la ventana quepa en pantallas chicas."""
    from PySide6.QtWidgets import QScrollArea
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setWidget(w)
    if width:
        sa.setFixedWidth(width)
    return sa


def row(*widgets, spacing: int = 6) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setSpacing(spacing)
    h.setContentsMargins(0, 0, 0, 0)
    for w in widgets:
        if w is None:
            h.addStretch(1)
        elif isinstance(w, int):
            h.addSpacing(w)
        else:
            h.addWidget(w)
    return h


ALIGN_RIGHT = Qt.AlignRight | Qt.AlignVCenter


def key_label(seq: str) -> str:
    """Atajo como lo muestra el sistema: «Ctrl+R» en Windows/Linux, «⌘R» en Mac."""
    from PySide6.QtGui import QKeySequence
    return QKeySequence(seq).toString(QKeySequence.NativeText)
