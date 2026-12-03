"""Pestaña Robot: mapa con la odometría, el contorno del robot (del STEP) y los
4 ultrasónicos; lecturas en vivo de distancias, encoders e IMU."""
from __future__ import annotations

import math

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (QCheckBox, QGraphicsRectItem, QGridLayout, QHBoxLayout, QLabel,
                               QProgressBar, QStackedWidget, QVBoxLayout, QWidget)

from . import theme as T
from .robot import Odometry, RobotGeometry, transform
from .ui_common import (Kpi, Note, Segmented, button, card, dist_color, faint, icon_button, legend,
                        scrollable, style_plot)
from .ui_radar import RadarView
from .ui_common import b as bold

HC_SR04_HALF_ANGLE = math.radians(15)
MAX_RANGE_CM = 400.0


class DistBar(QWidget):
    def __init__(self, label: str) -> None:
        super().__init__()
        lay = QGridLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setHorizontalSpacing(8)
        lay.setVerticalSpacing(3)
        self.name = QLabel(label, objectName="kpiLabel")
        self.val = QLabel("—")
        self.val.setStyleSheet("font-weight: 500;")
        self.val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.bar = QProgressBar()
        self.bar.setRange(0, 200)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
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
        self.val.setStyleSheet(f"font-weight: 500; color: {col};")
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
        self.seed = None
        self.hold_until = 0.0  # tras Z / pista nueva se ignora la telemetría vieja que ya venía en camino
        self._last_tel = None

        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)

        # --- mapa
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.view_seg = Segmented(["Mapa", "Radar"], [
            "Mapa: la pista y el recorrido con la odometría",
            "Radar: el robot fijo al centro con lo que ven los ultrasónicos (para manejar en manual)"])
        self.view_seg.changed.connect(self.set_view)
        top.addWidget(self.view_seg)
        self.note = Note("Sin telemetría. El mapa se mueve cuando la STM32 manda líneas TEL.")
        self.note.setMinimumWidth(200)
        top.addWidget(self.note, 1)
        self.echo_chk = QCheckBox("Ecos")
        self.echo_chk.setToolTip("Radar: deja los ecos de los últimos segundos; se mueven con la odometría")
        self.echo_chk.setChecked(True)
        self.echo_chk.toggled.connect(self._echo_toggled)
        top.addWidget(self.echo_chk)
        self.follow = QCheckBox("Seguir")
        self.follow.setChecked(True)
        top.addWidget(self.follow)
        self.beams_chk = QCheckBox("Haces")
        self.beams_chk.setChecked(True)
        top.addWidget(self.beams_chk)
        top.addSpacing(6)
        self.track_btn = button("Nueva pista", "", "Modo demo: obstáculos en posiciones aleatorias, "
                                "como en la pista real", slot=lambda: self.ctx.new_track(), ico="shuffle")
        self.track_btn.setVisible(False)
        top.addWidget(self.track_btn)
        top.addWidget(icon_button("crosshair", "Centrar en el robot", self.center))
        top.addWidget(icon_button("eraser", "Borrar el rastro", self.clear_trail))
        top.addWidget(icon_button("rotate", "Reiniciar odometría (x, y, θ = 0) y mandar Z", self.reset_odometry))
        lv.addLayout(top)
        mapcard, ml = card()
        ml.setContentsMargins(8, 8, 8, 8)
        self.pw = pg.PlotWidget()
        self.pw.setBackground(T.BG_SURFACE)
        self.plot = self.pw.getPlotItem()
        style_plot(self.plot, "y [m]", "x [m]")
        self.plot.setAspectLocked(True)
        self.plot.setRange(xRange=(-2.2, 2.2), yRange=(-1.7, 1.7))
        legend(self.plot)
        self.walls = pg.PlotDataItem(pen=pg.mkPen((130, 130, 130), width=2), connect="pairs")
        self.plot.addItem(self.walls)
        self.box_items: list[QGraphicsRectItem] = []
        self.overlay = self.plot.plot(name="Ruta de la rutina", pen=pg.mkPen(T.C_E, width=1.5, style=Qt.DashLine))
        self.trail = self.plot.plot(name="Recorrido", pen=pg.mkPen(T.C_Y, width=2))
        self.beams = [self.plot.plot(pen=pg.mkPen(T.OK, width=1)) for _ in range(4)]
        self.body = [self.plot.plot(pen=pg.mkPen(T.TEXT, width=1.4),
                                    fillLevel=None) for _ in self.geom.outline()]
        self.sensor_pts = pg.ScatterPlotItem(size=7, brush=pg.mkBrush(T.C_U), pen=None)
        self.plot.addItem(self.sensor_pts)
        ml.addWidget(self.pw, 1)
        radarcard, rl = card()
        rl.setContentsMargins(8, 8, 8, 8)
        self.radar = RadarView(self.geom)
        rl.addWidget(self.radar, 1)
        self.views = QStackedWidget()
        self.views.addWidget(mapcard)
        self.views.addWidget(radarcard)
        lv.addWidget(self.views, 1)
        self.hint = faint("")
        lv.addWidget(self.hint)
        h.addWidget(left, 1)

        # --- panel lateral
        side = QWidget()
        side.setFixedWidth(290)
        side.setContentsMargins(0, 0, 0, 0)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(12)
        dc, dl = card("Distancias", "HC-SR04")
        self.bars = []
        for s in self.geom.sensors:
            b = DistBar(f"{s.label} ({s.name})")
            self.bars.append(b)
            dl.addWidget(b)
        sv.addWidget(dc)

        g = QGridLayout()
        g.setSpacing(10)
        self.s_x = Kpi("x", sub="m")
        self.s_y = Kpi("y", sub="m")
        self.s_th = Kpi("θ", sub="grados")
        self.s_d = Kpi("Recorrido", sub="m")
        self.s_v = Kpi("v", T.C_Y, sub="m/s")
        self.s_w = Kpi("ω", T.C_Y, sub="°/s")
        for i, s in enumerate([self.s_x, self.s_y, self.s_th, self.s_d, self.s_v, self.s_w]):
            g.addWidget(s, i // 2, i % 2)
        sv.addLayout(g)

        ec, el = card("Sensores crudos")
        g2 = QGridLayout()
        g2.setHorizontalSpacing(14)
        g2.setVerticalSpacing(8)
        self.s_el = self._mini("Encoder izq.")
        self.s_er = self._mini("Encoder der.")
        self.s_yaw = self._mini("Yaw IMU")
        self.s_hz = self._mini("Telemetría")
        for i, s in enumerate([self.s_el, self.s_er, self.s_yaw, self.s_hz]):
            g2.addWidget(s, i // 2, i % 2)
        el.addLayout(g2)
        sv.addWidget(ec)

        mc, ml = card("Brújula e IMU")
        g3 = QGridLayout()
        g3.setHorizontalSpacing(14)
        g3.setVerticalSpacing(8)
        self.s_mh = self._mini("Rumbo brújula")
        self.s_mb = self._mini("|B| (1 = bien)")
        self.s_bias = self._mini("Bias giroscopio")
        self.s_tilt = self._mini("Inclinación")
        for i, s in enumerate([self.s_mh, self.s_mb, self.s_bias, self.s_tilt]):
            g3.addWidget(s, i // 2, i % 2)
        ml.addLayout(g3)
        self.mag_note = faint("Sin datos de la brújula.")
        ml.addWidget(self.mag_note)
        self.mag_btn = button("Calibrar brújula", checkable=True, slot=self._mag_cal_toggle,
                              tip="Empieza la calibración; gira el robot 2 vueltas despacio y "
                                  "vuelve a pulsar para terminar.")
        ml.addWidget(self.mag_btn)
        sv.addWidget(mc)
        sv.addStretch(1)
        h.addWidget(scrollable(side, 298))

        self._tel_times: list[float] = []
        self.draw_robot()
        v = QSettings("Beatrix", "ControlLink").value("robot_view", 0)
        self.set_view(int(v) if str(v).isdigit() else 0)

    @staticmethod
    def _mini(label: str) -> Kpi:
        k = Kpi(label)
        k.setStyleSheet("QFrame#kpi { background: transparent; }")
        k.layout().setContentsMargins(0, 0, 0, 0)
        k.label.setStyleSheet("font-size: 12px;")
        k.value.setStyleSheet("font-size: 15px; font-weight: 500;")
        return k

    # ------------------------------------------------ brújula
    def _mag_cal_toggle(self, on: bool) -> None:
        if not self.ctx.is_connected():
            self.mag_btn.setChecked(False)
            self.mag_note.setText("Conéctate a la STM32 para calibrar.")
            return
        self.ctx.send_cmd(f"K,mag_cal,{1 if on else 0}\n")
        self.mag_btn.setText("Terminar calibración" if on else "Calibrar brújula")
        self.mag_note.setText(
            "Gira el robot 2 vueltas completas, despacio y plano (a mano sirve), lejos de "
            "fierros. Luego pulsa «Terminar calibración»." if on else "Calculando…")

    def on_mag(self, hdg: float, norm: float, state: int, bias: float, tilt: float) -> None:
        self.s_bias.set(bias, "{:+.2f} °/s")
        self.s_tilt.set(tilt, "{:.1f}°")
        if state == 2:
            self.s_mh.set(None)
            self.s_mb.set(norm, "{:.0f} muestras")
            return
        self.s_mh.set(hdg, "{:+.1f}°")
        self.s_mb.set(norm, "{:.2f}")
        if state < 0:
            self.mag_note.setText("No hay brújula (QMC5883P en 0x2C): el yaw usa solo el giroscopio.")
        elif not math.isfinite(norm):
            self.mag_note.setText("Brújula sin calibrar: el yaw usa solo el giroscopio. "
                                  "Pulsa «Calibrar brújula».")
        elif not math.isfinite(hdg):
            self.mag_note.setText("Campo deformado (motor, imán o fierro cerca): no se usa ahora.")
        elif state == 1:
            self.mag_note.setText("Brújula corrigiendo la deriva del giroscopio.")
        else:
            self.mag_note.setText("Brújula calibrada pero apagada (mag_k = 0).")

    def on_magcal(self, ok: bool, data) -> None:
        self.mag_btn.setChecked(False)
        self.mag_btn.setText("Calibrar brújula")
        if ok:
            self.mag_note.setText(f"Calibrada ({data['turns']:.1f} vueltas). Los valores quedaron "
                                  "en Parámetros y se mandan solos al conectar.")
        else:
            self.mag_note.setText(f"No se pudo calibrar: {data}. Vuelve a intentarlo.")

    # ------------------------------------------------ API
    HINTS = (
        "Contorno y sensores del robot tomados de AutonomousVehicle.STEP. "
        "Rojo = más cerca que «Frenar a», amarillo = más cerca que «Bajar velocidad a».",
        "El robot no se mueve: el mundo gira a su alrededor. Cada cono es un ultrasónico (±15°); "
        "el obstáculo está en algún punto del arco grueso. Anillos cada 25/50/100/150/200 cm; "
        "rojo y ámbar punteados = «Frenar a» y «Bajar velocidad a». Rueda del mouse: zoom; doble clic: restablecer.",
    )

    def set_view(self, i: int) -> None:
        i = 1 if i else 0
        self.views.setCurrentIndex(i)
        self.view_seg.set(i)
        self.follow.setVisible(i == 0)
        self.beams_chk.setVisible(i == 0)
        self.echo_chk.setVisible(i == 1)
        self.hint.setText(self.HINTS[i])
        QSettings("Beatrix", "ControlLink").setValue("robot_view", i)
        if i == 1:
            self._update_radar()

    def is_radar(self) -> bool:
        return self.views.currentIndex() == 1

    def _echo_toggled(self, on: bool) -> None:
        self.radar.show_echoes = on
        if not on:
            self.radar.clear_echoes()

    def _dists_by_sensor(self) -> list[float]:
        order = self.ctx.us_order()  # índice de d1..d4 para FL, FR, L, R (orden de geom.sensors)
        return [self.dist[order[i]] if order[i] is not None else float("nan")
                for i in range(len(self.geom.sensors))]

    def _update_radar(self) -> None:
        pose = (self.odo.x, self.odo.y, self.odo.th) if self._last_tel is not None else None
        self.radar.update_view(self._dists_by_sensor(), self.ctx.param("d_stop", 25),
                               self.ctx.param("d_slow", 50), pose)

    def set_demo(self, on: bool) -> None:
        self.track_btn.setVisible(on)
        if not on:
            self.set_arena(None, None)

    def set_geometry(self, geom: RobotGeometry) -> None:
        self.geom = geom
        self.odo.geom = geom
        self.radar.set_geometry(geom)
        self.draw_robot()

    def set_arena(self, walls, start_pose, boxes=None, seed=None) -> None:
        for it in self.box_items:
            self.plot.removeItem(it)
        self.box_items.clear()
        self.seed = seed
        for cx, cy, w, h in boxes or []:
            it = QGraphicsRectItem(cx - w / 2, cy - h / 2, w, h)
            it.setBrush(pg.mkBrush(64, 64, 64, 160))
            it.setPen(pg.mkPen(130, 130, 130, 220, width=0))
            it.setZValue(-5)
            self.plot.addItem(it)
            self.box_items.append(it)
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

    def hold(self, seconds: float = 0.35) -> None:
        import time as _t
        self.hold_until = _t.perf_counter() + seconds

    def on_telemetry(self, now: float, tel) -> None:
        if now < self.hold_until:
            return
        t = tel.t if tel.t is not None else now
        self.odo.update(tel.enc_l, tel.enc_r, tel.yaw_deg, t)
        self.dist = list(tel.dist)
        self._last_tel = tel
        if self.radar.show_echoes:
            self.radar.add_echoes(self._dists_by_sensor(), (self.odo.x, self.odo.y, self.odo.th))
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
        names = {0: "frontal izq.", 1: "frontal der.", 2: "lateral izq.", 3: "lateral der."}
        cand = [(self.dist[order[i]], names[i]) for i in range(4)
                if order[i] is not None and math.isfinite(self.dist[order[i]])]
        if cand:
            d, where = min(cand)
            tone = "err" if d < stop else ("warn" if d < slow else "ok")
            head = {"err": "Obstáculo cerca", "warn": "Precaución", "ok": "Libre"}[tone]
            extra = f" · pista {self.seed}" if self.seed is not None else ""
            self.note.set(f"{bold(head)} · lo más cerca: {d:.0f} cm ({where}){extra}", tone)
        self.s_x.set(self.odo.x, "{:+.3f}")
        self.s_y.set(self.odo.y, "{:+.3f}")
        self.s_th.set(math.degrees(self.odo.th), "{:+.1f}")
        self.s_d.set(self.odo.dist, "{:.2f}")
        self.s_v.set(self.odo.v, "{:+.2f}")
        self.s_w.set(math.degrees(self.odo.w), "{:+.0f}")
        self.s_el.set(tel.enc_l, "{:.0f}")
        self.s_er.set(tel.enc_r, "{:.0f}")
        self.s_yaw.set(tel.yaw_deg, "{:+.1f}°")
        self.s_hz.set(float(len(self._tel_times)), "{:.0f} Hz")
        self.trail.setData(self.trail_x, self.trail_y)
        self.draw_robot()
        if self.is_radar():
            self._update_radar()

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
        if self.is_radar():
            self.radar.reset_zoom()
            return
        x, y, _ = self.world_pose(self.odo.x, self.odo.y, self.odo.th)
        vr = self.plot.viewRange()
        hw, hh = (vr[0][1] - vr[0][0]) / 2, (vr[1][1] - vr[1][0]) / 2
        self.plot.setRange(xRange=(x - hw, x + hw), yRange=(y - hh, y + hh), padding=0)

    def clear_trail(self) -> None:
        self.radar.clear_echoes()
        self.trail_x.clear()
        self.trail_y.clear()
        self.trail.setData([], [])

    def reset_odometry(self) -> None:
        if self.walls.xData is not None and len(self.walls.xData):
            # en demo: la nueva pose inicial es donde está el robot ahora
            self.offset = self.world_pose(self.odo.x, self.odo.y, self.odo.th)
        self.odo.reset()
        self.clear_trail()
        self.hold()
        self.ctx.send_cmd("Z\n")
        self.draw_robot()
