"""Pestaña «Planta»: pruebas en la STM32 — identificación (escalón, PRBS/APRBS) y maniobras de
giro (fishhook, doble cambio de carril).

La STM32 genera la entrada, la aplica en lazo abierto a las dos ruedas y guarda 100 muestras
por segundo en RAM; al terminar la GUI la descarga (aunque se haya caído el Bluetooth a media
prueba) y escribe un CSV por repetición más uno con todas.
"""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout,
                               QLabel, QProgressBar, QSpinBox, QVBoxLayout, QWidget)

from . import ident as ID
from . import storage
from .ui_common import Segmented, button, card, faint, legend, muted, scrollable, style_plot

REP_COLORS = ["#7aa2f7", "#9ece6a", "#e0af68", "#f7768e", "#bb9af7", "#7dcfff"]


def _dspin(lo, hi, val, step=1.0, dec=1, suffix=""):
    w = QDoubleSpinBox()
    w.setRange(lo, hi)
    w.setDecimals(dec)
    w.setSingleStep(step)
    w.setValue(val)
    if suffix:
        w.setSuffix(suffix)
    return w


def _ispin(lo, hi, val, step=1, suffix=""):
    w = QSpinBox()
    w.setRange(lo, hi)
    w.setSingleStep(step)
    w.setValue(val)
    if suffix:
        w.setSuffix(suffix)
    return w


class IdentTab(QWidget):
    # estados
    IDLE, RUNNING, DOWNLOADING, PAUSED, RESTING = range(5)

    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
        self.state = self.IDLE
        self._kind = 0
        self.cfg: ID.IdentConfig | None = None
        self.rep = 0
        self.reps_total = 1
        self.dl = ID.Download()
        self.folder: Path | None = None
        self.all_rows: list[list] = []
        self.rep_info: list[dict] = []
        self.last_rx = 0.0
        self.t_start = 0.0
        self.retries = 0
        self.rest_left = 0.0

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)

        # ---------------- formulario
        form = QWidget()
        fv = QVBoxLayout(form)
        fv.setContentsMargins(0, 0, 0, 0)
        fv.setSpacing(10)

        c1, l1 = card("Prueba")
        self.kind = Segmented(["Escalón", "PRBS", "Fishhook", "Doble carril"],
                              ["PWM → velocidad: escalón", "PWM → velocidad: secuencia pseudoaleatoria",
                               "Giro: vuelta a un lado y luego fuerte al otro",
                               "Giro: cambio de carril y regreso (seno)"])
        self.kind.changed.connect(self._kind_changed)
        l1.addWidget(self.kind)
        g = QGridLayout()
        g.setHorizontalSpacing(10)
        g.setVerticalSpacing(6)
        self.u0 = _dspin(-100, 100, 0, 5, 1, " %")
        self.x = _dspin(-100, 100, 50, 5, 1, " %")
        self.lo = _dspin(-100, 100, 30, 5, 1, " %")
        self.hi = _dspin(-100, 100, 70, 5, 1, " %")
        self.pre = _ispin(0, 10000, 1000, 100, " ms")
        self.hold = _ispin(10, 30000, 3000, 100, " ms")
        self.post = _ispin(0, 10000, 1000, 100, " ms")
        self.bit = _ispin(10, 2000, 100, 10, " ms")
        self.order = _ispin(5, 10, 7)
        self.periods = _ispin(1, 20, 1)
        self.seed = _ispin(1, 999999, 12345)
        self.levels = QComboBox()
        self.levels.addItems(["Aleatorios entre x y y (APRBS)", "Solo x y y (PRBS binaria)"])
        self.base = _dspin(-100, 100, 40, 5, 1, " %")
        self.d1 = _dspin(0.5, 100, 20, 5, 1, " %")
        self.d2 = _dspin(0.5, 100, 30, 5, 1, " %")
        self.ramp = _ispin(10, 5000, 300, 10, " ms")
        self.dwell = _ispin(0, 5000, 250, 50, " ms")
        self.fhold = _ispin(10, 20000, 2000, 100, " ms")
        self.amp = _dspin(0.5, 100, 20, 5, 1, " %")
        self.period = _ispin(100, 10000, 1500, 100, " ms")
        self.gap = _ispin(0, 10000, 1000, 100, " ms")
        self.side = QComboBox()
        self.side.addItems(["Izquierda primero", "Derecha primero"])
        rows = [
            ("PWM inicial y final", self.u0, "single"),
            ("PWM del escalón (x)", self.x, "step"),
            ("Duración del escalón", self.hold, "step"),
            ("PWM mínimo (x)", self.lo, "prbs"),
            ("PWM máximo (y)", self.hi, "prbs"),
            ("Niveles", self.levels, "prbs"),
            ("Tiempo de bit", self.bit, "prbs"),
            ("Orden (bits = 2ⁿ − 1)", self.order, "prbs"),
            ("Periodos", self.periods, "prbs"),
            ("Semilla", self.seed, "prbs"),
            ("PWM de avance", self.base, "man"),
            ("Primer giro (δ₁)", self.d1, "fish"),
            ("Contragiro (δ₂)", self.d2, "fish"),
            ("Rampa hasta δ₁", self.ramp, "fish"),
            ("Espera en δ₁ (dwell)", self.dwell, "fish"),
            ("Sostener δ₂", self.fhold, "fish"),
            ("Amplitud del giro", self.amp, "dlc"),
            ("Duración de cada cambio", self.period, "dlc"),
            ("Recto entre cambios", self.gap, "dlc"),
            ("Lado", self.side, "man"),
            ("Tiempo antes", self.pre, "all"),
            ("Tiempo después", self.post, "all"),
        ]
        self._rows = []
        for i, (lab, w, kind) in enumerate(rows):
            ql = QLabel(lab)
            g.addWidget(ql, i, 0)
            g.addWidget(w, i, 1)
            self._rows.append((ql, w, kind))
            sig = getattr(w, "valueChanged", None) or w.currentIndexChanged
            sig.connect(self._update_preview)
        l1.addLayout(g)
        self.dur = faint("")
        l1.addWidget(self.dur)
        self.kind_note = faint("")
        l1.addWidget(self.kind_note)
        fv.addWidget(c1)

        c2, l2 = card("Repeticiones")
        g2 = QGridLayout()
        g2.setHorizontalSpacing(10)
        self.reps = _ispin(1, 20, 3)
        g2.addWidget(QLabel("Repeticiones"), 0, 0)
        g2.addWidget(self.reps, 0, 1)
        self.rest = _ispin(0, 60, 3, 1, " s")
        g2.addWidget(QLabel("Descanso entre ellas"), 1, 0)
        g2.addWidget(self.rest, 1, 1)
        l2.addLayout(g2)
        self.pause = QCheckBox("Pausar entre repeticiones para regresar el robot")
        self.pause.setChecked(True)
        l2.addWidget(self.pause)
        self.closed = QCheckBox("Con el PI de cada rueda (entrada = velocidad)")
        self.closed.setToolTip("Los % pasan a ser % de vmax_mm y van como referencia de velocidad al PI de "
                               "cada rueda. Para identificar el lazo externo (giro) sobre el lazo interno.")
        self.closed.toggled.connect(self._update_preview)
        l2.addWidget(self.closed)
        self.obst = QCheckBox("Detener si hay obstáculo enfrente (d_stop)")
        self.obst.setChecked(True)
        l2.addWidget(self.obst)
        l2.addWidget(faint("Misma configuración y misma semilla = exactamente la misma entrada en "
                           "cada repetición. La rampa de PWM no se usa durante la prueba."))
        fv.addWidget(c2)

        c3, l3 = card("Correr")
        br = QHBoxLayout()
        self.start_btn = button("Iniciar", "play", "Sube la prueba a la STM32 y la corre", slot=self.start,
                                ico="play")
        self.cont_btn = button("Continuar", "", "Siguiente repetición", slot=self.next_rep, ico="right")
        self.stop_btn = button("Detener", "danger", slot=self.abort, ico="stop")
        br.addWidget(self.start_btn)
        br.addWidget(self.cont_btn)
        br.addWidget(self.stop_btn)
        l3.addLayout(br)
        self.status = muted("Listo.")
        l3.addWidget(self.status)
        self.prog = QProgressBar()
        self.prog.setRange(0, 1000)
        self.prog.setTextVisible(False)
        self.prog.setFixedHeight(6)
        l3.addWidget(self.prog)
        br2 = QHBoxLayout()
        self.redl_btn = button("Volver a descargar", "", "Pide otra vez los datos que tiene la STM32",
                               slot=self.redownload, ico="download")
        self.open_btn = button("Abrir carpeta", "", slot=self.open_folder, ico="folder")
        br2.addWidget(self.redl_btn)
        br2.addWidget(self.open_btn)
        l3.addLayout(br2)
        self.out = faint("")
        l3.addWidget(self.out)
        fv.addWidget(c3)
        fv.addStretch(1)
        root.addWidget(scrollable(form, 360))

        # ---------------- gráficas
        right = QVBoxLayout()
        right.setSpacing(10)
        pc, pl = card("Entrada (cada rueda)")
        self.p_in = pg.PlotWidget()
        style_plot(self.p_in.getPlotItem(), "PWM (%)", "t (s)")
        legend(self.p_in.getPlotItem())
        self.c_in_l = self.p_in.plot(pen=pg.mkPen(REP_COLORS[0], width=2), name="izq.")
        self.c_in_r = self.p_in.plot(pen=pg.mkPen(REP_COLORS[1], width=2, style=pg.QtCore.Qt.DashLine),
                                     name="der.")
        pl.addWidget(self.p_in)
        right.addWidget(pc, 2)
        self.out_card, rl = card("Respuesta")
        orow = QHBoxLayout()
        self.p_out = pg.PlotWidget()
        style_plot(self.p_out.getPlotItem(), "mm/s", "t (s)")
        legend(self.p_out.getPlotItem())
        orow.addWidget(self.p_out, 3)
        self.p_xy = pg.PlotWidget()
        style_plot(self.p_xy.getPlotItem(), "y (m)", "x (m)")
        self.p_xy.setAspectLocked(True)
        orow.addWidget(self.p_xy, 2)
        rl.addLayout(orow)
        right.addWidget(self.out_card, 3)
        root.addLayout(right, 1)

        self.timer = QTimer(self, interval=500, timeout=self._tick)
        self.timer.start()
        self._kind_changed(0)
        self._buttons()

    # ------------------------------------------------ configuración
    def config(self) -> ID.IdentConfig:
        kind = (ID.STEP, ID.PRBS, ID.FISHHOOK, ID.DLC)[self._kind]
        return ID.IdentConfig(
            type=kind, u0=self.u0.value(), x=self.x.value(),
            lo=self.lo.value(), hi=self.hi.value(), pre_ms=self.pre.value(),
            hold_ms=self.fhold.value() if kind == ID.FISHHOOK else self.hold.value(),
            post_ms=self.post.value(), bit_ms=self.bit.value(), order=self.order.value(),
            periods=self.periods.value(), binary=self.levels.currentIndex() == 1, seed=self.seed.value(),
            stop_on_obstacle=self.obst.isChecked(), base=self.base.value(), d1=self.d1.value(),
            d2=self.d2.value(), ramp_ms=self.ramp.value(), dwell_ms=self.dwell.value(),
            amp=self.amp.value(), period_ms=self.period.value(), gap_ms=self.gap.value(),
            direction=1 if self.side.currentIndex() == 0 else -1, closed=self.closed.isChecked())

    def _kind_changed(self, i: int = 0) -> None:
        self._kind = i
        self.kind.set(i)
        show = {0: {"all", "single", "step"}, 1: {"all", "single", "prbs"},
                2: {"all", "man", "fish"}, 3: {"all", "man", "dlc"}}[i]
        for ql, w, kind in self._rows:
            ql.setVisible(kind in show)
            w.setVisible(kind in show)
        self.kind_note.setText([
            "Mismo PWM a las dos ruedas: identifica PWM → velocidad.",
            "Mismo PWM a las dos ruedas: identifica PWM → velocidad.",
            "Giro δ = diferencia de PWM: izq = avance − δ, der = avance + δ. Avanza recto, gira a δ₁, "
            "espera, gira al otro lado hasta δ₂ con la misma rapidez, sostiene y regresa a recto.",
            "Giro δ = diferencia de PWM. Un periodo de seno = un cambio de carril; luego recto y el "
            "seno al revés para regresar al carril original (lazo abierto, sin conos).",
        ][i])
        is_man = i >= 2
        self.out_card.title.setText("Respuesta: giro (°/s)" if is_man else "Respuesta: velocidad de rueda")
        self.p_xy.setVisible(is_man)
        self.p_out.getPlotItem().setLabel("left", "°/s" if is_man else "mm/s")
        self._update_preview()

    def _update_preview(self, *_a) -> None:
        cfg = self.config()
        err = cfg.check()
        warn = cfg.warning()
        total = cfg.total_ms() / 1000
        unit = "% de vmax_mm" if cfg.closed else "% de PWM"
        self.p_in.getPlotItem().setLabel("left", unit)
        self.dur.setText(f"Dura {total:.2f} s · {cfg.total_ms() // ID.TICK_MS} muestras · valores en {unit}"
                         + (f"  ⚠ {err}" if err else f"  (máx. {ID.MAX_SAMPLES * ID.TICK_MS / 1000:.0f} s)")
                         + (f"  ⚠ {warn}" if warn and not err else ""))
        if err:
            self.c_in_l.setData([], [])
            self.c_in_r.setData([], [])
            return
        ul, ur = ID.generate(cfg)
        t = np.arange(len(ul)) * ID.TICK_MS / 1000
        self.c_in_l.setData(t, ul)
        self.c_in_r.setData(t, ur)

    # ------------------------------------------------ flujo
    def _buttons(self) -> None:
        busy = self.state in (self.RUNNING, self.DOWNLOADING, self.RESTING)
        self.start_btn.setEnabled(self.state == self.IDLE)
        self.cont_btn.setVisible(self.state == self.PAUSED)
        self.stop_btn.setEnabled(busy or self.state == self.PAUSED)
        self.redl_btn.setEnabled(self.state in (self.IDLE, self.PAUSED) and self.cfg is not None)
        self.open_btn.setEnabled(self.folder is not None)
        for _ql, w, _k in self._rows:
            w.setEnabled(self.state == self.IDLE)
        self.closed.setEnabled(self.state == self.IDLE)
        self.kind.setEnabled(self.state == self.IDLE)

    def _set(self, state: int, text: str) -> None:
        self.state = state
        self.status.setText(text)
        self._buttons()

    def start(self) -> None:
        if not self.ctx.is_connected():
            self.status.setText("Conéctate a la STM32 primero.")
            return
        cfg = self.config()
        err = cfg.check()
        if err:
            self.status.setText(err)
            return
        self.cfg = cfg
        self.reps_total = self.reps.value()
        self.rep = 0
        self.all_rows, self.rep_info = [], []
        self.folder = ID.new_folder(Path(storage.data_dir()), cfg)
        self.out.setText(str(self.folder))
        self.p_out.clear()
        self.p_xy.clear()
        legend(self.p_out.getPlotItem())
        self.ctx.log("sys", f"Identificación: {cfg.describe()} × {self.reps_total}. Datos en {self.folder}")
        self.next_rep()

    def next_rep(self) -> None:
        if not self.ctx.is_connected():
            self.status.setText("Sin conexión: conéctate y pulsa Continuar.")
            self.state = self.PAUSED
            self._buttons()
            return
        self.rep += 1
        self.dl = ID.Download()
        self.retries = 0
        self.t_start = time.monotonic()
        self.last_rx = self.t_start
        self.ctx.send_cmd(self.cfg.command())
        self._set(self.RUNNING, f"Repetición {self.rep}/{self.reps_total}: corriendo…")

    def abort(self) -> None:
        if self.state == self.RUNNING:
            self.ctx.send_cmd("I,A\n")      # la STM32 se detiene y guarda lo que alcanzó
            return
        self._set(self.IDLE, f"Detenido. {len(self.rep_info)} repetición(es) guardada(s).")

    def redownload(self) -> None:
        if not self.ctx.is_connected() or self.cfg is None:
            return
        if self.state == self.IDLE and self.rep == 0:
            self.rep = 1
        self.dl = ID.Download()
        self.retries = 0
        self.last_rx = time.monotonic()
        self.ctx.send_cmd("I,D\n")
        self._set(self.DOWNLOADING, f"Repetición {self.rep}: descargando…")

    def open_folder(self) -> None:
        if self.folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))

    # ------------------------------------------------ mensajes de la STM32
    def on_ident(self, kind: str, parts: list[str]) -> None:
        self.last_rx = time.monotonic()
        if kind == "IDX":
            self.ctx.log("err", f"Identificación: {parts[0] if parts else ''}")
            if self.state in (self.RUNNING, self.DOWNLOADING):
                self._set(self.IDLE, f"La STM32 respondió: {parts[0] if parts else 'error'}")
            return
        if kind == "IDS":
            return
        if kind == "IDQ":                       # respuesta a I,Q (tras un hueco sin noticias)
            st = int(parts[0]) if parts else 0
            if self.state == self.RUNNING and st == 2:
                self._request_download()
            return
        if kind == "IDF":
            n, reason = int(parts[0]), int(parts[1])
            self.ctx.log("sys" if reason == 0 else "err",
                         f"Identificación: repetición {self.rep} {ID.END_REASON.get(reason, reason)} ({n} muestras)")
            if self.state == self.RUNNING:
                self._request_download()
            return
        if self.state != self.DOWNLOADING:
            return
        ok = self.dl.feed(kind, parts)
        if not ok:
            self.ctx.log("err", f"Bloque {parts[0]} llegó dañado; se vuelve a pedir.")
        nb = max(1, self.dl.nblocks())
        self.prog.setValue(int(1000 * len(self.dl.blocks) / nb))
        if kind == "IDE":
            if self.dl.complete():
                self._save_rep()
            elif self.dl.n:
                self._fix_missing()

    def _request_download(self) -> None:
        self.dl = ID.Download()
        self.ctx.send_cmd("I,D\n")
        self._set(self.DOWNLOADING, f"Repetición {self.rep}/{self.reps_total}: descargando…")

    def _fix_missing(self) -> None:
        miss = self.dl.missing()
        self.retries += 1
        if self.retries > 6:
            self._set(self.IDLE, f"Faltan {len(miss)} bloques después de varios intentos. "
                                 "Pulsa «Volver a descargar».")
            return
        self.status.setText(f"Repetición {self.rep}: pidiendo {len(miss)} bloque(s) que faltaron…")
        for b in miss[:20]:
            self.ctx.send_cmd(f"I,D,{b}\n")

    def _save_rep(self) -> None:
        p = self.ctx.params_tab
        mm_l = ID.mm_per_tick(p.value("cpr_l", 493.87), p.value("wheel_mm", 102))
        mm_r = ID.mm_per_tick(p.value("cpr_r", 493.69), p.value("wheel_mm", 102))
        rows = ID.to_rows(self.rep, self.dl, mm_l, mm_r, p.value("track_mm", 197.1), self.cfg,
                          p.value("vmax_mm", 600))
        name = f"rep{self.rep:02d}.csv"
        ID.write_csv(self.folder / name, rows)
        self.all_rows = [r for r in self.all_rows if r[0] != self.rep] + rows
        ID.write_csv(self.folder / "todas.csv", self.all_rows)
        self.rep_info = [r for r in self.rep_info if r["rep"] != self.rep]
        self.rep_info.append({"rep": self.rep, "n": self.dl.n, "reason": self.dl.reason, "file": name})
        params = {k: p.value(k, 0) for k in ("cpr_l", "cpr_r", "wheel_mm", "track_mm", "vmax_mm")}
        ID.write_info(self.folder, self.cfg, params, self.rep_info)
        self._plot_rep(rows)
        self.prog.setValue(1000)
        if self.rep >= self.reps_total:
            self._set(self.IDLE, f"Listo: {self.rep} repetición(es) en {self.folder.name}/todas.csv")
            self.ctx.log("sys", f"Identificación guardada en {self.folder}")
        elif self.pause.isChecked():
            self._set(self.PAUSED, f"Repetición {self.rep} guardada. Regresa el robot y pulsa Continuar.")
        else:
            self.rest_left = float(self.rest.value())
            self._set(self.RESTING, f"Repetición {self.rep} guardada. Siguiente en {self.rest_left:.0f} s…")

    def _plot_rep(self, rows: list[list]) -> None:
        t = [r[1] for r in rows]
        col = REP_COLORS[(self.rep - 1) % len(REP_COLORS)]
        if self.cfg.is_maneuver():
            self.p_out.plot(t, [r[14] for r in rows], pen=pg.mkPen(col, width=2), name=f"gyro rep {self.rep}")
            if self.rep == 1:
                self.p_out.plot(t, [r[11] for r in rows], pen=pg.mkPen(col, width=1, style=pg.QtCore.Qt.DashLine),
                                name="ruedas")
            self.p_xy.plot([r[12] / 1000 for r in rows], [r[13] / 1000 for r in rows], pen=pg.mkPen(col, width=2))
            return
        self.p_out.plot(t, [r[8] for r in rows], pen=pg.mkPen(col, width=2), name=f"v rep {self.rep}")
        if self.cfg.closed and self.rep == 1:
            self.p_out.plot(t, [(r[15] + r[16]) / 2 for r in rows],
                            pen=pg.mkPen(col, width=1, style=pg.QtCore.Qt.DotLine), name="referencia")
        if self.rep == 1:
            self.p_out.plot(t, [r[6] for r in rows], pen=pg.mkPen(col, width=1, style=pg.QtCore.Qt.DashLine),
                            name="izq.")
            self.p_out.plot(t, [r[7] for r in rows], pen=pg.mkPen(col, width=1, style=pg.QtCore.Qt.DotLine),
                            name="der.")

    # ------------------------------------------------ reloj (huecos, descansos, reconexiones)
    def _tick(self) -> None:
        now = time.monotonic()
        if self.state == self.RUNNING and self.cfg:
            el = now - self.t_start
            total = self.cfg.total_ms() / 1000
            self.prog.setValue(int(1000 * min(1.0, el / max(total, 0.01))))
            # sin el aviso de fin: puede que se haya caído el enlace; pregunta el estado
            if el > total + 3 and now - self.last_rx > 2 and self.ctx.is_connected():
                self.last_rx = now
                self.ctx.send_cmd("I,Q\n")
        elif self.state == self.DOWNLOADING and now - self.last_rx > 4 and self.ctx.is_connected():
            self.last_rx = now
            if self.dl.n == 0:
                self.retries += 1
                if self.retries > 5:
                    self._set(self.IDLE, "La STM32 no manda los datos. Pulsa «Volver a descargar».")
                    return
                self.ctx.send_cmd("I,D\n")
            else:
                self._fix_missing()
        elif self.state == self.RESTING:
            self.rest_left -= 0.5
            if self.rest_left <= 0:
                self.next_rep()
            else:
                self.status.setText(f"Repetición {self.rep} guardada. Siguiente en {self.rest_left:.0f} s…")
