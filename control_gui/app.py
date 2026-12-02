"""Ventana principal de GUI Beatrix."""
from __future__ import annotations

import csv
import math
import os
import sys
import time
from collections import deque

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEvent, QObject, QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QSlider, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from . import __version__
from . import protocol as P
from . import routines as R
from . import storage
from . import theme as T
from .analysis import DataBuffer, last_step_metrics
from .link import DEMO_PORT, BaseLink, DemoLink, SerialLink, list_serial_ports
from .robot import RobotGeometry
from .sim import START_POSE, WALLS
from .ui_common import Stat, button, card, field, legend, muted, restyle, style_plot
from .ui_help import ManualDialog
from .ui_params import ParamsTab
from .ui_pins import PinsTab
from .ui_robot import RobotTab
from .ui_routines import RoutinesTab, fmt_dur

BAUDS = ["9600", "19200", "38400", "57600", "115200", "230400", "460800"]
TIME_MODES = [("Auto", "auto"), ("Reloj de la PC", "pc"), ("t del MCU en s", "s"),
              ("t del MCU en ms", "ms")]
MODE_NAMES = {0: "Automático", 1: "Manual", 2: "Evasión"}


class DPad(QWidget):
    """Cruceta: ↑ ↓ avance/reversa, ← → giro, ■ paro."""

    def __init__(self, on_stop) -> None:
        super().__init__()
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(6)
        self.btn = {}
        for name, txt, r, c in [("up", "▲", 0, 1), ("left", "◀", 1, 0), ("right", "▶", 1, 2),
                                ("down", "▼", 2, 1)]:
            b = QPushButton(txt, objectName="pad")
            b.setFocusPolicy(Qt.NoFocus)
            g.addWidget(b, r, c)
            self.btn[name] = b
        stop = QPushButton("■", objectName="pad")
        stop.setFocusPolicy(Qt.NoFocus)
        stop.setToolTip("Paro (Espacio)")
        stop.setStyleSheet(f"color: {T.ERR};")
        stop.clicked.connect(on_stop)
        g.addWidget(stop, 1, 1)

    def pressed(self) -> set[str]:
        return {k for k, b in self.btn.items() if b.isDown()}


class KeyFilter(QObject):
    """WASD / flechas / espacio a nivel aplicación."""

    MAP = {Qt.Key_W: "up", Qt.Key_Up: "up", Qt.Key_S: "down", Qt.Key_Down: "down",
           Qt.Key_A: "left", Qt.Key_Left: "left", Qt.Key_D: "right", Qt.Key_Right: "right"}

    def __init__(self, win: "MainWindow") -> None:
        super().__init__()
        self.win = win
        self.keys: set[str] = set()

    def eventFilter(self, obj, ev):  # noqa: N802
        et = ev.type()
        if et not in (QEvent.KeyPress, QEvent.KeyRelease):
            return False
        if not self.win.isActiveWindow():
            return False
        fw = QApplication.focusWidget()
        if isinstance(fw, (QLineEdit, QAbstractSpinBox, QPlainTextEdit, QComboBox)):
            return False
        if ev.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            return False
        key = ev.key()
        if et == QEvent.KeyPress and key in (Qt.Key_Space, Qt.Key_Escape):
            if not ev.isAutoRepeat():
                self.win.emergency_stop()
            return True
        if key in self.MAP and self.win.mode == P.MODE_MANUAL:
            if ev.isAutoRepeat():
                return True
            if et == QEvent.KeyPress:
                self.keys.add(self.MAP[key])
            else:
                self.keys.discard(self.MAP[key])
            return True
        return False


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Beatrix · Control Link")
        self.resize(1440, 880)
        self.settings = QSettings("Beatrix", "ControlLink")
        self.config = storage.load_config()
        self.geom = (RobotGeometry.from_dict(self.config["geometry"]) if "geometry" in self.config
                     else RobotGeometry())
        if (self.geom.v_max, self.geom.w_max) == (0.5, 3.0):  # defaults de v0.2 (antes de saber los 140 RPM)
            d = RobotGeometry()
            self.geom.v_max, self.geom.w_max = d.v_max, d.w_max

        self.link: BaseLink | None = None
        self.buf = DataBuffer()
        self.mode = P.MODE_AUTO
        self.paused = False
        self.t_origin: float | None = None
        self.mcu_t_offset = 0.0
        self.mcu_t_last: float | None = None
        self.rate_hist: deque[tuple[float, int]] = deque(maxlen=60)
        self.last_drive: tuple[float, float] | None = None
        self.last_drive_tx = 0.0
        self.last = (math.nan, math.nan, math.nan)
        self.recorder = R.Recorder()
        self.countdown_left = 0
        self.player: R.Player | None = None
        self.play_t0 = 0.0
        self.play_name = ""
        self.onboard_n = 0
        self.onboard_running = False
        self.paced: deque[str] = deque()
        self.logger = storage.SessionLogger()
        self.reconnect_left = 0
        self.last_port: tuple[str, int] | None = None
        self.was_connected = False

        self.params_tab = None
        self.pins_tab = None
        self._build()
        self.keyfilter = KeyFilter(self)
        QApplication.instance().installEventFilter(self.keyfilter)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.toggle_record)
        QShortcut(QKeySequence("F5"), self, activated=lambda: self.routines_tab.play())
        QShortcut(QKeySequence("F1"), self, activated=self.show_manual)
        QShortcut(QKeySequence("Ctrl+1"), self, activated=lambda: self.set_mode(P.MODE_AUTO))
        QShortcut(QKeySequence("Ctrl+2"), self, activated=lambda: self.set_mode(P.MODE_MANUAL))
        QShortcut(QKeySequence("Ctrl+3"), self, activated=lambda: self.set_mode(P.MODE_AVOID))

        self.refresh_ports()
        self._restore()

        self.tick = QTimer(self, interval=33, timeout=self._on_tick)
        self.tick.start()
        self.port_timer = QTimer(self, interval=2500, timeout=self._auto_refresh_ports)
        self.port_timer.start()
        self.drive_timer = QTimer(self, interval=50, timeout=self._drive_tick)
        self.drive_timer.start()
        self.metrics_timer = QTimer(self, interval=400, timeout=self._update_metrics)
        self.metrics_timer.start()
        self.paced_timer = QTimer(self, interval=35, timeout=self._paced_tick)
        self.paced_timer.start()
        self.countdown_timer = QTimer(self, interval=1000, timeout=self._countdown_tick)
        self.reconnect_timer = QTimer(self, interval=3000, timeout=self._try_reconnect)

    # ================================================================ layout
    def _build(self) -> None:
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        top = QFrame(objectName="topbar")
        top.setFixedHeight(52)
        th = QHBoxLayout(top)
        th.setContentsMargins(18, 0, 14, 0)
        th.addWidget(QLabel("BEATRIX", objectName="brand"))
        th.addSpacing(8)
        th.addWidget(QLabel("Control Link · STM32 F446RE", objectName="brandSub"))
        th.addStretch(1)
        self.rec_pill = QLabel(objectName="recPill")
        self.rec_pill.setVisible(False)
        th.addWidget(self.rec_pill)
        self.play_pill = QLabel(objectName="playPill")
        self.play_pill.setVisible(False)
        th.addWidget(self.play_pill)
        th.addSpacing(8)
        self.rate_lbl = QLabel("", objectName="brandSub")
        th.addWidget(self.rate_lbl)
        th.addSpacing(10)
        self.status = QLabel(objectName="pill")
        th.addWidget(self.status)
        th.addSpacing(8)
        th.addWidget(button("Manual  F1", "ghost", "Manual de usuario", slot=self.show_manual))
        v.addWidget(top)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        v.addLayout(body, 1)

        side = QFrame(objectName="sidebar")
        side.setFixedWidth(320)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(14, 14, 14, 14)
        iv.setSpacing(12)
        scroll.setWidget(inner)
        sv.addWidget(scroll)
        body.addWidget(side)
        iv.addWidget(self._build_connection())
        iv.addWidget(self._build_mode())
        iv.addWidget(self._build_live())
        iv.addWidget(self._build_metrics())
        iv.addStretch(1)

        main = QWidget()
        mv = QVBoxLayout(main)
        mv.setContentsMargins(16, 8, 16, 12)
        mv.setSpacing(8)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._build_response_tab(), "Respuesta")
        self.robot_tab = RobotTab(self)
        self.tabs.addTab(self.robot_tab, "Robot")
        self.routines_tab = RoutinesTab(self)
        self.tabs.addTab(self.routines_tab, "Rutinas")
        self.pins_tab = PinsTab(self)
        self.tabs.addTab(self.pins_tab, "Pines")
        self.params_tab = ParamsTab(self)
        self.tabs.addTab(self.params_tab, "Parámetros")
        cons = button("Consola", "ghost", checkable=True)
        cons.toggled.connect(lambda on: self.console_box.setVisible(on))
        self.cons_btn = cons
        self.tabs.setCornerWidget(cons, Qt.TopRightCorner)
        mv.addWidget(self.tabs, 1)
        mv.addWidget(self._build_console())
        body.addWidget(main, 1)
        self._set_status("idle")

    def _build_connection(self) -> QWidget:
        f, lay = card("Conexión")
        row = QHBoxLayout()
        row.setSpacing(6)
        self.port_cb = QComboBox()
        self.port_cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        row.addWidget(self.port_cb, 1)
        row.addWidget(button("↻", "ghost", "Buscar puertos", slot=self.refresh_ports))
        w = QWidget()
        w.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(field("Puerto", w))
        g = QHBoxLayout()
        g.setSpacing(8)
        self.baud_cb = QComboBox()
        self.baud_cb.setEditable(True)
        self.baud_cb.addItems(BAUDS)
        self.baud_cb.setToolTip("HC-05/HC-06 de fábrica: 9600. Debe coincidir con el UART de la STM32.")
        g.addWidget(field("Baudios", self.baud_cb), 1)
        self.tmode_cb = QComboBox()
        for name, key in TIME_MODES:
            self.tmode_cb.addItem(name, key)
        self.tmode_cb.setToolTip("Auto: usa el tiempo del MCU si la línea trae 4 valores "
                                 "(sin punto = ms); si no, el reloj de la PC.")
        g.addWidget(field("Tiempo", self.tmode_cb), 1)
        lay.addLayout(g)
        r2 = QHBoxLayout()
        r2.setSpacing(6)
        self.conn_btn = button("Conectar", "primary", slot=self.toggle_connection)
        r2.addWidget(self.conn_btn, 1)
        r2.addWidget(button("Info", "", "Pide a la STM32 su versión de firmware (?)",
                            slot=lambda: self.send_cmd(P.cmd_info())))
        lay.addLayout(r2)
        self.conn_hint = muted("")
        self.conn_hint.setVisible(False)
        lay.addWidget(self.conn_hint)
        return f

    def _build_mode(self) -> QWidget:
        f, lay = card("Modo")
        seg = QHBoxLayout()
        seg.setSpacing(0)
        self.mode_btns = []
        for i, (txt, obj) in enumerate([("Auto", "segL"), ("Manual", "seg3"), ("Evasión", "segR")]):
            b = QPushButton(txt, objectName=obj, checkable=True)
            b.setToolTip(f"Ctrl+{i + 1}")
            b.clicked.connect(lambda _c=False, m=i: self.set_mode(m))
            seg.addWidget(b, 1)
            self.mode_btns.append(b)
        self.mode_btns[0].setChecked(True)
        lay.addLayout(seg)
        self.mode_pages = []

        # Auto
        a = QWidget()
        al = QVBoxLayout(a)
        al.setContentsMargins(0, 4, 0, 0)
        al.setSpacing(8)
        rr = QHBoxLayout()
        rr.setSpacing(6)
        self.ref_spin = QDoubleSpinBox()
        self.ref_spin.setRange(-1e6, 1e6)
        self.ref_spin.setDecimals(3)
        self.ref_spin.setValue(1.0)
        self.ref_spin.setSingleStep(0.1)
        self.ref_spin.lineEdit().returnPressed.connect(self.send_reference)
        rr.addWidget(self.ref_spin, 1)
        rr.addWidget(button("Enviar", "primary", slot=self.send_reference))
        rw = QWidget()
        rw.setLayout(rr)
        rr.setContentsMargins(0, 0, 0, 0)
        al.addWidget(field("Referencia r", rw))
        quick = QHBoxLayout()
        quick.setSpacing(6)
        quick.addWidget(button("r = 0", "", slot=lambda: self.send_reference(0.0)), 1)
        quick.addWidget(button("Invertir", "", slot=lambda: self.send_reference(-self.ref_spin.value())), 1)
        quick.addWidget(button("Paro", "danger", slot=self.emergency_stop), 1)
        al.addLayout(quick)
        al.addWidget(muted("El modelo de control todavía está pendiente: la STM32 decide qué hace con r."))
        self.mode_pages.append(a)
        lay.addWidget(a)

        # Manual
        m = QWidget()
        ml = QVBoxLayout(m)
        ml.setContentsMargins(0, 4, 0, 0)
        ml.setSpacing(10)
        pad_row = QHBoxLayout()
        pad_row.addStretch(1)
        self.dpad = DPad(self.emergency_stop)
        pad_row.addWidget(self.dpad)
        pad_row.addStretch(1)
        ml.addLayout(pad_row)
        sp = QHBoxLayout()
        sp.addWidget(QLabel("Velocidad", objectName="muted"))
        self.speed = QSlider(Qt.Horizontal)
        self.speed.setRange(5, 100)
        self.speed.setValue(50)
        self.speed.setFocusPolicy(Qt.NoFocus)
        sp.addWidget(self.speed, 1)
        self.speed_lbl = QLabel("50 %", objectName="muted")
        self.speed_lbl.setFixedWidth(40)
        self.speed.valueChanged.connect(lambda x: self.speed_lbl.setText(f"{x} %"))
        sp.addWidget(self.speed_lbl)
        ml.addLayout(sp)
        rec_row = QHBoxLayout()
        rec_row.setSpacing(6)
        self.rec_btn = button("●  REC", "rec", "Graba una rutina con lo que manejes (Ctrl+R)",
                              slot=self.toggle_record, checkable=True)
        rec_row.addWidget(self.rec_btn, 1)
        rec_row.addWidget(button("▶ Rutina", "play", "Reproduce la rutina seleccionada en la pestaña Rutinas (F5)",
                                 slot=lambda: self.routines_tab.play()), 1)
        ml.addLayout(rec_row)
        ml.addWidget(muted("W A S D o flechas · Espacio = paro · Ctrl+R = grabar"))
        self.mode_pages.append(m)
        lay.addWidget(m)
        m.setVisible(False)

        # Evasión
        e = QWidget()
        el = QVBoxLayout(e)
        el.setContentsMargins(0, 4, 0, 0)
        el.setSpacing(8)
        g = QHBoxLayout()
        g.setSpacing(8)
        self.ev_stop = QDoubleSpinBox()
        self.ev_stop.setRange(2, 400)
        self.ev_stop.setDecimals(0)
        self.ev_stop.setSuffix(" cm")
        self.ev_slow = QDoubleSpinBox()
        self.ev_slow.setRange(2, 400)
        self.ev_slow.setDecimals(0)
        self.ev_slow.setSuffix(" cm")
        g.addWidget(field("Frenar a", self.ev_stop), 1)
        g.addWidget(field("Bajar vel. a", self.ev_slow), 1)
        el.addLayout(g)
        self.ev_stop.editingFinished.connect(lambda: self._ev_param("d_stop", self.ev_stop.value()))
        self.ev_slow.editingFinished.connect(lambda: self._ev_param("d_slow", self.ev_slow.value()))
        er = QHBoxLayout()
        er.setSpacing(6)
        er.addWidget(button("Iniciar", "play", "Manda M,2: la STM32 evade sola", slot=self.start_avoid), 1)
        er.addWidget(button("Detener", "danger", slot=self.emergency_stop), 1)
        el.addLayout(er)
        el.addWidget(muted("El algoritmo corre en la STM32 con los 4 ultrasónicos. Aquí se activa, "
                           "se ajusta y se ve en la pestaña Robot."))
        self.mode_pages.append(e)
        lay.addWidget(e)
        e.setVisible(False)
        return f

    def _build_live(self) -> QWidget:
        f, lay = card("En vivo")
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(10)
        self.s_r = Stat("Referencia r", T.C_REF)
        self.s_y = Stat("Salida y", T.C_Y)
        self.s_u = Stat("Entrada u", T.C_U)
        self.s_e = Stat("Error e = r − y", T.C_E)
        g.addWidget(self.s_r, 0, 0)
        g.addWidget(self.s_y, 0, 1)
        g.addWidget(self.s_u, 1, 0)
        g.addWidget(self.s_e, 1, 1)
        lay.addLayout(g)
        return f

    def _build_metrics(self) -> QWidget:
        f, lay = card("Último escalón")
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(10)
        self.m_os = Stat("Sobreimpulso Mp", T.TEXT)
        self.m_tr = Stat("Subida tr (10–90 %)", T.TEXT)
        self.m_ts = Stat("Asentamiento ts (2 %)", T.TEXT)
        self.m_ess = Stat("Error estacionario", T.TEXT)
        for i, s in enumerate([self.m_os, self.m_tr, self.m_ts, self.m_ess]):
            s.v.setStyleSheet("font-size: 15px;")
            g.addWidget(s, i // 2, i % 2)
        lay.addLayout(g)
        self.m_hint = muted("Cambia la referencia para medir.")
        lay.addWidget(self.m_hint)
        return f

    def _build_response_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 8, 0, 0)
        v.setSpacing(10)
        h = QHBoxLayout()
        h.setSpacing(6)
        h.addWidget(QLabel("Respuesta del sistema", objectName="h2"))
        h.addStretch(1)
        h.addWidget(QLabel("Ventana", objectName="muted"))
        self.win_spin = QSpinBox()
        self.win_spin.setRange(1, 600)
        self.win_spin.setValue(10)
        self.win_spin.setSuffix(" s")
        self.win_spin.setFixedWidth(72)
        h.addWidget(self.win_spin)
        h.addSpacing(6)
        self.err_chk = QCheckBox("Error")
        self.err_chk.toggled.connect(self._toggle_error)
        h.addWidget(self.err_chk)
        self.auto_chk = QCheckBox("Auto-escala")
        self.auto_chk.setChecked(True)
        self.auto_chk.toggled.connect(self._autoscale_changed)
        h.addWidget(self.auto_chk)
        h.addSpacing(6)
        self.pause_btn = button("Pausar", "ghost", checkable=True)
        self.pause_btn.toggled.connect(self._pause)
        h.addWidget(self.pause_btn)
        h.addWidget(button("Limpiar", "ghost", slot=self.clear_data))
        h.addWidget(button("Exportar CSV", "ghost", slot=self.export_csv))
        h.addWidget(button("Imagen", "ghost", "Guarda las gráficas como PNG", slot=self.export_png))
        v.addLayout(h)

        pg.setConfigOptions(antialias=True, background=T.BG_BASE, foreground=(230, 230, 230, 184))
        frame, fl = card()
        fl.setContentsMargins(6, 6, 6, 6)
        self.glw = pg.GraphicsLayoutWidget()
        self.glw.setBackground(T.BG_SURFACE)
        fl.addWidget(self.glw)
        self.p1 = self.glw.addPlot(row=0, col=0)
        style_plot(self.p1, "r, y")
        self.p1.setClipToView(True)
        self.p1.setDownsampling(auto=True, mode="peak")
        self.leg1 = legend(self.p1)
        self.leg1.setColumnCount(3)
        self.c_r = self.p1.plot(name="Referencia r", pen=pg.mkPen(T.C_REF, width=1.6, style=Qt.DashLine))
        self.c_y = self.p1.plot(name="Salida y", pen=pg.mkPen(T.C_Y, width=2))
        self.c_e = pg.PlotDataItem(pen=pg.mkPen(T.C_E, width=1.2))
        self.p2 = self.glw.addPlot(row=1, col=0)
        style_plot(self.p2, "u", "tiempo [s]")
        self.p2.setClipToView(True)
        self.p2.setDownsampling(auto=True, mode="peak")
        legend(self.p2)
        self.c_u = self.p2.plot(name="Entrada u", pen=pg.mkPen(T.C_U, width=1.8))
        self.p2.setXLink(self.p1)
        self.glw.ci.layout.setRowStretchFactor(0, 3)
        self.glw.ci.layout.setRowStretchFactor(1, 2)
        self.glw.ci.layout.setSpacing(8)
        v.addWidget(frame, 1)
        return w

    def _build_console(self) -> QWidget:
        self.console_box, lay = card()
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(6)
        self.console = QPlainTextEdit(objectName="console")
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(3000)
        self.console.setFixedHeight(150)
        lay.addWidget(self.console)
        row = QHBoxLayout()
        self.cmd = QLineEdit()
        self.cmd.setPlaceholderText("Comando manual para la STM32 (ej. R,2.5 · K,kp,1.5 · ?) y Enter")
        self.cmd.returnPressed.connect(self._send_raw)
        row.addWidget(self.cmd, 1)
        self.show_tx = QCheckBox("Mostrar TX")
        row.addWidget(self.show_tx)
        self.show_tel = QCheckBox("Mostrar TEL")
        row.addWidget(self.show_tel)
        lay.addLayout(row)
        self.console_box.setVisible(False)
        return self.console_box

    # ================================================================ estado / log
    def _set_status(self, kind: str, text: str = "") -> None:
        colors = {"idle": T.H_DIM, "busy": T.WARN, "ok": T.OK, "warn": T.WARN, "err": T.ERR}
        labels = {"idle": "Desconectado", "busy": "Conectando…", "ok": "Conectado",
                  "warn": "Sin datos", "err": "Error"}
        self.status.setText(f'<span style="color:{colors[kind]}">●</span>&nbsp; {text or labels[kind]}')
        self._status_kind = kind

    def log(self, kind: str, text: str, force: bool = False) -> None:
        if kind == "tx" and not force and not self.show_tx.isChecked():
            return
        col = {"rx": T.H_TEXT_2, "tx": T.C_Y, "sys": T.H_MUTED, "err": T.ERR}.get(kind, T.H_TEXT_2)
        prefix = {"rx": "←", "tx": "→", "sys": "·", "err": "!"}.get(kind, " ")
        ts = time.strftime("%H:%M:%S")
        safe = text.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>&nbsp;&nbsp;")
        self.console.appendHtml(f'<span style="color:{T.H_DIM}">{ts}</span> '
                                f'<span style="color:{col}">{prefix} {safe}</span>')
        if kind == "err" and not self.cons_btn.isChecked():
            self.cons_btn.setChecked(True)

    def _hint(self, text: str) -> None:
        self.conn_hint.setText(text)
        self.conn_hint.setVisible(bool(text))

    def show_manual(self) -> None:
        ManualDialog(self).exec()

    # ================================================================ ctx para las pestañas
    def is_connected(self) -> bool:
        return bool(self.link and self.link.connected)

    def send_cmd(self, text: str) -> bool:
        if self.is_connected():
            self.link.send(text)
            return True
        return False

    send = send_cmd

    def send_paced(self, lines: list[str]) -> None:
        """Manda varias líneas espaciadas 35 ms para no llenar el buffer de la STM32."""
        self.paced.extend(lines)

    def _paced_tick(self) -> None:
        if self.paced and self.is_connected():
            self.link.send(self.paced.popleft())
        elif self.paced and not self.is_connected():
            self.paced.clear()

    def param(self, name: str, default: float) -> float:
        return self.params_tab.value(name, default) if self.params_tab else default

    def us_order(self) -> list[int | None]:
        return self.pins_tab.us_order() if self.pins_tab else [0, 1, 2, 3]

    def on_pins_changed(self) -> None:
        pass

    def set_geometry(self, g: RobotGeometry) -> None:
        self.geom = g
        self.robot_tab.set_geometry(g)
        self.routines_tab.update_preview()

    def save_config(self) -> None:
        try:
            storage.save_config(self.config)
        except OSError as exc:
            self.log("err", f"No se pudo guardar config.json: {exc}")

    def on_data_dir_changed(self) -> None:
        self.routines_tab.refresh_list()
        self.log("sys", f"Carpeta de datos: {storage.data_dir()}")

    # ================================================================ puertos
    def refresh_ports(self) -> None:
        current = self.port_cb.currentData()
        ports = list_serial_ports()
        self.port_cb.blockSignals(True)
        self.port_cb.clear()
        for p in ports:
            self.port_cb.addItem(p.label, p.device)
        self.port_cb.addItem("Demo — STM32 simulada (sin hardware)", DEMO_PORT)
        idx = self.port_cb.findData(current) if current else -1
        self.port_cb.setCurrentIndex(idx if idx >= 0 else 0)
        self.port_cb.blockSignals(False)
        self._ports_sig = tuple(p.device for p in ports)
        bt = [p for p in ports if p.bluetooth]
        if not ports:
            self._hint("No hay puertos. Empareja el HC-05 en Bluetooth de Windows (PIN 1234 o 0000) "
                       "o usa el modo Demo.")
        elif bt:
            self._hint(f"{len(bt)} puerto(s) Bluetooth. Si uno no responde, prueba el otro "
                       "(Windows crea 2 por módulo).")
        else:
            self._hint("")

    def _auto_refresh_ports(self) -> None:
        if self.link and self.link.alive:
            return
        sig = tuple(p.device for p in list_serial_ports())
        if sig != getattr(self, "_ports_sig", None):
            self.refresh_ports()

    # ================================================================ conexión
    def toggle_connection(self) -> None:
        if self.link and self.link.alive:
            self.reconnect_left = 0
            self.reconnect_timer.stop()
            self.disconnect_link()
        elif self.reconnect_timer.isActive():
            self.reconnect_timer.stop()
            self.reconnect_left = 0
            self._set_status("idle")
            self.conn_btn.setText("Conectar")
        else:
            self.connect_link()

    def connect_link(self, port: str | None = None, baud: int | None = None, keep_data: bool = False) -> None:
        port = port or self.port_cb.currentData()
        if not port:
            return
        tmode = self.tmode_cb.currentData()
        unit = "auto" if tmode in ("auto", "pc") else tmode
        if port == DEMO_PORT:
            self.link = DemoLink(unit)
            self.robot_tab.set_arena(WALLS, START_POSE)
        else:
            try:
                baud = baud or int(self.baud_cb.currentText())
            except ValueError:
                QMessageBox.warning(self, "Baudios", "Valor de baudios inválido.")
                return
            self.link = SerialLink(port, baud, unit)
            self.robot_tab.set_arena(None, None)
            self.last_port = (port, baud)
        if not keep_data:
            self.clear_data()
            self.robot_tab.odo.reset()
            self.robot_tab.clear_trail()
        self.link.start()
        self._synced = False
        self.was_connected = False
        self.conn_btn.setText("Cancelar")
        self.conn_btn.setObjectName("")
        restyle(self.conn_btn)
        self._set_status("busy")
        self._save()

    def disconnect_link(self) -> None:
        self.stop_playback()
        if self.recorder.active:
            self.toggle_record()
        if self.link:
            if self.link.connected:
                self.link.send(P.cmd_stop())
                time.sleep(0.05)
            self.link.stop()
        self._drain_once()
        self.link = None
        self.logger.stop()
        self.paced.clear()
        self.conn_btn.setText("Conectar")
        self.conn_btn.setObjectName("primary")
        restyle(self.conn_btn)
        self._set_status("idle")
        self.rate_lbl.setText("")

    def _try_reconnect(self) -> None:
        if self.link and self.link.alive:
            self.reconnect_timer.stop()
            return
        if self.reconnect_left <= 0 or not self.last_port:
            self.reconnect_timer.stop()
            self._set_status("err", "Sin conexión")
            self.conn_btn.setText("Conectar")
            return
        self.reconnect_left -= 1
        self._set_status("busy", f"Reconectando… ({5 - self.reconnect_left}/5)")
        self.connect_link(*self.last_port, keep_data=True)

    # ================================================================ modos y comandos
    def set_mode(self, mode: int) -> None:
        if mode != P.MODE_MANUAL:
            self.stop_playback()
            if self.recorder.active:
                self.toggle_record()
        self.mode = mode
        for i, b in enumerate(self.mode_btns):
            b.setChecked(i == mode)
        for i, p in enumerate(self.mode_pages):
            p.setVisible(i == mode)
        self.keyfilter.keys.clear()
        self.send(P.cmd_stop())
        self.send(P.cmd_mode(mode))
        self.last_drive = None
        if mode == P.MODE_MANUAL:
            self.setFocus()

    def send_reference(self, value: float | None = None) -> None:
        if value is not None and not isinstance(value, bool):
            self.ref_spin.setValue(value)
        if self.mode != P.MODE_AUTO:
            self.set_mode(P.MODE_AUTO)
        if not self.send(P.cmd_reference(self.ref_spin.value())):
            self.log("sys", "No conectado: la referencia no se envió.")

    def start_avoid(self) -> None:
        if self.mode != P.MODE_AVOID:
            self.set_mode(P.MODE_AVOID)
        else:
            self.send(P.cmd_mode(P.MODE_AVOID))
        self._ev_param("d_stop", self.ev_stop.value())
        self._ev_param("d_slow", self.ev_slow.value())
        self.tabs.setCurrentWidget(self.robot_tab)

    def _ev_param(self, name: str, val: float) -> None:
        self.params_tab.set_value(name, val)
        self.send(P.cmd_param(name, val))

    def emergency_stop(self) -> None:
        self.keyfilter.keys.clear()
        self.stop_playback()
        if self.onboard_running:
            self.send(P.cmd_routine_abort())
            self.onboard_running = False
        self.send(P.cmd_stop())
        self.last_drive = (0.0, 0.0)
        self.last_drive_tx = time.perf_counter()
        if self.mode == P.MODE_AVOID:
            self.set_mode(P.MODE_MANUAL)

    def _send_raw(self) -> None:
        txt = self.cmd.text().strip()
        if not txt:
            return
        if self.send(txt + "\n"):
            if not self.show_tx.isChecked():
                self.log("tx", txt, force=True)
            self.cmd.clear()
        else:
            self.log("sys", "No conectado.")

    def _manual_input(self) -> tuple[float, float, bool]:
        keys = self.dpad.pressed() | self.keyfilter.keys
        s = self.speed.value() / 100.0
        v = s * ((1 if "up" in keys else 0) - (1 if "down" in keys else 0))
        w = s * ((1 if "left" in keys else 0) - (1 if "right" in keys else 0))
        return v, w, bool(keys)

    def _drive_tick(self) -> None:
        now = time.perf_counter()
        if self.player is not None:
            v_in, w_in, touched = self._manual_input()
            if touched:
                self.stop_playback(user=True)
                self.log("sys", "Reproducción detenida: tomaste el control manual.")
                return
            res = self.player.at(now - self.play_t0)
            if res is None:
                self.stop_playback()
                self.log("sys", f"Rutina «{self.play_name}» terminada.")
                return
            i, v, w = res
            el = now - self.play_t0
            self.routines_tab.set_progress(el / self.player.total,
                                           f"PC: segmento {i + 1}/{len(self.player.segs)} · "
                                           f"{fmt_dur(el)} / {fmt_dur(self.player.total)}", i)
            self.play_pill.setText(f"▶  {self.play_name}  {el:.1f}/{self.player.total:.1f} s")
            self._send_drive(v, w, now)
            return
        if self.mode != P.MODE_MANUAL:
            return
        v, w, _ = self._manual_input()
        if self.recorder.active:
            self.recorder.add(now, v, w)
            self.rec_pill.setText(f"●  REC  {self.recorder.elapsed(now):.1f} s")
        if self.is_connected():
            self._send_drive(v, w, now)

    def _send_drive(self, v: float, w: float, now: float) -> None:
        changed = self.last_drive != (v, w)
        keepalive = (v or w) and now - self.last_drive_tx > 0.2  # watchdog de la STM32
        if (changed or keepalive) and self.is_connected():
            self.link.send(P.cmd_drive(v, w))
            self.last_drive = (v, w)
            self.last_drive_tx = now

    # ================================================================ grabación
    def toggle_record(self) -> None:
        if self.recorder.active or self.countdown_left > 0:
            self._stop_record()
            return
        if self.player is not None:
            self.stop_playback()
        if self.mode != P.MODE_MANUAL:
            self.set_mode(P.MODE_MANUAL)
        if not self.is_connected():
            self.log("sys", "Grabando sin conexión: se guarda lo que manejes aunque el robot no se mueva.")
        self.rec_btn.setChecked(True)
        self.routines_tab.set_recording(True)
        self.rec_pill.setVisible(True)
        if self.params_tab.countdown.isChecked():
            self.countdown_left = 3
            self.rec_pill.setText("●  Grabando en 3…")
            self.countdown_timer.start()
        else:
            self._begin_record()

    def _countdown_tick(self) -> None:
        self.countdown_left -= 1
        if self.countdown_left > 0:
            self.rec_pill.setText(f"●  Grabando en {self.countdown_left}…")
        else:
            self.countdown_timer.stop()
            self._begin_record()

    def _begin_record(self) -> None:
        self.recorder.start(time.perf_counter())
        self.rec_pill.setText("●  REC  0.0 s")
        self.log("sys", "Grabando rutina… maneja en modo manual y vuelve a pulsar REC para terminar.")

    def _stop_record(self) -> None:
        self.countdown_timer.stop()
        was_counting = self.countdown_left > 0
        self.countdown_left = 0
        self.rec_btn.setChecked(False)
        self.routines_tab.set_recording(False)
        self.rec_pill.setVisible(False)
        if was_counting or not self.recorder.active:
            self.recorder.active = False
            return
        now = time.perf_counter()
        segs = self.recorder.stop(now, trim_idle=self.params_tab.trim.isChecked())
        self.send(P.cmd_drive(0, 0))
        if not segs:
            QMessageBox.information(self, "Grabación", "No se grabó movimiento.")
            return
        default = time.strftime("Rutina %d-%m %H.%M")
        name, ok = QInputDialog.getText(self, "Guardar rutina",
                                        f"{len(segs)} segmentos · {fmt_dur(sum(s.dt for s in segs))}\n\nNombre:",
                                        text=default)
        if not ok:
            if QMessageBox.question(self, "Grabación", "¿Descartar la grabación?") == QMessageBox.Yes:
                return
            name = default
        r = R.Routine(name=name.strip() or default, segments=segs, speed_pct=self.speed.value(),
                      path=[list(p) for p in self.recorder.path], encoders=[list(e) for e in self.recorder.encoders])
        self.routines_tab.add_recorded(r)
        self.tabs.setCurrentWidget(self.routines_tab)
        self.log("sys", f"Rutina guardada: {r.file}")

    # ================================================================ reproducción
    def start_playback(self, segs: list[R.Segment], name: str) -> None:
        if not self.is_connected():
            QMessageBox.information(self, "Reproducir", "Conéctate primero (o usa el modo Demo).")
            return
        if self.recorder.active:
            self._stop_record()
        if self.mode != P.MODE_MANUAL:
            self.set_mode(P.MODE_MANUAL)
        self.player = R.Player(segs)
        self.play_t0 = time.perf_counter()
        self.play_name = name
        self.play_pill.setVisible(True)
        self.last_drive = None
        self.log("sys", f"Reproduciendo «{name}» desde la PC ({fmt_dur(self.player.total)}).")

    def stop_playback(self, user: bool = False) -> None:
        if self.player is None:
            if user and self.onboard_running:
                self.send(P.cmd_routine_abort())
            return
        self.player = None
        self.play_pill.setVisible(False)
        self.send(P.cmd_drive(0, 0))
        self.last_drive = (0.0, 0.0)
        self.routines_tab.set_progress(0, "Detenida." if user else "Terminada.")

    def upload_routine(self, segs: list[R.Segment], name: str) -> bool:
        if not self.is_connected():
            QMessageBox.information(self, "Subir rutina", "Conéctate primero.")
            return False
        lines = [P.cmd_routine_clear()] + [P.cmd_routine_add(s.v, s.w, s.dt * 1000) for s in segs]
        self.send_paced(lines)
        self.onboard_n = len(segs)
        secs = len(lines) * 0.035
        self.log("sys", f"Subiendo «{name}» a la STM32: {len(segs)} segmentos (~{secs:.1f} s).")
        self.routines_tab.set_progress(0, f"Subiendo {len(segs)} segmentos…")
        return True

    def run_onboard(self, loops: int, n: int) -> None:
        if self.mode != P.MODE_MANUAL:
            self.paced.appendleft(P.cmd_mode(P.MODE_MANUAL))
            self.mode = P.MODE_MANUAL
            for i, b in enumerate(self.mode_btns):
                b.setChecked(i == self.mode)
            for i, p in enumerate(self.mode_pages):
                p.setVisible(i == self.mode)
        self.send_paced([P.cmd_routine_run(loops)])
        self.onboard_n = n
        self.onboard_running = True

    def _on_event(self, ev: tuple) -> None:
        if ev[0] == "qstep" and self.onboard_n:
            i = ev[1] % self.onboard_n
            self.routines_tab.set_progress((i + 1) / self.onboard_n,
                                           f"STM32: segmento {i + 1}/{self.onboard_n}", i)
            self.play_pill.setVisible(True)
            self.play_pill.setText(f"▶  STM32  {i + 1}/{self.onboard_n}")
        elif ev[0] == "qend":
            self.onboard_running = False
            self.play_pill.setVisible(False)
            self.routines_tab.set_progress(1, "La STM32 terminó la rutina.")
        elif ev[0] == "info":
            self._hint(f"Firmware: {ev[1]}")

    # ================================================================ datos
    def clear_data(self) -> None:
        self.buf.clear()
        self.t_origin = None
        self.mcu_t_offset = 0.0
        self.mcu_t_last = None
        for c in (self.c_r, self.c_y, self.c_u, self.c_e):
            c.setData([], [])
        for s in (self.m_os, self.m_tr, self.m_ts, self.m_ess):
            s.set(None)

    def _drain_once(self) -> int:
        if not self.link:
            return 0
        samples, logs = self.link.drain()
        tel, events = self.link.drain_extra()
        for k, t in logs:
            self.log(k, t)
        now = time.perf_counter()
        for pc_t, te in tel:
            self.robot_tab.on_telemetry(pc_t, te)
            x, y, th = self.robot_tab.pose()
            if self.recorder.active:
                self.recorder.add_pose(now, x, y, th, te.enc_l, te.enc_r)
            if self.logger.active:
                self.logger.telemetry(pc_t - (self.t_origin or pc_t) if te.t is None else te.t, te, (x, y, th))
            if self.show_tel.isChecked():
                self.log("rx", f"TEL enc={te.enc_l:.0f},{te.enc_r:.0f} yaw={te.yaw_deg:.1f} d="
                         + ",".join(f"{d:.0f}" for d in te.dist))
        for ev in events:
            self._on_event(ev)
        if not samples:
            return 0
        use_pc = self.tmode_cb.currentData() == "pc"
        n = len(samples)
        tt, rr, yy, uu = np.empty(n), np.empty(n), np.empty(n), np.empty(n)
        for i, (pc_t, s) in enumerate(samples):
            if s.t is not None and not use_pc:
                if self.mcu_t_last is not None and s.t + self.mcu_t_offset < self.mcu_t_last - 0.5:
                    self.mcu_t_offset = self.mcu_t_last - s.t  # el MCU se reinició
                t = s.t + self.mcu_t_offset
                self.mcu_t_last = t
                if self.t_origin is None:
                    self.t_origin = t
                tt[i] = t - self.t_origin
            else:
                if self.t_origin is None:
                    self.t_origin = pc_t
                tt[i] = pc_t - self.t_origin
            rr[i], yy[i], uu[i] = s.r, s.y, s.u
        self.buf.extend(tt, rr, yy, uu)
        if self.logger.active:
            self.logger.control(tt, rr, yy, uu)
        self.last = (rr[-1], yy[-1], uu[-1])
        self.rate_hist.append((time.perf_counter(), n))
        return n

    def _on_tick(self) -> None:
        now = time.perf_counter()
        self.robot_tab.refresh(now)
        link = self.link
        if link is None:
            return
        self._drain_once()
        if not link.alive:
            err = link.error or "conexión cerrada"
            port_was_serial = isinstance(link, SerialLink)
            was = self.was_connected
            self.disconnect_link()
            self.log("err", err)
            if port_was_serial and was and self.params_tab.autorec.isChecked():
                self.reconnect_left = 5
                self._set_status("busy", "Reconectando…")
                self.conn_btn.setText("Cancelar")
                self.reconnect_timer.start()
            else:
                self._set_status("err", "Error")
                self._hint("Revisa que el módulo esté emparejado y encendido, que no haya otro programa "
                           "usando el puerto y prueba el otro COM del módulo.")
            return
        if link.connected and not self._synced:
            self._synced = True
            self.was_connected = True
            self.reconnect_left = 0
            self.reconnect_timer.stop()
            link.send(P.cmd_mode(self.mode))
            link.send(P.cmd_info())
            if self.params_tab.auto_send.isChecked():
                self.send_paced([f"K,{n},{v:g}\n" for n, v, _ in self.params_tab.params()])
            if self.params_tab.log_chk.isChecked():
                base = self.logger.start()
                self.log("sys", f"Guardando sesión en {base}_*.csv")
        while self.rate_hist and now - self.rate_hist[0][0] > 1.0:
            self.rate_hist.popleft()
        rate = sum(n for _, n in self.rate_hist)
        if link.connected:
            self.conn_btn.setText("Desconectar")
            if link.stats.rx_lines == 0 or now - link.stats.last_rx > 2.0:
                self._set_status("warn", "Conectado · sin datos")
            else:
                self._set_status("ok")
            self.rate_lbl.setText(f"{rate} muestras/s" if rate else "")

        r, y, u = self.last
        self.s_r.set(r)
        self.s_y.set(y)
        self.s_u.set(u)
        self.s_e.set(r - y if math.isfinite(r) and math.isfinite(y) else None)

        if self.paused or self.tabs.currentIndex() != 0:
            return
        t, rr, yy, uu = self.buf.view(self.win_spin.value() * 1.05)
        if len(t) == 0:
            return
        self.c_r.setData(t, rr, connect="finite")
        self.c_y.setData(t, yy, connect="finite")
        self.c_u.setData(t, uu, connect="finite")
        if self.err_chk.isChecked():
            self.c_e.setData(t, rr - yy, connect="finite")
        t1 = t[-1]
        self.p1.setXRange(max(0.0, t1 - self.win_spin.value()), max(t1, self.win_spin.value() * 0.02),
                          padding=0)
        if self.auto_chk.isChecked():
            self._fit_y(self.p1, [rr, yy] + ([rr - yy] if self.err_chk.isChecked() else []))
            self._fit_y(self.p2, [uu])

    @staticmethod
    def _fit_y(plot: pg.PlotItem, arrays) -> None:
        vals = [a[np.isfinite(a)] for a in arrays]
        vals = [v for v in vals if len(v)]
        if not vals:
            return
        lo = min(float(v.min()) for v in vals)
        hi = max(float(v.max()) for v in vals)
        span = hi - lo
        pad = span * 0.08 if span > 1e-9 else max(abs(hi) * 0.1, 0.1)
        plot.setYRange(lo - pad, hi + pad, padding=0)

    def _toggle_error(self, on: bool) -> None:
        if on:
            self.p1.addItem(self.c_e)
            self.leg1.addItem(self.c_e, "Error e")
        else:
            self.leg1.removeItem(self.c_e)
            self.p1.removeItem(self.c_e)

    def _autoscale_changed(self, on: bool) -> None:
        for p in (self.p1, self.p2):
            p.setMouseEnabled(x=False, y=not on)

    def _pause(self, on: bool) -> None:
        self.paused = on
        self.pause_btn.setText("Reanudar" if on else "Pausar")
        for p in (self.p1, self.p2):
            p.setMouseEnabled(x=on, y=on or not self.auto_chk.isChecked())

    def _update_metrics(self) -> None:
        if self.buf.n < 20:
            return
        t, r, y, _ = self.buf.view(None)
        if t[-1] - t[0] > 120:
            i0 = int(np.searchsorted(t, t[-1] - 120))
            t, r, y = t[i0:], r[i0:], y[i0:]
        m = last_step_metrics(t, r, y)
        if m is None:
            return
        self.m_os.set(m.overshoot_pct, "{:.1f} %")
        self.m_tr.set(m.rise_time, "{:.3f} s")
        self.m_ts.set(m.settling_time, "{:.3f} s")
        self.m_ess.set(m.ess, "{:+.4f}")
        self.m_hint.setText(f"Escalón {m.r0:g} → {m.r1:g} en t = {m.t_step:.2f} s"
                            + ("" if m.settling_time is not None else " · aún no se asienta"))

    def export_csv(self) -> None:
        if self.buf.n == 0:
            QMessageBox.information(self, "Exportar", "Todavía no hay datos.")
            return
        default = os.path.join(storage.data_dir(), time.strftime("control_%Y%m%d_%H%M%S.csv"))
        path, _ = QFileDialog.getSaveFileName(self, "Exportar CSV", default, "CSV (*.csv)")
        if not path:
            return
        t, r, y, u = self.buf.view(None)
        with open(path, "w", newline="") as fh:
            wr = csv.writer(fh)
            wr.writerow(["t_s", "r", "y", "u"])
            for row in zip(t, r, y, u):
                wr.writerow([f"{v:.6g}" for v in row])
        self.log("sys", f"Exportadas {len(t)} muestras a {path}")

    def export_png(self) -> None:
        default = os.path.join(storage.data_dir(), time.strftime("respuesta_%Y%m%d_%H%M%S.png"))
        path, _ = QFileDialog.getSaveFileName(self, "Guardar imagen", default, "PNG (*.png)")
        if path:
            self.glw.grab().save(path)
            self.log("sys", f"Imagen guardada: {path}")

    # ================================================================ settings
    def _restore(self) -> None:
        s = self.settings
        i = self.port_cb.findData(s.value("port", ""))
        if i >= 0:
            self.port_cb.setCurrentIndex(i)
        self.baud_cb.setCurrentText(str(s.value("baud", "9600")))
        i = self.tmode_cb.findData(s.value("tmode", "auto"))
        self.tmode_cb.setCurrentIndex(max(0, i))
        self.win_spin.setValue(int(s.value("window", 10)))
        self.speed.setValue(int(s.value("speed", 50)))
        self.ref_spin.setValue(float(s.value("ref", 1.0)))
        self.ev_stop.setValue(self.param("d_stop", 25))
        self.ev_slow.setValue(self.param("d_slow", 50))

    def _save(self) -> None:
        s = self.settings
        s.setValue("port", self.port_cb.currentData())
        s.setValue("baud", self.baud_cb.currentText())
        s.setValue("tmode", self.tmode_cb.currentData())
        s.setValue("window", self.win_spin.value())
        s.setValue("speed", self.speed.value())
        s.setValue("ref", self.ref_spin.value())

    def closeEvent(self, ev) -> None:  # noqa: N802
        if self.routines_tab.dirty and self.routines_tab.current is not None:
            if not self.routines_tab._confirm_discard():
                ev.ignore()
                return
        self._save()
        self.reconnect_timer.stop()
        if self.link:
            self.disconnect_link()
        super().closeEvent(ev)


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("Beatrix Control Link")
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    app.setStyleSheet(T.QSS)
    pal = app.palette()
    pal.setColor(QPalette.Link, QColor(T.C_Y))
    pal.setColor(QPalette.LinkVisited, QColor(T.C_E))
    app.setPalette(pal)
    app.setWindowIcon(QIcon(os.path.join(os.path.dirname(__file__), "icon.png")))
    w = MainWindow()
    w.show()
    if "--demo" in sys.argv:
        w.port_cb.setCurrentIndex(w.port_cb.findData(DEMO_PORT))
        w.connect_link()
    return app.exec()
