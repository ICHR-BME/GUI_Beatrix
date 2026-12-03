"""Vista «Radar»: el robot fijo al centro, mirando hacia arriba, con lo que ven los 4
ultrasónicos dibujado alrededor. No es un mapa: sirve para manejar en manual y estimar
dónde está el robot respecto a lo que tiene cerca.

- Cada sensor es un cono de ±15° (el HC-SR04). El arco grueso al final es donde está
  el eco más cercano: el obstáculo está en algún punto de ese arco, no necesariamente al centro.
- Sin eco (fuera de rango o sin dato) el cono se dibuja tenue y punteado hasta 2 m.
- «Ecos»: los arcos de los últimos segundos se quedan como puntos que se desvanecen. Se
  mueven con la odometría, así que al avanzar o girar se van acumulando las paredes y cajas.
"""
from __future__ import annotations

import math
import time
from collections import deque

import pyqtgraph as pg
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsPathItem

from . import theme as T
from .robot import RobotGeometry
from .ui_common import dist_color

HALF = math.radians(15)          # medio ángulo del haz del HC-SR04
NO_ECHO_M = 2.0                  # largo del cono cuando no hay eco
RINGS_CM = (25, 50, 100, 150, 200)
ECHO_SECONDS = 6.0               # cuánto duran los ecos
ECHO_MAX = 3000


def to_screen(x: float, y: float) -> tuple[float, float]:
    """Marco del robot (x adelante, y izquierda) -> pantalla (arriba = adelante)."""
    return -y, x


def _qcolor(c, alpha: int | None = None) -> QColor:
    q = QColor(c)
    if alpha is not None:
        q.setAlpha(alpha)
    return q


def _pen(c, width: float = 1.0, alpha: int | None = None, style=Qt.SolidLine) -> QPen:
    p = QPen(_qcolor(c, alpha))
    p.setWidthF(width)
    p.setCosmetic(True)
    p.setStyle(style)
    return p


class RadarView(pg.PlotWidget):
    def __init__(self, geom: RobotGeometry) -> None:
        super().__init__()
        self.geom = geom
        self.setBackground(T.BG_SURFACE)
        self.plot = self.getPlotItem()
        self.plot.hideAxis("left")
        self.plot.hideAxis("bottom")
        self.plot.setAspectLocked(True)
        self.plot.setMenuEnabled(False)
        self.plot.hideButtons()
        self.vb = self.plot.getViewBox()
        self.reset_zoom()

        self.show_echoes = True
        self.echoes: deque = deque(maxlen=ECHO_MAX)   # (t, x, y) en el marco de la odometría
        self._ring_items: list = []
        self._ring_cfg = None

        # conos y arcos de los 4 sensores
        self.cones = []
        self.arcs = []
        self.labels = []
        for _ in range(4):
            cone = QGraphicsPathItem()
            cone.setZValue(2)
            self.vb.addItem(cone)
            arc = QGraphicsPathItem()
            arc.setZValue(4)
            self.vb.addItem(arc)
            lab = pg.TextItem("", anchor=(0.5, 0.5))
            lab.setZValue(6)
            f = QFont()
            f.setPointSizeF(9.5)
            f.setBold(True)
            lab.setFont(f)
            self.vb.addItem(lab)
            self.cones.append(cone)
            self.arcs.append(arc)
            self.labels.append(lab)

        self.echo_pts = pg.ScatterPlotItem(size=4, pen=None)
        self.echo_pts.setZValue(3)
        self.plot.addItem(self.echo_pts)

        self.body_items = []
        self._build_body()

    # ------------------------------------------------------------ fijo
    def reset_zoom(self) -> None:
        self.vb.setRange(xRange=(-1.5, 1.5), yRange=(-0.85, 2.05), padding=0)

    def mouseDoubleClickEvent(self, ev) -> None:
        self.reset_zoom()
        ev.accept()

    def set_geometry(self, geom: RobotGeometry) -> None:
        self.geom = geom
        for it in self.body_items:
            self.vb.removeItem(it)
        self._build_body()

    def _build_body(self) -> None:
        self.body_items = []
        polys = self.geom.outline()
        for k, poly in enumerate(polys):
            path = QPainterPath()
            for i, (x, y) in enumerate(poly):
                sx, sy = to_screen(x, y)
                (path.moveTo if i == 0 else path.lineTo)(QPointF(sx, sy))
            it = QGraphicsPathItem(path)
            if k == 0:                                     # chasis
                it.setBrush(QBrush(_qcolor(T.BG_ELEVATED)))
                it.setPen(_pen(T.TEXT, 1.4))
            elif k == len(polys) - 1:                      # flecha de frente
                it.setPen(_pen(T.ACCENT, 1.6))
            else:                                          # ruedas
                it.setBrush(QBrush(_qcolor(T.MUTED, 140)))
                it.setPen(_pen(T.MUTED, 1.0))
            it.setZValue(8)
            self.vb.addItem(it)
            self.body_items.append(it)
        pts = [to_screen(s.x, s.y) for s in self.geom.sensors]
        sp = pg.ScatterPlotItem([p[0] for p in pts], [p[1] for p in pts], size=7,
                                brush=pg.mkBrush(T.C_U), pen=None)
        sp.setZValue(9)
        self.plot.addItem(sp)
        self.body_items.append(sp)

    def _rings(self, stop: float, slow: float) -> None:
        if self._ring_cfg == (stop, slow):
            return
        self._ring_cfg = (stop, slow)
        for it in self._ring_items:
            self.vb.removeItem(it)
        self._ring_items = []
        rings = [(r, T.BORDER, Qt.SolidLine, f"{r} cm") for r in RINGS_CM]
        rings += [(stop, T.ERR, Qt.DashLine, None), (slow, T.WARN, Qt.DashLine, None)]
        for r_cm, col, style, text in rings:
            r = r_cm / 100.0
            it = pg.QtWidgets.QGraphicsEllipseItem(-r, -r, 2 * r, 2 * r)
            it.setPen(_pen(col, 1.0, 110 if style == Qt.DashLine else None, style))
            it.setZValue(1)
            self.vb.addItem(it)
            self._ring_items.append(it)
            if text:
                lab = pg.TextItem(text, color=T.FAINT, anchor=(0, 1))
                lab.setPos(r * math.cos(math.radians(60)), r * math.sin(math.radians(60)))
                lab.setZValue(1)
                self.vb.addItem(lab)
                self._ring_items.append(lab)
        cross = pg.PlotDataItem([-2.2, 2.2, 0, 0], [0, 0, -2.2, 2.2], connect="pairs",
                                pen=pg.mkPen(_qcolor(T.BORDER_SOFT), width=1))
        cross.setZValue(0)
        self.plot.addItem(cross)
        self._ring_items.append(cross)

    # ------------------------------------------------------------ datos
    def add_echoes(self, dists_by_sensor: list[float], pose: tuple[float, float, float] | None) -> None:
        """dists_by_sensor en el orden de geom.sensors (FL, FR, L, R), en cm."""
        if pose is None:
            return
        px, py, th = pose
        now = time.perf_counter()
        c, s = math.cos(th), math.sin(th)
        for sens, d in zip(self.geom.sensors, dists_by_sensor):
            if not math.isfinite(d) or d > 300:
                continue
            r = d / 100.0
            base = math.radians(sens.angle_deg)
            for k in (-1.0, -0.5, 0.0, 0.5, 1.0):
                a = base + k * HALF
                lx, ly = sens.x + r * math.cos(a), sens.y + r * math.sin(a)
                self.echoes.append((now, px + c * lx - s * ly, py + s * lx + c * ly))

    def clear_echoes(self) -> None:
        self.echoes.clear()
        self.echo_pts.setData([], [])

    def update_view(self, dists_by_sensor: list[float], stop: float, slow: float,
                    pose: tuple[float, float, float] | None) -> None:
        self._rings(stop, slow)
        for i, sens in enumerate(self.geom.sensors):
            d = dists_by_sensor[i] if i < len(dists_by_sensor) else float("nan")
            ok = math.isfinite(d)
            r = (min(d, 400.0) / 100.0) if ok else NO_ECHO_M
            base = math.radians(sens.angle_deg)
            n = 14
            arc_pts = [to_screen(sens.x + r * math.cos(base + a), sens.y + r * math.sin(base + a))
                       for a in [(-HALF + 2 * HALF * j / (n - 1)) for j in range(n)]]
            ox, oy = to_screen(sens.x, sens.y)
            cone = QPainterPath(QPointF(ox, oy))
            for x, y in arc_pts:
                cone.lineTo(QPointF(x, y))
            cone.closeSubpath()
            col = dist_color(d, stop, slow)
            self.cones[i].setPath(cone)
            if ok:
                self.cones[i].setBrush(QBrush(_qcolor(col, 55)))
                self.cones[i].setPen(_pen(col, 1.0, 140))
                arc = QPainterPath(QPointF(*arc_pts[0]))
                for x, y in arc_pts[1:]:
                    arc.lineTo(QPointF(x, y))
                self.arcs[i].setPath(arc)
                self.arcs[i].setPen(_pen(col, 3.2))
                self.arcs[i].setVisible(True)
                self.labels[i].setText(f"{d:.0f} cm")
                self.labels[i].setColor(_qcolor(col))
            else:
                self.cones[i].setBrush(QBrush(Qt.NoBrush))
                self.cones[i].setPen(_pen(T.FAINT, 1.0, 120, Qt.DotLine))
                self.arcs[i].setVisible(False)
                self.labels[i].setText("sin eco")
                self.labels[i].setColor(_qcolor(T.FAINT))
            # etiqueta un poco más allá del arco (o a 35 cm si está muy cerca, para no tapar al robot).
            # Los frontales la llevan hacia su lado para que no se encimen.
            rl = max(r + 0.12, 0.35) if ok else NO_ECHO_M * 0.55
            la = base
            if abs(sens.angle_deg) < 45:
                la = base + (1.0 if sens.y > 0 else -1.0) * HALF * 1.6
                self.labels[i].setAnchor((1.0, 0.5) if sens.y > 0 else (0.0, 0.5))
            lx, ly = to_screen(sens.x + rl * math.cos(la), sens.y + rl * math.sin(la))
            self.labels[i].setPos(lx, ly)

        # ecos de los últimos segundos, en el marco actual del robot
        if not self.show_echoes or pose is None or not self.echoes:
            self.echo_pts.setData([], [])
            return
        now = time.perf_counter()
        while self.echoes and now - self.echoes[0][0] > ECHO_SECONDS:
            self.echoes.popleft()
        px, py, th = pose
        c, s = math.cos(-th), math.sin(-th)
        if not hasattr(self, "_echo_brushes"):
            self._echo_brushes = [pg.mkBrush(_qcolor(T.C_Y, a)) for a in (25, 55, 90, 125, 160, 200)]
        xs, ys, brushes = [], [], []
        for t, wx, wy in self.echoes:
            dx, dy = wx - px, wy - py
            lx, ly = c * dx - s * dy, s * dx + c * dy
            sx, sy = to_screen(lx, ly)
            xs.append(sx)
            ys.append(sy)
            k = int(6 * (1.0 - (now - t) / ECHO_SECONDS))
            brushes.append(self._echo_brushes[min(max(k, 0), 5)])
        self.echo_pts.setData(xs, ys, brush=brushes)
