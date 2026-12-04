"""Ventana principal de GUI Beatrix — maquetada como una app del kit de ORION:
barra superior (título, dispositivo, estado, pestañas), escenario a la izquierda,
columna de detalle a la derecha con lecturas y el paro de emergencia fijo abajo."""
from __future__ import annotations

import csv
import math
import os
import sys
import re
import time
from collections import deque

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QEvent, QObject, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from . import __version__
from . import nav as N
from . import protocol as P
from . import routines as R
from . import storage
from . import theme as T
from .analysis import LOOP_VIEWS, DataBuffer, LoopBuffer, last_step_metrics, project_loop
from .icons import icon
from .link import DEMO_PORT, BaseLink, DemoLink, SerialLink, list_serial_ports
from .robot import RobotGeometry
from .sim import DEFAULT_SEED, START_POSE, make_track, make_walls
from .ui_common import (Kpi, key_label, Note, Segmented, b, button, card, field, icon_button, legend, muted,
                        restyle, row, style_plot)
from .ui_help import ManualDialog
from .ui_params import ParamsTab
from .ui_pins import PinsTab
from .ui_robot import RobotTab
from .ui_routines import RoutinesTab, fmt_dur
from .ui_ident import IdentTab

BAUDS = ["9600", "19200", "38400", "57600", "115200", "230400", "460800"]
TIME_MODES = [("Auto", "auto"), ("Reloj de la PC", "pc"), ("t del MCU en s", "s"),
              ("t del MCU en ms", "ms")]
TABS = [("Respuesta", "activity"), ("Robot", "map"), ("Rutinas", "route"), ("Planta", "crosshair"),
        ("Pines", "cpu"), ("Parámetros", "sliders")]


class DPad(QWidget):
    """Cruceta: ↑ ↓ avance/reversa, ← → giro, ■ paro. Se ilumina también con el teclado."""

    def __init__(self, on_stop) -> None:
        super().__init__()
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(6)
        self.btn: dict[str, QPushButton] = {}
        for name, ico, r, c in [("up", "up", 0, 1), ("left", "left", 1, 0), ("right", "right", 1, 2),
                                ("down", "down", 2, 1)]:
            bt = QPushButton(objectName="pad")
            bt.setFocusPolicy(Qt.NoFocus)
            bt.setIcon(icon(ico, T.TEXT, 18))
            bt.setIconSize(QSize(18, 18))
            g.addWidget(bt, r, c)
            self.btn[name] = bt
        stop = QPushButton(objectName="pad")
        stop.setFocusPolicy(Qt.NoFocus)
        stop.setIcon(icon("stop", T.ERR, 16))
        stop.setToolTip("Paro (Espacio)")
        stop.clicked.connect(on_stop)
        g.addWidget(stop, 1, 1)
        self._lit: set[str] = set()

    def pressed(self) -> set[str]:
        return {k for k, bt in self.btn.items() if bt.isDown()}

    def light(self, keys: set[str]) -> None:
        if keys == self._lit:
            return
        self._lit = set(keys)
        for k, bt in self.btn.items():
            on = k in keys
            bt.setProperty("active", "true" if on else "false")
            bt.setIcon(icon(k, T.BG_BASE if on else T.TEXT, 18))
            restyle(bt)


class KeyFilter(QObject):
    """WASD / flechas / espacio a nivel aplicación."""

    MAP = {Qt.Key_W: "up", Qt.Key_Up: "up", Qt.Key_S: "down", Qt.Key_Down: "down",
           Qt.Key_A: "left", Qt.Key_Left: "left", Qt.Key_D: "right", Qt.Key_Right: "right"}
    SPEED = {Qt.Key_Q: -5, Qt.Key_Minus: -5, Qt.Key_E: 5, Qt.Key_Plus: 5, Qt.Key_Equal: 5}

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
        if et == QEvent.KeyPress and key in self.SPEED and (
                self.win.mode == P.MODE_MANUAL or self.win.follower is not None or self.win.follow_onboard):
            self.win.nudge_speed(self.SPEED[key])     # se puede mantener presionada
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
        scr = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1480, int(scr.width() * 0.94)), min(900, int(scr.height() * 0.92)))
        self.settings = QSettings("Beatrix", "ControlLink")
        self.config = storage.load_config()
        self.geom = (RobotGeometry.from_dict(self.config["geometry"]) if "geometry" in self.config
                     else RobotGeometry())
        if (self.geom.v_max, self.geom.w_max) in ((0.5, 3.0), (0.75, 7.6)):  # defaults viejos (nominales)
            d = RobotGeometry()
            self.geom.v_max, self.geom.w_max = d.v_max, d.w_max
        if self.geom.w_max in (3.0, 7.6):   # nominal sin patinar: el fishhook midió 3.8 rad/s
            self.geom.w_max = RobotGeometry().w_max
        if (round(self.geom.wheel_diameter, 4), self.geom.ticks_per_rev) == (0.1041, 1000.0):
            d = RobotGeometry()                                # defaults previos al firmware real
            self.geom.wheel_diameter, self.geom.ticks_per_rev = d.wheel_diameter, d.ticks_per_rev

        self.link: BaseLink | None = None
        self.buf = DataBuffer()
        self.loop_buf = LoopBuffer()
        self.loop_view = 0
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
        self.play_hold = False
        self.play_name = ""
        self.onboard_n = 0
        self.onboard_running = False
        self.follower: N.PathFollower | None = None
        self.follow_origin = (0.0, 0.0, 0.0)
        self.follow_name = ""
        self.follow_onboard = False
        self.follow_n = 0
        self.paced: deque[str] = deque()
        self.logger = storage.SessionLogger()
        self.reconnect_left = 0
        self.last_port: tuple[str, int] | None = None
        self.was_connected = False
        self.track_seed = int(self.settings.value("track_seed", DEFAULT_SEED))
        self._status_kind = "idle"
        self._pulse = False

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
        for i in range(len(TABS)):
            QShortcut(QKeySequence(f"Alt+{i + 1}"), self, activated=lambda k=i: self.show_tab(k))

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
        self.pulse_timer = QTimer(self, interval=900, timeout=self._pulse_tick)
        self.pulse_timer.start()
        self.countdown_timer = QTimer(self, interval=1000, timeout=self._countdown_tick)
        self.reconnect_timer = QTimer(self, interval=3000, timeout=self._try_reconnect)

    # ================================================================ layout
    def _build(self) -> None:
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self._build_topbar())

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        v.addLayout(body, 1)

        # escenario
        stage = QWidget()
        sv = QVBoxLayout(stage)
        sv.setContentsMargins(16, 14, 16, 14)
        sv.setSpacing(12)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_response_tab())
        self.robot_tab = RobotTab(self)
        self.stack.addWidget(self.robot_tab)
        self.routines_tab = RoutinesTab(self)
        self.stack.addWidget(self.routines_tab)
        self.ident_tab = IdentTab(self)
        self.stack.addWidget(self.ident_tab)
        self.pins_tab = PinsTab(self)
        self.stack.addWidget(self.pins_tab)
        self.params_tab = ParamsTab(self)
        self.stack.addWidget(self.params_tab)
        sv.addWidget(self.stack, 1)
        sv.addWidget(self._build_console())
        body.addWidget(stage, 1)

        body.addWidget(self._build_detail())
        self.show_tab(0)
        self._set_status("idle")

    def _build_topbar(self) -> QWidget:
        top = QFrame(objectName="topbar")
        top.setFixedHeight(54)
        th = QHBoxLayout(top)
        th.setContentsMargins(20, 0, 14, 0)
        th.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(icon("bot", T.TEXT, 20).pixmap(20, 20))
        th.addWidget(logo)
        th.addWidget(QLabel("Beatrix", objectName="appTitle"))
        self.device_lbl = QLabel("Sin dispositivo", objectName="device")
        th.addWidget(self.device_lbl)
        self.status = QLabel(objectName="status")
        th.addWidget(self.status)
        th.addSpacing(8)
        self.tab_btns: list[QPushButton] = []
        for i, (name, ico) in enumerate(TABS):
            bt = QPushButton(" " + name, objectName="tab")
            bt.setCheckable(True)
            bt.setCursor(Qt.PointingHandCursor)
            bt.setIcon(icon(ico, T.MUTED, 15))
            bt.setIconSize(QSize(15, 15))
            bt.setToolTip(key_label(f"Alt+{i + 1}"))
            bt.clicked.connect(lambda _c=False, k=i: self.show_tab(k))
            th.addWidget(bt)
            self.tab_btns.append(bt)
        th.addStretch(1)
        self.rec_pill = QLabel(objectName="recPill")
        self.rec_pill.setVisible(False)
        th.addWidget(self.rec_pill)
        self.play_pill = QLabel(objectName="playPill")
        self.play_pill.setVisible(False)
        th.addWidget(self.play_pill)
        self.rate_lbl = QLabel("", objectName="meta")
        th.addWidget(self.rate_lbl)
        self.cons_btn = icon_button("terminal", "Consola", checkable=True)
        self.cons_btn.toggled.connect(lambda on: self.console_box.setVisible(on))
        th.addWidget(self.cons_btn)
        th.addWidget(icon_button("book", "Manual de usuario (F1)", self.show_manual))
        return top

    def show_tab(self, i: int) -> None:
        self.stack.setCurrentIndex(i)
        for k, bt in enumerate(self.tab_btns):
            bt.setChecked(k == i)
            bt.setIcon(icon(TABS[k][1], T.TEXT if k == i else T.MUTED, 15))

    def _build_detail(self) -> QWidget:
        det = QFrame(objectName="detail")
        det.setFixedWidth(320)
        dv = QVBoxLayout(det)
        dv.setContentsMargins(0, 0, 0, 0)
        dv.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(16, 16, 16, 12)
        iv.setSpacing(12)
        scroll.setWidget(inner)
        dv.addWidget(scroll, 1)

        self.note = Note("Sin conexión. Elige un puerto y conéctate.")
        iv.addWidget(self.note)
        iv.addWidget(self._build_connection())
        iv.addWidget(self._build_mode())
        iv.addLayout(self._build_kpis())
        iv.addWidget(self._build_metrics())
        iv.addStretch(1)

        bar = QFrame(objectName="estopBar")
        bl = QVBoxLayout(bar)
        bl.setContentsMargins(10, 8, 10, 10)
        es = QPushButton("  Paro de emergencia", objectName="estop")
        es.setIcon(icon("octagon", T.ERR, 17))
        es.setIconSize(QSize(17, 17))
        es.setCursor(Qt.PointingHandCursor)
        es.setToolTip("Espacio o Esc, en cualquier modo")
        es.clicked.connect(self.emergency_stop)
        h = QHBoxLayout()
        h.addWidget(es, 1)
        bl.addLayout(h)
        dv.addWidget(bar)
        return det

    def _build_connection(self) -> QWidget:
        f, lay = card("Conexión")
        r1 = QHBoxLayout()
        r1.setSpacing(6)
        self.port_cb = QComboBox()
        self.port_cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        r1.addWidget(self.port_cb, 1)
        r1.addWidget(icon_button("refresh", "Buscar puertos", self.refresh_ports))
        lay.addLayout(r1)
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
        self.conn_btn = button("Conectar", "primary", slot=self.toggle_connection, ico="plug")
        info = button("Info", "", "Pide a la STM32 su versión de firmware (?)",
                      slot=lambda: self.send_cmd(P.cmd_info()), ico="info")
        h = QHBoxLayout()
        h.setSpacing(6)
        h.addWidget(self.conn_btn, 1)
        h.addWidget(info)
        lay.addLayout(h)
        self.conn_hint = muted("")
        self.conn_hint.setVisible(False)
        lay.addWidget(self.conn_hint)
        return f

    def _build_mode(self) -> QWidget:
        f, lay = card("Modo")
        self.mode_seg = Segmented(["Automático", "Manual", "Evasión"], [key_label(f"Ctrl+{i}") for i in (1, 2, 3)])
        self.mode_seg.changed.connect(self.set_mode)
        lay.addWidget(self.mode_seg)
        self.mode_pages = []

        # Automático
        a = QWidget()
        al = QVBoxLayout(a)
        al.setContentsMargins(0, 2, 0, 0)
        al.setSpacing(8)
        self.ref_spin = QDoubleSpinBox()
        self.ref_spin.setRange(-1e6, 1e6)
        self.ref_spin.setDecimals(1)
        self.ref_spin.setValue(200.0)
        self.ref_spin.setSingleStep(50.0)
        self.ref_spin.setSuffix(" mm/s")
        self.ref_spin.lineEdit().returnPressed.connect(self.send_reference)
        rr = row(self.ref_spin, button("Enviar", "primary", slot=self.send_reference, ico="send"))
        rw = QWidget()
        rw.setLayout(rr)
        al.addWidget(field("Referencia r", rw))
        al.addLayout(row(button("r = 0", "", slot=lambda: self.send_reference(0.0)),
                         button("Invertir", "", slot=lambda: self.send_reference(-self.ref_spin.value())),
                         None))
        al.addWidget(muted("r = velocidad de las ruedas en mm/s (un PI por rueda en la STM32). y = velocidad "
                           "medida con los encoders, u = PWM en %. Se detiene sola tras auto_max_s segundos."))
        self.mode_pages.append(a)
        lay.addWidget(a)

        # Manual
        m = QWidget()
        ml = QVBoxLayout(m)
        ml.setContentsMargins(0, 2, 0, 0)
        ml.setSpacing(10)
        self.dpad = DPad(self.emergency_stop)
        ml.addLayout(row(None, self.dpad, None))
        self.speed = QSlider(Qt.Horizontal)
        self.speed.setRange(5, 100)
        self.speed.setValue(50)
        self.speed.setFocusPolicy(Qt.NoFocus)
        self.speed_lbl = QLabel("50 %", objectName="muted")
        self.speed_lbl.setFixedWidth(38)
        self.speed_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.speed.valueChanged.connect(self._speed_changed)
        self.speed.setToolTip("Velocidad al avanzar. Se puede cambiar en vivo, también mientras sigue una "
                              "ruta o «Avanzar X m»: Q / − más lento, E / + más rápido (5 % por toque).")
        self._speed_tx_pending = False
        ml.addLayout(row(QLabel("Velocidad", objectName="muted"), self.speed, self.speed_lbl, spacing=10))
        self.turn = QSlider(Qt.Horizontal)
        self.turn.setRange(10, 100)
        self.turn.setValue(int(QSettings("Beatrix", "ControlLink").value("turn_pct", 40)))
        self.turn.setFocusPolicy(Qt.NoFocus)
        self.turn.setToolTip("Qué tan fuerte gira con A/D. 100 % = la rueda interior se detiene (pivota y "
                             "patina); 30–50 % = curvas abiertas, mejor para grabar y en pasto. Si con poco "
                             "giro el carro no gira nada, sube w_dz en Parámetros (giro mínimo).")
        self.turn_lbl = QLabel(f"{self.turn.value()} %", objectName="muted")
        self.turn_lbl.setFixedWidth(38)
        self.turn_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.turn.valueChanged.connect(self._turn_changed)
        ml.addLayout(row(QLabel("Giro", objectName="muted"), self.turn, self.turn_lbl, spacing=10))
        self.rec_btn = button("Grabar", "rec", f"Graba una rutina con lo que manejes ({key_label('Ctrl+R')})",
                              slot=self.toggle_record, checkable=True, ico="rec")
        ml.addLayout(row(self.rec_btn,
                         button("Rutina", "play", "Reproduce la rutina seleccionada en la pestaña Rutinas (F5)",
                                slot=lambda: self.routines_tab.play(), ico="play")))
        self.hold_chk = QCheckBox("Ir recto con el giroscopio")
        self.hold_chk.setToolTip("Si solo avanzas (sin girar), la STM32 fija el rumbo y lo corrige con el "
                                 "yaw del IMU. También en Automático y en las rutinas. Parámetros hh_*.")
        self.hold_chk.setChecked(self.params_tab.value("hh_on", 1) > 0.5)
        self.hold_chk.toggled.connect(self._set_heading_hold)
        ml.addWidget(self.hold_chk)
        self.adv_dist = QDoubleSpinBox()
        self.adv_dist.setRange(0.10, 50.0)
        self.adv_dist.setDecimals(2)
        self.adv_dist.setSingleStep(0.10)
        self.adv_dist.setSuffix(" m")
        self.adv_dist.setValue(float(QSettings("Beatrix", "ControlLink").value("advance_m", 1.0)))
        self.adv_dist.setFocusPolicy(Qt.ClickFocus)  # que las flechas sigan manejando el carro
        self.adv_dist.setToolTip("Distancia a avanzar en línea recta desde donde está el carro")
        self.adv_dist.lineEdit().returnPressed.connect(self.advance_distance)
        self.adv_avoid = QCheckBox("Esquivar obstáculos al avanzar")
        self.adv_avoid.setToolTip("Si algo estorba, lo rodea y vuelve a la línea. Apagado: se detiene y "
                                  "espera mientras haya algo enfrente.")
        ml.addLayout(row(QLabel("Avanzar", objectName="muted"), self.adv_dist,
                         button("Ir", "primary", "Avanza esa distancia en línea recta, a la velocidad de "
                                "arriba, y se detiene (sigue una ruta recta con la odometría)",
                                slot=self.advance_distance, ico="target"), spacing=8))
        ml.addWidget(self.adv_avoid)
        ml.addWidget(muted(f"W A S D o flechas · Q / E = velocidad −/+ · Espacio = paro · "
                           f"{key_label('Ctrl+R')} = grabar"))
        self.mode_pages.append(m)
        lay.addWidget(m)

        # Evasión
        e = QWidget()
        el = QVBoxLayout(e)
        el.setContentsMargins(0, 2, 0, 0)
        el.setSpacing(8)
        self.ev_stop = QDoubleSpinBox()
        self.ev_stop.setRange(2, 400)
        self.ev_stop.setDecimals(0)
        self.ev_stop.setSuffix(" cm")
        self.ev_slow = QDoubleSpinBox()
        self.ev_slow.setRange(2, 400)
        self.ev_slow.setDecimals(0)
        self.ev_slow.setSuffix(" cm")
        g = QHBoxLayout()
        g.setSpacing(8)
        g.addWidget(field("Frenar a", self.ev_stop), 1)
        g.addWidget(field("Bajar velocidad a", self.ev_slow), 1)
        el.addLayout(g)
        self.ev_stop.editingFinished.connect(lambda: self._ev_param("d_stop", self.ev_stop.value()))
        self.ev_slow.editingFinished.connect(lambda: self._ev_param("d_slow", self.ev_slow.value()))
        el.addLayout(row(button("Iniciar", "play", "Manda M,2: la STM32 evade sola", slot=self.start_avoid,
                                ico="radar"),
                         button("Detener", "danger", slot=self.emergency_stop, ico="stop")))
        el.addWidget(button("Seguir rutina con evasión", "", "Sigue la ruta de la rutina seleccionada "
                            "(pestaña Rutinas) y rodea los obstáculos que encuentre", slot=self._follow_from_panel,
                            ico="route"))
        el.addWidget(muted("«Iniciar» explora libre esquivando. «Seguir rutina» recorre la ruta grabada y "
                           "rodea lo que estorbe: sirve para la pista con obstáculos aleatorios."))
        self.mode_pages.append(e)
        lay.addWidget(e)
        self._show_mode_page(0)
        return f

    def _follow_from_panel(self) -> None:
        self.routines_tab._how_changed(1)
        self.show_tab(1)
        self.routines_tab.play()

    def _show_mode_page(self, mode: int) -> None:
        self.mode_seg.set(mode)
        for i, p in enumerate(self.mode_pages):
            p.setVisible(i == mode)

    def _build_kpis(self) -> QGridLayout:
        g = QGridLayout()
        g.setSpacing(10)
        self.s_r = Kpi("Setpoint r", T.C_REF)
        self.s_y = Kpi("Salida y", T.C_Y)
        self.s_u = Kpi("Control u", T.C_U)
        self.s_e = Kpi("Error e", T.C_E)
        g.addWidget(self.s_r, 0, 0)
        g.addWidget(self.s_y, 0, 1)
        g.addWidget(self.s_u, 1, 0)
        g.addWidget(self.s_e, 1, 1)
        return g

    def _build_metrics(self) -> QWidget:
        f, lay = card("Último escalón")
        self.metrics_card = f
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(8)
        self.m_os = self._mini("Sobreimpulso")
        self.m_tr = self._mini("Subida 10–90 %")
        self.m_ts = self._mini("Asentamiento 2 %")
        self.m_ess = self._mini("Error estac.")
        for i, w in enumerate([self.m_os, self.m_tr, self.m_ts, self.m_ess]):
            g.addWidget(w, i // 2, i % 2)
        lay.addLayout(g)
        self.m_hint = muted("Cambia la referencia para medir.")
        lay.addWidget(self.m_hint)
        return f

    @staticmethod
    def _mini(label: str) -> Kpi:
        k = Kpi(label)
        k.setStyleSheet("QFrame#kpi { background: transparent; }")
        k.layout().setContentsMargins(0, 0, 0, 0)
        k.label.setStyleSheet("font-size: 12px;")
        k.value.setStyleSheet("font-size: 16px; font-weight: 500;")
        return k

    def _build_response_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        self.resp_note = Note("Esperando datos del lazo de control.")
        self.resp_note.setWordWrap(False)
        self.win_spin = QSpinBox()
        self.win_spin.setRange(1, 600)
        self.win_spin.setValue(10)
        self.win_spin.setSuffix(" s")
        self.win_spin.setFixedWidth(70)
        self.err_chk = QCheckBox("Error e")
        self.err_chk.setToolTip("Gráfica de e = r − y: la entrada del controlador")
        self.err_chk.setChecked(True)
        self.err_chk.toggled.connect(self._toggle_error)
        self.view_seg = Segmented(LOOP_VIEWS, [
            "Promedio de las dos ruedas: r y y en mm/s (encoders), u = PWM promedio en %",
            "Rueda izquierda: su setpoint, su velocidad (encoder) y su PWM",
            "Rueda derecha: su setpoint, su velocidad (encoder) y su PWM",
            "Giro: r = giro pedido, y = giroscopio (o encoders si no hay IMU) en °/s, "
            "u = PWM diferencial (der − izq) / 2"])
        self.view_seg.changed.connect(self._set_loop_view)
        self.auto_chk = QCheckBox("Auto-escala")
        self.auto_chk.setChecked(True)
        self.auto_chk.toggled.connect(self._autoscale_changed)
        self.pause_btn = button("Pausar", "ghost", checkable=True, ico="pause")
        self.pause_btn.toggled.connect(self._pause)
        v.addLayout(row(self.resp_note, None, self.view_seg, 8, QLabel("Ventana", objectName="muted"),
                        self.win_spin, 8,
                        self.err_chk, self.auto_chk, 8, self.pause_btn,
                        button("Limpiar", "ghost", slot=self.clear_data, ico="eraser"),
                        button("CSV", "ghost", "Exportar datos a CSV", slot=self.export_csv, ico="download"),
                        button("PNG", "ghost", "Guardar las gráficas como imagen", slot=self.export_png,
                               ico="image")))

        pg.setConfigOptions(antialias=True, background=T.BG_SURFACE, foreground=(173, 173, 173))
        frame, fl = card()
        fl.setContentsMargins(8, 10, 12, 8)
        self.glw = pg.GraphicsLayoutWidget()
        self.glw.setBackground(T.BG_SURFACE)
        fl.addWidget(self.glw)
        self.p1 = self.glw.addPlot(row=0, col=0)
        style_plot(self.p1, "r, y [mm/s]")
        self.p1.setClipToView(True)
        self.p1.setDownsampling(auto=True, mode="peak")
        self.leg1 = legend(self.p1)
        self.leg1.setColumnCount(3)
        self.c_r = self.p1.plot(name="Setpoint r", pen=pg.mkPen(T.C_REF, width=1.5, style=Qt.DashLine))
        self.c_y = self.p1.plot(name="Salida y (encoders)", pen=pg.mkPen(T.C_Y, width=2.2))
        self.p_e = self.glw.addPlot(row=1, col=0)
        style_plot(self.p_e, "e [mm/s]")
        self.p_e.setClipToView(True)
        self.p_e.setDownsampling(auto=True, mode="peak")
        legend(self.p_e)
        self.c_e = self.p_e.plot(name="Error e = r − y  (entrada del controlador)", pen=pg.mkPen(T.C_E, width=1.6))
        self.p_e.addLine(y=0, pen=pg.mkPen((120, 120, 120, 120), width=1))
        self.p_e.setXLink(self.p1)
        self.p2 = self.glw.addPlot(row=2, col=0)
        style_plot(self.p2, "u [% PWM]", "tiempo [s]")
        self.p2.setClipToView(True)
        self.p2.setDownsampling(auto=True, mode="peak")
        legend(self.p2)
        self.c_u = self.p2.plot(name="Control u = PWM  (salida del controlador)", pen=pg.mkPen(T.C_U, width=2),
                                fillLevel=0, brush=pg.mkBrush(212, 160, 112, 26))
        self.p2.setXLink(self.p1)
        self.glw.ci.layout.setRowStretchFactor(0, 3)
        self.glw.ci.layout.setRowStretchFactor(1, 2)
        self.glw.ci.layout.setRowStretchFactor(2, 2)
        self.glw.ci.layout.setSpacing(10)
        v.addWidget(frame, 1)
        self.loop_hint = muted("")
        v.addWidget(self.loop_hint)
        self._loop_labels()
        return w

    # textos de la vista del lazo
    _VIEW_TXT = [
        ("r, y [mm/s]", "e [mm/s]", "u [% PWM]", "Salida y (encoders)",
         "Promedio de las dos ruedas. r = velocidad que persigue el PI (o la pedida, en lazo abierto), "
         "y = velocidad medida con los encoders, u = PWM aplicado."),
        ("r, y [mm/s]", "e [mm/s]", "u [% PWM]", "Salida y (encoder izq.)",
         "Rueda izquierda: su setpoint, su velocidad (encoder) y su PWM."),
        ("r, y [mm/s]", "e [mm/s]", "u [% PWM]", "Salida y (encoder der.)",
         "Rueda derecha: su setpoint, su velocidad (encoder) y su PWM."),
        ("r, y [°/s]", "e [°/s]", "u [% PWM dif.]", "Salida y (giroscopio)",
         "Giro: r = giro pedido (w × 3.8 rad/s), y = giroscopio (diferencia de encoders si no hay IMU), "
         "u = PWM diferencial (der − izq) / 2. + = izquierda."),
    ]

    def _loop_labels(self) -> None:
        ly, le, lu, yname, hint = self._VIEW_TXT[self.loop_view]
        self.p1.setLabel("left", ly, color=T.FAINT)
        self.p_e.setLabel("left", le, color=T.FAINT)
        self.p2.setLabel("left", lu, color=T.FAINT)
        try:
            self.leg1.getLabel(self.c_y).setText(yname)
        except Exception:  # noqa: BLE001 - versiones viejas de pyqtgraph
            pass
        self.loop_hint.setText(hint if self.loop_buf.n or self.buf.n == 0 else
                               "Firmware viejo: manda solo r, y, u promedio (actualiza la STM32 para ver "
                               "cada rueda y el giro).")

    def _set_loop_view(self, i: int) -> None:
        self.loop_view = i
        self.view_seg.set(i)
        self.settings.setValue("loop_view", i)
        if self.loop_buf.n:
            rows = self.loop_buf.view()
            r, y, u = project_loop(rows[:, 1:], i)
            self.buf.clear()
            self.buf.extend(rows[:, 0].copy(), r, y, u)
            self.last = (r[-1], y[-1], u[-1])
        self._loop_labels()
        for s_ in (self.m_os, self.m_tr, self.m_ts, self.m_ess):
            s_.set(None)
        self._update_metrics()

    def _build_console(self) -> QWidget:
        self.console_box = QWidget()
        lay = QVBoxLayout(self.console_box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.console = QPlainTextEdit(objectName="console")
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(3000)
        self.console.setFixedHeight(140)
        lay.addWidget(self.console)
        self.cmd = QLineEdit()
        self.cmd.setPlaceholderText("Comando para la STM32 (ej. R,2.5 · K,kp,1.5 · ?) y Enter")
        self.cmd.returnPressed.connect(self._send_raw)
        self.show_tx = QCheckBox("TX")
        self.show_tx.setToolTip("Mostrar lo que manda la GUI")
        self.show_tel = QCheckBox("TEL")
        self.show_tel.setToolTip("Mostrar las líneas de telemetría")
        lay.addLayout(row(self.cmd, self.show_tx, self.show_tel, spacing=10))
        self.console_box.setVisible(False)
        return self.console_box

    # ================================================================ estado / log
    def _set_status(self, kind: str, text: str = "") -> None:
        labels = {"idle": "Desconectado", "busy": "Conectando…", "ok": "En vivo",
                  "warn": "Sin datos recientes", "err": "Error"}
        colors = {"idle": T.MUTED, "busy": T.WARN, "ok": T.OK, "warn": T.WARN, "err": T.ERR}
        self._status_kind = kind
        self._status_text = text or labels[kind]
        self._status_color = colors[kind]
        self._render_status()

    def _render_status(self) -> None:
        dot = self._status_color
        if self._status_kind == "ok" and self._pulse:
            dot = "#2a5a3a"
        self.status.setText(f'<span style="color:{dot}">●</span>&nbsp;'
                            f'<span style="color:{self._status_color}">{self._status_text}</span>')

    def _pulse_tick(self) -> None:
        self._pulse = not self._pulse
        if self._status_kind == "ok":
            self._render_status()

    def log(self, kind: str, text: str, force: bool = False) -> None:
        if kind == "tx" and not force and not self.show_tx.isChecked():
            return
        col = {"rx": T.H_TEXT_2, "tx": T.C_Y, "sys": T.MUTED, "err": T.ERR}.get(kind, T.H_TEXT_2)
        prefix = {"rx": "←", "tx": "→", "sys": "·", "err": "!"}.get(kind, " ")
        ts = time.strftime("%H:%M:%S")
        safe = text.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br>&nbsp;&nbsp;")
        self.console.appendHtml(f'<span style="color:{T.FAINT}">{ts}</span> '
                                f'<span style="color:{col}">{prefix} {safe}</span>')
        if kind == "err" and not self.cons_btn.isChecked():
            self.cons_btn.setChecked(True)

    def _hint(self, text: str) -> None:
        self.conn_hint.setText(text)
        self.conn_hint.setVisible(bool(text))

    def show_manual(self) -> None:
        ManualDialog(self).exec()

    def _update_note(self) -> None:
        """La línea de estado de arriba de la columna (oa_note)."""
        if not self.link:
            if self.reconnect_timer.isActive():
                self.note.set(f"{b('Reconectando')} · se cayó el Bluetooth", "warn")
            else:
                self.note.set("Sin conexión. Elige un puerto y conéctate.", "idle")
            return
        if not self.link.connected:
            self.note.set(f"{b('Conectando')} · con Bluetooth tarda unos segundos", "warn")
            return
        mode = {0: "automático", 1: "manual", 2: "evasión"}[self.mode]
        if self.recorder.active:
            self.note.set(f"{b('Grabando rutina')} · {self.recorder.elapsed(time.perf_counter()):.1f} s", "err")
        elif self.follower is not None or self.follow_onboard:
            st = self._follow_state_text()
            self.note.set(f"{b('Siguiendo ruta')} · {st}", "warn" if "esquiv" in st else "ok")
        elif self.player is not None:
            what = "esperando: obstáculo enfrente" if self.play_hold else self.play_name
            self.note.set(f"{b('Reproduciendo')} · {what}", "warn" if self.play_hold else "ok")
        elif self.onboard_running:
            self.note.set(f"{b('Rutina en la STM32')} · modo {mode}", "ok")
        elif self._status_kind == "warn":
            self.note.set(f"{b('Conectado')} · la STM32 no manda datos", "warn")
        else:
            self.note.set(f"{b('En vivo')} · modo {mode}", "ok")

    # ================================================================ ctx para las pestañas
    def _turn_changed(self, x: int) -> None:
        self.turn_lbl.setText(f"{x} %")
        QSettings("Beatrix", "ControlLink").setValue("turn_pct", x)

    def _set_heading_hold(self, on: bool) -> None:
        self.params_tab.set_value("hh_on", 1 if on else 0)
        self.params_tab._save()
        self.send_cmd(f"K,hh_on,{1 if on else 0}\n")
        self.log("sys", "Ir recto con el giroscopio: " + ("activado" if on else "apagado"))

    def is_connected(self) -> bool:
        return bool(self.link and self.link.connected)

    def is_demo(self) -> bool:
        return isinstance(self.link, DemoLink)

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
        self._send_demo_uspos()

    def _send_demo_uspos(self) -> None:
        """Modo demo: que el robot simulado mande d1..d4 en el orden de la pestaña Pines."""
        if self.is_demo() and self.pins_tab:
            codes = [self.pins_tab.cfg.us_position.get(f"US{i}", "-") or "-" for i in range(1, 5)]
            self.send_cmd("SIM,USPOS," + ",".join(codes) + "\n")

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

    def new_track(self, seed: int | None = None) -> None:
        """Modo demo: genera otra pista con obstáculos aleatorios."""
        if not self.is_demo():
            return
        self.track_seed = seed if seed is not None else int(time.time() * 1000) % 100000
        self.settings.setValue("track_seed", self.track_seed)
        self.send_cmd(f"SIM,TRACK,{self.track_seed}\n")
        self._send_demo_uspos()
        boxes = make_track(self.track_seed)
        self.robot_tab.set_arena(make_walls(boxes), START_POSE, boxes, self.track_seed)
        self.robot_tab.odo.reset()
        self.robot_tab.clear_trail()
        self.robot_tab.hold()

    # ================================================================ puertos
    def refresh_ports(self) -> None:
        current = self.port_cb.currentData()
        ports = list_serial_ports()
        self.port_cb.blockSignals(True)
        self.port_cb.clear()
        for p in ports:
            self.port_cb.addItem(p.label, p.device)
        self.port_cb.addItem("Demo — STM32 y robot simulados", DEMO_PORT)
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
    def _conn_button(self, state: str) -> None:
        text, kind, ico = {"idle": ("Conectar", "primary", "plug"), "busy": ("Cancelar", "", "stop"),
                           "on": ("Desconectar", "", "unplug")}[state]
        self.conn_btn.setText(" " + text)
        self.conn_btn.setObjectName(kind)
        self.conn_btn.setIcon(icon(ico, T.BG_BASE if kind == "primary" else T.MUTED))
        restyle(self.conn_btn)

    def toggle_connection(self) -> None:
        if self.link and self.link.alive:
            self.reconnect_left = 0
            self.reconnect_timer.stop()
            self.disconnect_link()
        elif self.reconnect_timer.isActive():
            self.reconnect_timer.stop()
            self.reconnect_left = 0
            self._set_status("idle")
            self._conn_button("idle")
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
            self.device_lbl.setText("Demo · robot simulado")
        else:
            try:
                baud = baud or int(self.baud_cb.currentText())
            except ValueError:
                QMessageBox.warning(self, "Baudios", "Valor de baudios inválido.")
                return
            self.link = SerialLink(port, baud, unit)
            self.robot_tab.set_arena(None, None)
            self.last_port = (port, baud)
            self.device_lbl.setText(f"{port} · {baud} baud")
        if not keep_data:
            self.clear_data()
            self.robot_tab.odo.reset()
            self.robot_tab.clear_trail()
        self.link.start()
        self._synced = False
        self.was_connected = False
        self._conn_button("busy")
        self._set_status("busy")
        self.robot_tab.set_demo(port == DEMO_PORT)
        self._save()

    def disconnect_link(self) -> None:
        self.stop_playback()
        self.stop_follow()
        if self.recorder.active:
            self.toggle_record()
        if self.link:
            if self.link.connected and not (self.follow_onboard or self.onboard_running):
                self.link.send(P.cmd_stop())
                time.sleep(0.05)
            elif self.link.connected:
                # la STM32 corre la ruta sola: desconectar (o cerrar la GUI) no la detiene;
                # para eso está «Detener» / Paro de emergencia, o el botón azul B1 del carro
                self.log("sys", "Desconectado: la STM32 sigue con la ruta hasta terminar la vuelta.")
            self.link.stop()
        self._drain_once()
        self.link = None
        self.logger.stop()
        self.paced.clear()
        self._conn_button("idle")
        self._set_status("idle")
        self.rate_lbl.setText("")
        self.robot_tab.set_demo(False)

    def _try_reconnect(self) -> None:
        if self.link and self.link.alive:
            self.reconnect_timer.stop()
            return
        if self.reconnect_left <= 0 or not self.last_port:
            self.reconnect_timer.stop()
            self._set_status("err", "Sin conexión")
            self._conn_button("idle")
            return
        self.reconnect_left -= 1
        self._set_status("busy", f"Reconectando {5 - self.reconnect_left}/5")
        self.connect_link(*self.last_port, keep_data=True)

    # ================================================================ modos y comandos
    def set_mode(self, mode: int) -> None:
        if mode != P.MODE_MANUAL:
            self.stop_playback()
            self.stop_follow()
            if self.recorder.active:
                self.toggle_record()
        self.mode = mode
        self._show_mode_page(mode)
        self.keyfilter.keys.clear()
        self.send(P.cmd_stop())
        self.send(P.cmd_mode(mode))
        self.last_drive = None
        if mode == P.MODE_MANUAL and hasattr(self, "robot_tab"):
            self.robot_tab.set_view(1)          # en manual se maneja mejor con el radar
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
        self.show_tab(1)

    def _ev_param(self, name: str, val: float) -> None:
        self.params_tab.set_value(name, val)
        self.send(P.cmd_param(name, val))

    def emergency_stop(self) -> None:
        self.keyfilter.keys.clear()
        self.stop_playback()
        self.stop_follow(user=True)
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

    def _speed_changed(self, pct: int) -> None:
        """Slider de Velocidad: en manual se usa en cada ciclo; si va siguiendo una ruta, cambia
        la velocidad de crucero en vivo (en la PC o, en la STM32, con el parámetro nav_v)."""
        self.speed_lbl.setText(f"{pct} %")
        v = max(0.05, min(1.0, pct / 100.0))
        if self.follower is not None:
            self.follower.p.v_cruise = v
        if self.follow_onboard and not self._speed_tx_pending:
            # al arrastrar llegan muchos cambios: manda el último cada ~120 ms
            self._speed_tx_pending = True
            QTimer.singleShot(120, self._flush_speed)

    def _flush_speed(self) -> None:
        self._speed_tx_pending = False
        if self.follow_onboard:
            self.send(P.cmd_param("nav_v", max(0.05, min(1.0, self.speed.value() / 100.0))))

    def nudge_speed(self, step: int) -> None:
        self.speed.setValue(max(self.speed.minimum(), min(self.speed.maximum(), self.speed.value() + step)))
        self.play_pill.setToolTip(f"Velocidad {self.speed.value()} %")

    def _sync_speed_slider(self, v: float) -> None:
        """Al arrancar un seguimiento, el slider muestra la velocidad con la que arranca."""
        self.speed.blockSignals(True)
        self.speed.setValue(int(round(max(0.05, min(1.0, v)) * 100)))
        self.speed.blockSignals(False)
        self.speed_lbl.setText(f"{self.speed.value()} %")

    def _manual_input(self) -> tuple[float, float, set[str]]:
        keys = self.dpad.pressed() | self.keyfilter.keys
        s = self.speed.value() / 100.0
        v = s * ((1 if "up" in keys else 0) - (1 if "down" in keys else 0))
        # giro relativo a la velocidad: con 40 % la rueda interior va a ~43 % de la exterior
        # (curva abierta); sin avanzar, gira en su lugar con la misma fuerza
        w = s * self.turn.value() / 100.0 * ((1 if "left" in keys else 0) - (1 if "right" in keys else 0))
        return v, w, keys

    def front_distance(self) -> float:
        order = self.us_order()
        ds = [self.robot_tab.dist[i] for i in order[:2] if i is not None]
        ds = [d for d in ds if math.isfinite(d)]
        return min(ds) if ds else math.inf

    def _drive_tick(self) -> None:
        now = time.perf_counter()
        v_in, w_in, keys = self._manual_input()
        self.dpad.light(keys if self.mode == P.MODE_MANUAL else set())
        if self.follower is not None:
            if keys:
                self.stop_follow(user=True)
                self.log("sys", "Seguimiento detenido: tomaste el control manual.")
                return
            self._follow_tick(now)
            return
        if self.player is not None:
            if keys:
                self.stop_playback(user=True)
                self.log("sys", "Reproducción detenida: tomaste el control manual.")
                return
            hold = (self.routines_tab.safe.isChecked()
                    and self.front_distance() < self.param("d_stop", 25))
            if hold:  # obstáculo enfrente: la rutina espera (el tiempo no avanza)
                self.play_t0 += 0.05 if not self.play_hold else now - self._last_drive_tick
                self.play_hold = True
                self._send_drive(0.0, 0.0, now)
                self.play_pill.setObjectName("warnPill")
                restyle(self.play_pill)
                self.play_pill.setText("Obstáculo · esperando")
                self._last_drive_tick = now
                return
            if self.play_hold:
                self.play_hold = False
                self.play_pill.setObjectName("playPill")
                restyle(self.play_pill)
            self._last_drive_tick = now
            res = self.player.at(now - self.play_t0)
            if res is None:
                self.stop_playback()
                self.log("sys", f"Rutina «{self.play_name}» terminada.")
                return
            i, v, w = res
            el = now - self.play_t0
            self.routines_tab.set_progress(el / self.player.total,
                                           f"PC · segmento {i + 1}/{len(self.player.segs)} · "
                                           f"{fmt_dur(el)} / {fmt_dur(self.player.total)}", i)
            self.play_pill.setText(f"{self.play_name} · {el:.1f}/{self.player.total:.1f} s")
            self._send_drive(v, w, now)
            return
        if self.mode != P.MODE_MANUAL:
            return
        if self.recorder.active:
            self.recorder.add(now, v_in, w_in)
            self.rec_pill.setText(f"REC  {self.recorder.elapsed(now):.1f} s")
        if self.is_connected():
            self._send_drive(v_in, w_in, now)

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
        self.rec_btn.setText(" Detener")
        self.rec_btn.setIcon(icon("stop", T.BG_BASE))
        self.routines_tab.set_recording(True)
        self.rec_pill.setVisible(True)
        if self.params_tab.countdown.isChecked():
            self.countdown_left = 3
            self.rec_pill.setText("Grabando en 3…")
            self.countdown_timer.start()
        else:
            self._begin_record()

    def _countdown_tick(self) -> None:
        self.countdown_left -= 1
        if self.countdown_left > 0:
            self.rec_pill.setText(f"Grabando en {self.countdown_left}…")
        else:
            self.countdown_timer.stop()
            self._begin_record()

    def _begin_record(self) -> None:
        self.recorder.start(time.perf_counter())
        self.rec_pill.setText("REC  0.0 s")
        self.log("sys", "Grabando rutina… maneja en modo manual y vuelve a pulsar Grabar para terminar.")

    def _stop_record(self) -> None:
        self.countdown_timer.stop()
        was_counting = self.countdown_left > 0
        self.countdown_left = 0
        self.rec_btn.setChecked(False)
        self.rec_btn.setText(" Grabar")
        self.rec_btn.setIcon(icon("rec", T.ERR))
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
        self.show_tab(2)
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
        self._last_drive_tick = self.play_t0
        self.play_hold = False
        self.play_name = name
        self.play_pill.setObjectName("playPill")
        restyle(self.play_pill)
        self.play_pill.setVisible(True)
        self.last_drive = None
        self.log("sys", f"Reproduciendo «{name}» desde la PC ({fmt_dur(self.player.total)}).")

    def stop_playback(self, user: bool = False) -> None:
        if self.player is None:
            if user and self.onboard_running:
                self.send(P.cmd_routine_abort())
            return
        self.player = None
        self.play_hold = False
        self.play_pill.setVisible(False)
        self.send(P.cmd_drive(0, 0))
        self.last_drive = (0.0, 0.0)
        self.routines_tab.set_progress(0, "Detenida." if user else "Terminada.")

    # ================================================================ seguir ruta + evasión
    def _nav_params(self, v: float) -> N.NavParams:
        return N.NavParams(v_cruise=v, d_stop=self.param("d_stop", 25), d_slow=self.param("d_slow", 50),
                           side_min=self.param("us_side_min", 15), lookahead=self.param("nav_ld", 0.7))

    def advance_distance(self) -> None:
        """Avanza en línea recta `adv_dist` metros: una ruta de dos puntos, seguida por la STM32
        (o por la PC en el modo demo)."""
        d = self.adv_dist.value()
        QSettings("Beatrix", "ControlLink").setValue("advance_m", d)
        self.adv_dist.clearFocus()
        v = max(0.15, min(1.0, self.speed.value() / 100.0))
        # el seguidor da por llegado a goal_tol (8 cm) de la meta: se alarga la línea eso para que
        # el carro pare en d y no 8 cm antes
        pts = [(0.0, 0.0), (d + N.NavParams().goal_tol, 0.0)]
        name = f"Avanzar {d:.2f} m"
        if self.is_demo():
            self.start_follow(pts, v, name, avoid=self.adv_avoid.isChecked())
        else:
            self.run_follow_onboard(pts, v, name, avoid=self.adv_avoid.isChecked())

    def _overlay_route(self, wp) -> None:
        """Dibuja la ruta (en el marco del carro al arrancar) sobre el mapa, donde está el carro ahora."""
        ox, oy, oth = self.robot_tab.pose()
        c, s = math.cos(oth), math.sin(oth)
        self.robot_tab.set_overlay([ox + c * x - s * y for x, y in wp], [oy + s * x + c * y for x, y in wp])

    def _follow_state_text(self) -> str:
        if self.follower is not None:
            f = self.follower
            return f"{N.STATE_NAME[N.STATE_CODE[f.state]]} · {f.progress * 100:.0f} %"
        return getattr(self, "_onboard_follow_text", "en la STM32")

    def start_follow(self, pts, v: float, name: str, avoid: bool | None = None) -> None:
        if not self.is_connected():
            QMessageBox.information(self, "Seguir ruta", "Conéctate primero (o usa el modo Demo).")
            return
        if self.robot_tab.odo._l is None:
            QMessageBox.information(self, "Seguir ruta",
                                    "Para seguir la ruta hace falta la odometría: la STM32 tiene que mandar "
                                    "telemetría (TEL) con los encoders.")
            return
        self.stop_playback()
        if self.recorder.active:
            self._stop_record()
        if self.mode != P.MODE_MANUAL:
            self.set_mode(P.MODE_MANUAL)
        wp = N.resample(pts, 0.05)
        self._us_hist = []
        self.follower = N.PathFollower(wp, self.geom.v_max, self.geom.w_max, self._nav_params(v))
        self.follow_avoid = self.routines_tab.avoid.isChecked() if avoid is None else avoid
        self._sync_speed_slider(v)
        self.follow_origin = self.robot_tab.pose()
        self.follow_name = name
        self.play_pill.setObjectName("playPill")
        restyle(self.play_pill)
        self.play_pill.setVisible(True)
        self.last_drive = None
        self._overlay_route(wp)
        avoid = self.follow_avoid
        self.log("sys", f"Siguiendo la ruta de «{name}» {'con' if avoid else 'sin'} evasión ({len(wp)} puntos, "
                        f"v = {v:.2f}, mirando {self.param('nav_ld', 0.7):.2f} m adelante).")
        self._follow_log_open(name)

    def _follow_tick(self, now: float) -> None:
        f = self.follower
        tt = self.robot_tab._tel_times
        if not self.is_demo() and (not tt or now - tt[-1] > 0.6):
            # sin telemetría la pose se congela: el follower creería seguir en el mismo punto y
            # mandaría «derecho» para siempre
            self.log("err", "Seguir ruta detenido: dejó de llegar telemetría (TEL) y no se sabe dónde está el carro.")
            self.stop_follow()
            return
        ox, oy, oth = self.follow_origin
        x, y, th = self.robot_tab.pose()
        c, s = math.cos(-oth), math.sin(-oth)
        rx, ry = c * (x - ox) - s * (y - oy), s * (x - ox) + c * (y - oy)
        d = self._filtered_dists()
        rt = self.routines_tab
        if not getattr(self, "follow_avoid", rt.avoid.isChecked()):
            # sin evasión: solo la línea; si «Esperar si hay obstáculo», se detiene mientras algo
            # siga enfrente (mediana de las últimas lecturas, no una lectura suelta)
            blocked = rt.safe.isChecked() and min(d[0], d[1]) < self.param("d_stop", 25)
            d = [400.0] * 4
            if blocked:
                self.play_pill.setText("Esperando: algo enfrente")
                self._send_drive(0.0, 0.0, now)
                return
        v, w = f.step(rx, ry, th - oth, d, 0.05)
        self._follow_log_row(now, rx, ry, th - oth, f, v, w)
        self.routines_tab.set_progress(f.progress, f"PC · {N.STATE_NAME[N.STATE_CODE[f.state]]} · "
                                                   f"{f.progress * 100:.0f} % · {f.avoids} esquives")
        evading = f.state in (N.TURN, N.PASS)
        self.play_pill.setObjectName("warnPill" if evading else "playPill")
        restyle(self.play_pill)
        self.play_pill.setText(("Esquivando · " if evading else "Ruta · ") + f"{f.progress * 100:.0f} %")
        if f.state in (N.DONE, N.BLOCKED):
            msg = "llegó al final" if f.state == N.DONE else "se bloqueó (no encontró paso)"
            self.log("sys" if f.state == N.DONE else "err", f"Ruta «{self.follow_name}»: {msg}.")
            self.stop_follow()
            return
        self._send_drive(v, w, now)

    def _follow_log_open(self, name: str) -> None:
        """Cada «Seguir ruta» queda en Documentos/Beatrix/logs/seguir_*.csv para revisar qué vio
        y qué mandó (pose en el marco de la ruta, objetivo, comandos y ultrasónicos)."""
        self._follow_log_close()
        try:
            safe = re.sub(r"[^\w-]+", "_", name)[:40]
            path = os.path.join(storage.logs_dir(), f"seguir_{time.strftime('%Y%m%d_%H%M%S')}_{safe}.csv")
            self._flog_f = open(path, "w", newline="", encoding="utf-8")
            self._flog = csv.writer(self._flog_f)
            self._flog.writerow(["t_s", "x_m", "y_m", "th_deg", "idx", "state", "tx_m", "ty_m",
                                 "v_cmd", "w_cmd", "d_fl", "d_fr", "d_l", "d_r", "yaw_imu"])
            self._flog_t0 = time.perf_counter()
            self.log("sys", f"Registro del seguimiento: {path}")
        except OSError as e:
            self._flog = None
            self.log("err", f"No se pudo crear el registro del seguimiento: {e}")

    def _follow_log_row(self, now, x, y, th, f, v, w) -> None:
        if getattr(self, "_flog", None) is None:
            return
        tel = getattr(self.robot_tab, "_last_tel", None)
        yaw = tel.yaw_deg if tel is not None else float("nan")
        dr = [self.robot_tab.dist[i] if i is not None else float("nan") for i in self.us_order()]
        self._flog.writerow([f"{now - self._flog_t0:.3f}", f"{x:.3f}", f"{y:.3f}", f"{math.degrees(th):.1f}",
                             f.idx, f.state, f"{f.target[0]:.3f}", f"{f.target[1]:.3f}", f"{v:.3f}",
                             f"{w:.3f}", *(f"{q:.0f}" if q is not None and math.isfinite(q) else "" for q in dr),
                             f"{yaw:.1f}"])

    def _follow_log_close(self) -> None:
        if getattr(self, "_flog", None) is not None:
            try:
                self._flog_f.close()
            except OSError:
                pass
        self._flog = None

    def _filtered_dists(self) -> list[float]:
        """FL, FR, L, R en cm con mediana de las últimas 5 lecturas: un eco falso suelto (o un
        sensor que parpadea) ya no dispara un rodeo. Sin eco / basura (≤ 2 cm) cuenta como libre."""
        raw = []
        for i in self.us_order():
            x = self.robot_tab.dist[i] if i is not None else float("nan")
            raw.append(x if (x is not None and math.isfinite(x) and x > 2.0) else 400.0)
        hist = getattr(self, "_us_hist", None)
        if hist is None or len(hist) and len(hist[-1]) != len(raw):
            hist = self._us_hist = []
        hist.append(raw)
        del hist[:-5]
        return [sorted(col)[len(col) // 2] for col in zip(*hist)]

    def stop_follow(self, user: bool = False) -> None:
        if self.follow_onboard:
            if user:
                self.send(P.cmd_path_abort())
            self.follow_onboard = False if user else self.follow_onboard
        self._follow_log_close()
        if self.follower is None:
            return
        self.follower = None
        self.play_pill.setVisible(False)
        self.send(P.cmd_drive(0, 0))
        self.last_drive = (0.0, 0.0)
        self.routines_tab.set_progress(0, "Detenido." if user else "Terminado.")

    def run_follow_onboard(self, pts, v: float, name: str, avoid: bool | None = None) -> None:
        if not self.is_connected():
            QMessageBox.information(self, "Seguir ruta", "Conéctate primero.")
            return
        self.stop_playback()
        self.stop_follow()
        # esquinas exactas y puntos cada 5–25 cm: una vuelta completa cabe en la STM32
        wp, step = N.onboard_points(pts)
        g = self.geom
        if avoid is None:
            avoid = self.routines_tab.avoid.isChecked()
        lines = [P.cmd_mode(P.MODE_MANUAL), P.cmd_path_clear()]
        lines += [P.cmd_path_add(x, y) for x, y in wp]
        for name_, val in (("d_stop", self.param("d_stop", 25)), ("d_slow", self.param("d_slow", 50)),
                           ("mm_tick", g.meters_per_tick * 1000), ("track_mm", g.track * 1000),
                           ("v_max", g.v_max), ("w_max", g.w_max),
                           ("nav_ld", self.param("nav_ld", 0.7)), ("odo_track", g.track_odo * 1000),
                           ("nav_avoid", 1 if avoid else 0),
                           ("r_safe", 1 if self.routines_tab.safe.isChecked() else 0)):
            lines.append(P.cmd_param(name_, val))
        lines.append(P.cmd_param("nav_v", v))   # la velocidad en vivo arranca en la de la ruta
        # con cuántos puntos y su suma: si se perdió una línea por Bluetooth, la STM32 no arranca
        # (contesta «ERR ruta incompleta») y la GUI la vuelve a subir
        lines.append(P.cmd_path_run(v, len(wp), P.path_checksum(wp)))
        self._sync_speed_slider(v)
        self._onboard_upload = (lines, 0, name)
        self.mode = P.MODE_MANUAL
        self._show_mode_page(self.mode)
        self.send_paced(lines)
        self.follow_onboard = True
        self.follow_n = len(wp)
        self.follow_name = name
        self._onboard_follow_text = "subiendo la ruta…"
        self._overlay_route(wp)
        self.log("sys", f"Subiendo la ruta de «{name}» a la STM32: {len(wp)} puntos (esquinas exactas, "
                        f"cada ≤{step * 100:.0f} cm, ~{len(lines) * 0.035:.0f} s) y ejecutando "
                        f"{'con' if avoid else 'sin'} evasión. Ya arrancada, la STM32 la recorre sola: si se "
                        "cae el Bluetooth sigue hasta el final (para pararla sin Bluetooth: botón azul B1).")

    def upload_routine(self, segs: list[R.Segment], name: str) -> bool:
        if not self.is_connected():
            QMessageBox.information(self, "Subir rutina", "Conéctate primero.")
            return False
        lines = [P.cmd_routine_clear()] + [P.cmd_routine_add(s.v, s.w, s.dt * 1000) for s in segs]
        lines.append(P.cmd_param("r_safe", 1 if self.routines_tab.safe.isChecked() else 0))
        self.send_paced(lines)
        self.onboard_n = len(segs)
        self.log("sys", f"Subiendo «{name}» a la STM32: {len(segs)} segmentos (~{len(lines) * 0.035:.1f} s).")
        self.routines_tab.set_progress(0, f"Subiendo {len(segs)} segmentos…")
        return True

    def run_onboard(self, loops: int, n: int) -> None:
        self.stop_playback()
        if self.mode != P.MODE_MANUAL:
            self.paced.appendleft(P.cmd_mode(P.MODE_MANUAL))
            self.mode = P.MODE_MANUAL
            self._show_mode_page(self.mode)
        self.send_paced([P.cmd_routine_run(loops)])
        self.onboard_n = n
        self.onboard_running = True

    def _on_event(self, ev: tuple) -> None:
        if ev[0] == "qstep" and self.onboard_n:
            i = ev[1] % self.onboard_n
            self.routines_tab.set_progress((i + 1) / self.onboard_n,
                                           f"STM32 · segmento {i + 1}/{self.onboard_n}", i)
            self.play_pill.setVisible(True)
            self.play_pill.setText(f"STM32 · {i + 1}/{self.onboard_n}")
        elif ev[0] == "qend":
            self.onboard_running = False
            self.play_pill.setVisible(False)
            self.routines_tab.set_progress(1, "La STM32 terminó la rutina.")
        elif ev[0] == "info":
            self._hint(f"Firmware: {ev[1]}")
            m = re.match(r"encendida hace (\d+) s, ultimo reinicio por: (.*)", ev[1])
            lost = getattr(self, "_lost_at", None)
            if m and lost is not None:
                self._lost_at = None
                gap = time.monotonic() - lost
                if int(m.group(1)) < gap + 5:
                    self.log("err", f"Se cayó el enlace y la STM32 SÍ se reinició ({m.group(2)}). "
                                    "Probablemente bajó el voltaje al mover los motores.")
                else:
                    self.log("err", "Se cayó el enlace pero la STM32 siguió encendida: el que falló fue "
                                    "el HC-05 (alimentación o ruido del lado del Bluetooth).")
            if ev[1].lower().startswith("reinicio por") and "programador" not in ev[1]:
                if time.monotonic() - getattr(self, "_connected_at", 0.0) > 3.0:
                    self.log("err", f"La STM32 se reinició sola ({ev[1][13:].strip()}). Si pasa al "
                                    "mover los motores, es la alimentación: ver Problemas comunes.")
        elif ev[0] == "ident":
            self.ident_tab.on_ident(ev[1], ev[2])
        elif ev[0] == "mag":
            self.robot_tab.on_mag(*ev[1:])
        elif ev[0] == "magcal":
            ok, data = ev[1], ev[2]
            if ok:
                for name, val in data.items():
                    if name.startswith("mag_"):
                        self.params_tab.set_value(name, val)
                self.params_tab._save()
                self.log("sys", "Brújula calibrada: " + ", ".join(
                    f"{k}={v:g}" for k, v in data.items()))
            else:
                self.log("err", f"Calibración de brújula: {data}")
            self.robot_tab.on_magcal(ok, data)
        elif ev[0] == "wstep" and self.follow_onboard:
            i, code = ev[1], ev[2]
            frac = i / max(1, self.follow_n - 1)
            self._onboard_follow_text = f"STM32 · {N.STATE_NAME.get(code, '?')} · {frac * 100:.0f} %"
            self.routines_tab.set_progress(frac, self._onboard_follow_text)
            self.play_pill.setObjectName("warnPill" if code in (1, 2) else "playPill")
            restyle(self.play_pill)
            self.play_pill.setVisible(True)
            self.play_pill.setText(("Esquivando · " if code in (1, 2) else "Ruta · ") + f"{frac * 100:.0f} %")
        elif ev[0] == "wincomplete":
            lines, tries, name = getattr(self, "_onboard_upload", (None, 0, ""))
            got, total = ev[1], ev[2]
            if lines and tries < 2 and self.is_connected():
                self._onboard_upload = (lines, tries + 1, name)
                self.log("err", f"La ruta llegó incompleta a la STM32 ({got} de {total} puntos): "
                                f"la vuelvo a subir (intento {tries + 2} de 3).")
                self._onboard_follow_text = "volviendo a subir la ruta…"
                self.send_paced(list(lines))
            else:
                self.follow_onboard = False
                self.play_pill.setVisible(False)
                self.routines_tab.set_progress(0, "No se pudo subir la ruta completa.")
                self.log("err", f"La ruta no llegó completa a la STM32 ({got} de {total} puntos) después de "
                                "3 intentos. Acerca la PC al carro o usa el cable USB y vuelve a intentar.")
        elif ev[0] == "wend":
            ok = ev[1] == 1
            self.follow_onboard = False
            self.play_pill.setVisible(False)
            self.routines_tab.set_progress(1 if ok else 0, "La STM32 llegó al final de la ruta." if ok
                                           else "La STM32 se detuvo: bloqueada o abortada.")
            self.log("sys" if ok else "err", f"Ruta «{self.follow_name}» en la STM32: "
                     + ("llegó." if ok else "se detuvo sin llegar."))

    # ================================================================ datos
    def clear_data(self) -> None:
        self.buf.clear()
        self.loop_buf.clear()
        self.t_origin = None
        self.mcu_t_offset = 0.0
        self.mcu_t_last = None
        for c in (self.c_r, self.c_y, self.c_u, self.c_e):
            c.setData([], [])
        self._loop_labels()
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
            missing = not math.isfinite(te.yaw_deg) and not self.is_demo()
            if missing != getattr(self, "_yaw_missing", False):
                self._yaw_missing = missing
                if missing:
                    self.log("err", "La STM32 no manda yaw del IMU: «Ir recto» usa los encoders (menos preciso "
                                    "si patina). El firmware reintenta la IMU cada 3 s.")
                else:
                    self.log("sys", "Yaw del IMU disponible: «Ir recto» usa el giroscopio.")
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
        loop_rows = []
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
            if isinstance(s, P.LoopSample):
                row = np.array([tt[i], s.r_l, s.r_r, s.y_l, s.y_r, s.u_l, s.u_r, s.g, s.g_ref])
                loop_rows.append(row)
                r_, y_, u_ = project_loop(row[None, 1:], self.loop_view)
                rr[i], yy[i], uu[i] = r_[0], y_[0], u_[0]
            else:
                rr[i], yy[i], uu[i] = s.r, s.y, s.u
        if loop_rows:
            first = self.loop_buf.n == 0
            self.loop_buf.extend(np.array(loop_rows))
            if first:
                self._loop_labels()
        self.buf.extend(tt, rr, yy, uu)
        if self.logger.active:
            self.logger.control(tt, rr, yy, uu)
        self.last = (rr[-1], yy[-1], uu[-1])
        self.rate_hist.append((time.perf_counter(), n))
        return n

    def _on_tick(self) -> None:
        now = time.perf_counter()
        self.robot_tab.refresh(now)
        self._update_note()
        link = self.link
        if link is None:
            return
        self._drain_once()
        if not link.alive:
            err = link.error or "conexión cerrada"
            port_was_serial = isinstance(link, SerialLink)
            was = self.was_connected
            if port_was_serial and was:
                self._lost_at = time.monotonic()      # para saber luego si la STM32 se reinició
            self.disconnect_link()
            self.log("err", err)
            if port_was_serial and was and self.params_tab.autorec.isChecked():
                self.reconnect_left = 5
                self._set_status("busy", "Reconectando")
                self._conn_button("busy")
                self.reconnect_timer.start()
            else:
                self._set_status("err", "Error")
                self._hint("Revisa que el módulo esté emparejado y encendido, que no haya otro programa "
                           "usando el puerto y prueba el otro COM del módulo.")
            return
        if link.connected and not self._synced:
            self._synced = True
            self.was_connected = True
            self._connected_at = time.monotonic()
            self.reconnect_left = 0
            self.reconnect_timer.stop()
            if not (self.follow_onboard or self.onboard_running):
                link.send(P.cmd_mode(self.mode))
            else:
                self.log("sys", "Reconectado: la STM32 sigue con la ruta que va corriendo sola.")
            link.send(P.cmd_info())
            if self.is_demo():
                self.new_track(self.track_seed)
            if self.params_tab.auto_send.isChecked():
                self.send_paced([f"K,{n},{v:g}\n" for n, v, _ in self.params_tab.params()])
            elif not self.is_demo():
                # la calibración de la brújula y la geometría viven en la PC: siempre se mandan
                self.send_paced([f"K,{n},{v:g}\n" for n, v, _ in self.params_tab.params()
                                 if n.startswith(("mag_", "hh_"))
                                 or n in ("cpr_l", "cpr_r", "wheel_mm", "track_mm", "w_dz", "us_side_min")])
            if not self.is_demo():
                self.send_paced([f"K,odo_track,{self.geom.track_odo * 1000:.1f}\n"])
            if self.params_tab.log_chk.isChecked():
                base = self.logger.start()
                self.log("sys", f"Guardando sesión en {base}_*.csv")
        while self.rate_hist and now - self.rate_hist[0][0] > 1.0:
            self.rate_hist.popleft()
        rate = sum(n for _, n in self.rate_hist)
        if link.connected:
            self._conn_button("on")
            if link.stats.rx_lines == 0 or now - link.stats.last_rx > 2.0:
                if self._status_kind != "warn":
                    self._set_status("warn")
            elif self._status_kind != "ok":
                self._set_status("ok")
            self.rate_lbl.setText(f"{rate} muestras/s" if rate else "")

        r, y, u = self.last
        self.s_r.set(r)
        self.s_y.set(y)
        self.s_u.set(u)
        self.s_e.set(r - y if math.isfinite(r) and math.isfinite(y) else None)

        if self.stack.currentIndex() == 0:
            if self.buf.n:
                self.resp_note.set(f"{b(f'{rate} muestras/s')} · {self.buf.n} en memoria", "ok" if rate else "idle")
            if self.paused:
                return
            t, rr, yy, uu = self.buf.view(self.win_spin.value() * 1.05)
            if len(t) == 0:
                return
            self.c_r.setData(t, rr, connect="finite")
            self.c_y.setData(t, yy, connect="finite")
            self.c_u.setData(t, uu, connect="finite")
            if self.err_chk.isChecked():
                self.c_e.setData(t, rr - yy, connect="finite")
            else:
                self.c_e.setData([], [])
            t1 = t[-1]
            self.p1.setXRange(max(0.0, t1 - self.win_spin.value()), max(t1, self.win_spin.value() * 0.02),
                              padding=0)
            if self.auto_chk.isChecked():
                self._fit_y(self.p1, [rr, yy])
                if self.err_chk.isChecked():
                    self._fit_y(self.p_e, [rr - yy])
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
        """La gráfica del error (entrada del controlador) se quita o se pone entre r/y y u."""
        lay = self.glw.ci
        if on and self.p_e.scene() is None:
            lay.removeItem(self.p2)
            lay.addItem(self.p_e, row=1, col=0)
            lay.addItem(self.p2, row=2, col=0)
        elif not on and self.p_e.scene() is not None:
            lay.removeItem(self.p_e)
            lay.removeItem(self.p2)
            lay.addItem(self.p2, row=1, col=0)

    def _autoscale_changed(self, on: bool) -> None:
        for p in (self.p1, self.p_e, self.p2):
            p.setMouseEnabled(x=False, y=not on)

    def _pause(self, on: bool) -> None:
        self.paused = on
        self.pause_btn.setText(" Reanudar" if on else " Pausar")
        self.pause_btn.setIcon(icon("play" if on else "pause", T.MUTED))
        for p in (self.p1, self.p_e, self.p2):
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
        full = self.loop_buf.n == len(t)
        rows = self.loop_buf.view()[:, 1:] if full else None
        with open(path, "w", newline="") as fh:
            wr = csv.writer(fh)
            head = ["t_s", "r", "y", "u", "e"]
            if full:
                head += list(LoopBuffer.COLS) + [f"vista={LOOP_VIEWS[self.loop_view]}"]
            wr.writerow(head)
            for i, rw in enumerate(zip(t, r, y, u, r - y)):
                out = [f"{v:.6g}" for v in rw]
                if full:
                    out += [f"{v:.6g}" for v in rows[i]]
                wr.writerow(out)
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
        lv = s.value("loop_view", 0)
        self._set_loop_view(int(lv) if str(lv).isdigit() and int(lv) < len(LOOP_VIEWS) else 0)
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
    T.load_fonts()
    app.setStyleSheet(T.QSS)
    pal = app.palette()
    pal.setColor(QPalette.Link, QColor(T.C_Y))
    pal.setColor(QPalette.LinkVisited, QColor(T.C_E))
    pal.setColor(QPalette.Window, QColor(T.BG_BASE))
    pal.setColor(QPalette.Base, QColor(T.BG_BASE))
    pal.setColor(QPalette.Text, QColor(T.TEXT))
    pal.setColor(QPalette.WindowText, QColor(T.TEXT))
    pal.setColor(QPalette.Button, QColor(T.BG_BASE))
    pal.setColor(QPalette.ButtonText, QColor(T.TEXT))
    pal.setColor(QPalette.Highlight, QColor(T.ACCENT))
    app.setPalette(pal)
    app.setWindowIcon(QIcon(os.path.join(os.path.dirname(__file__), "icon.png")))
    w = MainWindow()
    w.show()
    if "--demo" in sys.argv or "--selftest" in sys.argv:
        w.port_cb.setCurrentIndex(w.port_cb.findData(DEMO_PORT))
        w.connect_link()
    if "--selftest" in sys.argv:  # CI: arrancar, correr el Demo 3 s y salir
        from PySide6.QtCore import QTimer
        QTimer.singleShot(3000, app.quit)
    return app.exec()
