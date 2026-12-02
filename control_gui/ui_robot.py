"""Pestaña Robot: mapa con la odometría, el contorno del robot (del STEP) y los
4 ultrasónicos; lecturas en vivo de distancias, encoders e IMU."""
from __future__ import annotations

import math

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QGridLayout, QHBoxLayout, QLabel, QProgressBar,
                               QVBoxLayout, QWidget)

from . import theme as T
from .robot import Odometry, RobotGeometry, transform
from .ui_common import Stat, button, card, dist_color, legend, muted, style_plot

HC_SR04_HALF_ANGLE = math.radians(15)
MAX_RANGE_CM = 400.0


class DistBar(QWidget):
    def __init__(self, label: str) -> None:
        super().__init__()
        lay = QGridLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setHorizontalSpacing(8)
        lay.setVerticalSpacing(3)
        self.name = QLabel(label, objectName="statKey")
        self.val = QLabel("—")
        self.val.setStyleSheet(f"font-family: {T.MONO}; font-weight: 600;")
        self.val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.bar = QProgressBar()
        self.bar.setRange(0, 200)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        lay.addWidget(self.name, 0, 0)
        lay.addWidget(self.val, 0, 1)
        lay.addWidget(self.bar, 1, 0, 1, 2)

    def set(self, d: float, stop: float, slow: float) -> None:
        col = dist_color(d, stop, slow)
        if math.isfinite(d):
            self.val.setText(f"{d:.0f} cm")
            self.bar.setValue(int(min(200, d)))
        else:
            self.val.setText("—")
            self.bar.setValue(0)
        self.val.setStyleSheet(f"font-family: {T.MONO}; font-weight: 600; color: {col};")
        self.bar.setStyleSheet(f"QProgressBar::chunk {{ background: {col}; border-radius: 3px; }}")


class RobotTab(QWidget):
    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
        self.geom: RobotGeometry = ctx.geom
        self.odo = Odometry(self.geom)
        self.trail_x: list[float] = []
        self.trail_y: list[float] = []
        self.dist = [float("nan")] * 4
        self.offset = (0.0, 0.0, 0.0)  # pose inicial en el mapa (demo)
        self._last_tel = None

        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)

        # --- mapa
        mapcard, ml = card()
        ml.setContentsMargins(6, 6, 6, 6)
        top = QHBoxLayout()
        title = QLabel("Mapa (odometría)", objectName="h2")
        top.addWidget(title)
        top.addStretch(1)
        self.follow = QCheckBox("Seguir al robot")
        self.follow.setChecked(True)
        top.addWidget(self.follow)
        self.beams_chk = QCheckBox("Haces")
        self.beams_chk.setChecked(True)
        top.addWidget(self.beams_chk)
        top.addWidget(button("Centrar", "ghost", slot=self.center))
        top.addWidget(button("Limpiar rastro", "ghost", slot=self.clear_trail))
        top.addWidget(button("Reiniciar odometría", "ghost",
                             "Pone x, y, θ en cero (y manda Z para poner los encoders en cero)",
                             slot=self.reset_odometry))
        ml.addLayout(top)
        self.pw = pg.PlotWidget()
        self.pw.setBackground(T.BG_SURFACE)
        self.plot = self.pw.getPlotItem()
        style_plot(self.plot, "y [m]", "x [m]")
        self.plot.setAspectLocked(True)
        self.plot.setRange(xRange=(-2.2, 2.2), yRange=(-1.7, 1.7))
        legend(self.plot)
        self.walls = pg.PlotDataItem(pen=pg.mkPen((180, 180, 180, 120), width=2), connect="pairs")
        self.plot.addItem(self.walls)
        self.overlay = self.plot.plot(name="Ruta de la rutina", pen=pg.mkPen(T.C_E, width=1.5, style=Qt.DashLine))
        self.trail = self.plot.plot(name="Recorrido", pen=pg.mkPen(T.C_Y, width=2))
        self.beams = [self.plot.plot(pen=pg.mkPen(T.OK, width=1)) for _ in range(4)]
        self.body = [self.plot.plot(pen=pg.mkPen(T.TEXT, width=1.4)) for _ in self.geom.outline()]
        self.sensor_pts = pg.ScatterPlotItem(size=7, brush=pg.mkBrush(T.C_U), pen=None)
        self.plot.addItem(self.sensor_pts)
        ml.addWidget(self.pw, 1)
        ml.addWidget(muted("Medidas del robot sacadas de AutonomousVehicle.STEP. Si el robot no manda "
                           "telemetría (TEL) el mapa no se mueve."))
        h.addWidget(mapcard, 1)

        # --- panel lateral
        side = QWidget()
        side.setFixedWidth(270)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(12)
        dc, dl = card("Distancias (HC-SR04)")
        self.bars = []
        for s in self.geom.sensors:
            b = DistBar(f"{s.label} ({s.name})")
            self.bars.append(b)
            dl.addWidget(b)
        sv.addWidget(dc)

        oc, ol = card("Odometría")
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(10)
        self.s_x = Stat("x [m]", T.TEXT)
        self.s_y = Stat("y [m]", T.TEXT)
        self.s_th = Stat("θ [°]", T.TEXT)
        self.s_d = Stat("Recorrido [m]", T.TEXT)
        self.s_v = Stat("v [m/s]", T.C_Y)
        self.s_w = Stat("ω [°/s]", T.C_Y)
        for i, s in enumerate([self.s_x, self.s_y, self.s_th, self.s_d, self.s_v, self.s_w]):
            s.v.setStyleSheet(s.v.styleSheet() + "font-size: 15px;")
            g.addWidget(s, i // 2, i % 2)
        ol.addLayout(g)
        sv.addWidget(oc)

        ec, el = card("Sensores crudos")
        g2 = QGridLayout()
        g2.setHorizontalSpacing(12)
        g2.setVerticalSpacing(10)
        self.s_el = Stat("Encoder izq.", T.TEXT_2)
        self.s_er = Stat("Encoder der.", T.TEXT_2)
        self.s_yaw = Stat("Yaw IMU [°]", T.TEXT_2)
        self.s_hz = Stat("Telemetría [Hz]", T.TEXT_2)
        for i, s in enumerate([self.s_el, self.s_er, self.s_yaw, self.s_hz]):
            s.v.setStyleSheet(s.v.styleSheet() + "font-size: 14px;")
            g2.addWidget(s, i // 2, i % 2)
        el.addLayout(g2)
        self.tel_hint = muted("Sin telemetría todavía.")
        el.addWidget(self.tel_hint)
        sv.addWidget(ec)
        sv.addStretch(1)
        h.addWidget(side)

        self._tel_times: list[float] = []
        self.draw_robot()

    # ------------------------------------------------ API
    def set_geometry(self, geom: RobotGeometry) -> None:
        self.geom = geom
        self.odo.geom = geom
        self.draw_robot()

    def set_arena(self, walls, start_pose) -> None:
        if walls:
            pts = []
            for a, b in walls:
                pts += [a, b]
            arr = np.array(pts)
            self.walls.setData(arr[:, 0], arr[:, 1])
            self.offset = start_pose
        else:
            self.walls.setData([], [])
            self.offset = (0.0, 0.0, 0.0)
        self.draw_robot()

    def set_overlay(self, xs, ys) -> None:
        if xs is None:
            self.overlay.setData([], [])
            return
        ox, oy, oth = self.world_pose(self.odo.x, self.odo.y, self.odo.th)  # desde donde está ahora
        pts = transform(list(zip(xs, ys)), ox, oy, oth)
        self.overlay.setData([p[0] for p in pts], [p[1] for p in pts])

    def world_pose(self, x, y, th):
        ox, oy, oth = self.offset
        c, s = math.cos(oth), math.sin(oth)
        return ox + c * x - s * y, oy + s * x + c * y, oth + th

    def pose(self) -> tuple[float, float, float]:
        return self.odo.x, self.odo.y, self.odo.th

    def on_telemetry(self, now: float, tel) -> None:
        t = tel.t if tel.t is not None else now
        self.odo.update(tel.enc_l, tel.enc_r, tel.yaw_deg, t)
        self.dist = list(tel.dist)
        self._last_tel = tel
        self._tel_times.append(now)
        wx, wy, _ = self.world_pose(self.odo.x, self.odo.y, self.odo.th)
        if not self.trail_x or (wx - self.trail_x[-1]) ** 2 + (wy - self.trail_y[-1]) ** 2 > 1e-6:
            self.trail_x.append(wx)
            self.trail_y.append(wy)
            if len(self.trail_x) > 20000:
                del self.trail_x[:5000]
                del self.trail_y[:5000]

    def refresh(self, now: float) -> None:
        """Llamado ~30 veces por segundo desde la ventana principal."""
        self._tel_times = [t for t in self._tel_times if now - t < 1.0]
        stop, slow = self.ctx.param("d_stop", 25), self.ctx.param("d_slow", 50)
        order = self.ctx.us_order()  # índice de d1..d4 para FL, FR, L, R
        for i, b in enumerate(self.bars):
            b.set(self.dist[order[i]] if order[i] is not None else float("nan"), stop, slow)
        if self._last_tel is None:
            return
        tel = self._last_tel
        self.tel_hint.setVisible(False)
        self.s_x.set(self.odo.x, "{:+.3f}")
        self.s_y.set(self.odo.y, "{:+.3f}")
        self.s_th.set(math.degrees(self.odo.th), "{:+.1f}")
        self.s_d.set(self.odo.dist, "{:.2f}")
        self.s_v.set(self.odo.v, "{:+.2f}")
        self.s_w.set(math.degrees(self.odo.w), "{:+.0f}")
        self.s_el.set(tel.enc_l, "{:.0f}")
        self.s_er.set(tel.enc_r, "{:.0f}")
        self.s_yaw.set(tel.yaw_deg, "{:+.1f}")
        self.s_hz.set(float(len(self._tel_times)), "{:.0f}")
        self.trail.setData(self.trail_x, self.trail_y)
        self.draw_robot()

    def draw_robot(self) -> None:
        x, y, th = self.world_pose(self.odo.x, self.odo.y, self.odo.th)
        for item, poly in zip(self.body, self.geom.outline()):
            pts = transform(poly, x, y, th)
            item.setData([p[0] for p in pts], [p[1] for p in pts])
        sp = transform([(s.x, s.y) for s in self.geom.sensors], x, y, th)
        self.sensor_pts.setData([p[0] for p in sp], [p[1] for p in sp])
        stop, slow = self.ctx.param("d_stop", 25), self.ctx.param("d_slow", 50)
        order = self.ctx.us_order()
        for i, (s, beam) in enumerate(zip(self.geom.sensors, self.beams)):
            idx = order[i]
            d = self.dist[idx] if idx is not None else float("nan")
            if not self.beams_chk.isChecked() or not math.isfinite(d):
                beam.setData([], [])
                continue
            r = min(d, MAX_RANGE_CM) / 100.0
            a = th + math.radians(s.angle_deg)
            px, py = sp[i]
            n = 9
            arc = [(px + r * math.cos(a + k), py + r * math.sin(a + k))
                   for k in np.linspace(-HC_SR04_HALF_ANGLE, HC_SR04_HALF_ANGLE, n)]
            xs = [px] + [p[0] for p in arc] + [px]
            ys = [py] + [p[1] for p in arc] + [py]
            beam.setData(xs, ys)
            beam.setPen(pg.mkPen(dist_color(d, stop, slow), width=1.2))
        if self.follow.isChecked() and self._last_tel is not None:
            vr = self.plot.viewRange()
            hw, hh = (vr[0][1] - vr[0][0]) / 2, (vr[1][1] - vr[1][0]) / 2
            cx, cy = (vr[0][0] + vr[0][1]) / 2, (vr[1][0] + vr[1][1]) / 2
            if abs(x - cx) > hw * 0.6 or abs(y - cy) > hh * 0.6:
                self.plot.setRange(xRange=(x - hw, x + hw), yRange=(y - hh, y + hh), padding=0)

    # ------------------------------------------------ acciones
    def center(self) -> None:
        x, y, _ = self.world_pose(self.odo.x, self.odo.y, self.odo.th)
        vr = self.plot.viewRange()
        hw, hh = (vr[0][1] - vr[0][0]) / 2, (vr[1][1] - vr[1][0]) / 2
        self.plot.setRange(xRange=(x - hw, x + hw), yRange=(y - hh, y + hh), padding=0)

    def clear_trail(self) -> None:
        self.trail_x.clear()
        self.trail_y.clear()
        self.trail.setData([], [])

    def reset_odometry(self) -> None:
        if self.walls.xData is not None and len(self.walls.xData):
            # en demo: la nueva pose inicial es donde está el robot ahora
            self.offset = self.world_pose(self.odo.x, self.odo.y, self.odo.th)
        self.odo.reset()
        self.clear_trail()
        self.ctx.send_cmd("Z\n")
        self.draw_robot()
