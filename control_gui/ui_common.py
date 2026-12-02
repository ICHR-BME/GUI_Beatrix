"""Piezas de interfaz compartidas por todas las pestañas."""
from __future__ import annotations

import math

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout, QWidget

from . import theme as T

AXIS_PEN = (180, 180, 180, 60)
TEXT_PEN = (230, 230, 230, 140)


def card(title: str = "") -> tuple[QFrame, QVBoxLayout]:
    f = QFrame(objectName="card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(14, 12, 14, 14)
    lay.setSpacing(9)
    if title:
        lay.addWidget(QLabel(title.upper(), objectName="cardTitle"))
    return f, lay


def field(label: str, w: QWidget) -> QWidget:
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(4)
    lay.addWidget(QLabel(label, objectName="muted"))
    lay.addWidget(w)
    return box


def button(text: str, kind: str = "", tip: str = "", slot=None, checkable: bool = False) -> QPushButton:
    b = QPushButton(text, objectName=kind)
    b.setCheckable(checkable)
    if tip:
        b.setToolTip(tip)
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


class Stat(QWidget):
    def __init__(self, key: str, color: str) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(1)
        self.k = QLabel(key, objectName="statKey")
        self.v = QLabel("—", objectName="statVal")
        self.v.setStyleSheet(f"color: {color};")
        lay.addWidget(self.k)
        lay.addWidget(self.v)

    def set(self, x: float | None, fmt: str = "{:+.3f}") -> None:
        self.v.setText("—" if x is None or not math.isfinite(x) else fmt.format(x))


def style_plot(p: pg.PlotItem, ylabel: str = "", xlabel: str = "") -> None:
    p.showGrid(x=True, y=True, alpha=0.08)
    for ax in ("left", "bottom"):
        a = p.getAxis(ax)
        a.setPen(pg.mkPen(AXIS_PEN))
        a.setTextPen(pg.mkPen(TEXT_PEN))
        a.setStyle(tickLength=-4)
    p.getAxis("left").setWidth(52)
    for ax in ("left", "bottom"):
        p.getAxis(ax).enableAutoSIPrefix(False)
    if ylabel:
        p.setLabel("left", ylabel, color="#8a8a8a")
    if xlabel:
        p.setLabel("bottom", xlabel, color="#8a8a8a")
    p.hideButtons()


def legend(p: pg.PlotItem, offset=(-10, 8)):
    return p.addLegend(offset=offset, labelTextColor=(230, 230, 230, 184),
                       brush=pg.mkBrush(20, 20, 20, 200), pen=pg.mkPen(180, 180, 180, 40))


def plot_widget() -> pg.PlotWidget:
    w = pg.PlotWidget()
    w.setBackground(T.BG_SURFACE)
    return w


def hline() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background: {T.BORDER_SOFT};")
    return f


def dist_color(d: float, stop: float, slow: float) -> str:
    if not math.isfinite(d):
        return T.H_DIM
    if d < stop:
        return T.ERR
    if d < slow:
        return T.WARN
    return T.OK


ALIGN_RIGHT = Qt.AlignRight | Qt.AlignVCenter
