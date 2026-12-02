"""Ventana principal."""
from __future__ import annotations

import csv
import math
import sys
import time
from collections import deque

import numpy as np
import pyqtgraph as pg
import os

from PySide6.QtCore import QEvent, QObject, QSettings, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QPlainTextEdit, QPushButton, QScrollArea, QSlider, QSpinBox,
    QVBoxLayout, QWidget,
)

from . import __version__
from . import protocol as P
from . import theme as T
from .analysis import DataBuffer, last_step_metrics
from .link import DEMO_PORT, BaseLink, DemoLink, SerialLink, list_serial_ports

BAUDS = ["9600", "19200", "38400", "57600", "115200", "230400", "460800"]
TIME_MODES = [("Auto", "auto"), ("Reloj de la PC", "pc"), ("t del MCU en s", "s"),
              ("t del MCU en ms", "ms")]


# ---------------------------------------------------------------- helpers UI
def card(title: str) -> tuple[QFrame, QVBoxLayout]:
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


class Stat(QWidget):
    def __init__(self, key: str, color: str) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(1)
        k = QLabel(key, objectName="statKey")
        self.v = QLabel("—", objectName="statVal")
        self.v.setStyleSheet(f"color: {color};")
        lay.addWidget(k)
        lay.addWidget(self.v)

    def set(self, x: float | None, fmt: str = "{:+.3f}") -> None:
        self.v.setText("—" if x is None or not math.isfinite(x) else fmt.format(x))


class DPad(QWidget):
    """Cruceta: ↑ ↓ avance/reversa, ← → giro, ■ paro."""

    def __init__(self, on_change, on_stop) -> None:
        super().__init__()
        self.on_change = on_change
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(6)
        self.btn = {}
        for name, txt, r, c in [("up", "▲", 0, 1), ("left", "◀", 1, 0), ("right", "▶", 1, 2),
                                ("down", "▼", 2, 1)]:
            b = QPushButton(txt, objectName="pad")
            b.setFocusPolicy(Qt.NoFocus)
            b.pressed.connect(self.on_change)
            b.released.connect(self.on_change)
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
    """Captura WASD / flechas / espacio a nivel aplicación."""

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
        key = ev.key()
        if et == QEvent.KeyPress and key in (Qt.Key_Space, Qt.Key_Escape):
            if not ev.isAutoRepeat():
                self.win.emergency_stop()
            return True
        if key in self.MAP and self.win.manual:
            if ev.isAutoRepeat():
                return True
            if et == QEvent.KeyPress:
                self.keys.add(self.MAP[key])
            else:
                self.keys.discard(self.MAP[key])
            return True
        return False


# ---------------------------------------------------------------- ventana
class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Beatrix · Control Link")
        self.resize(1360, 820)
        self.settings = QSettings("Beatrix", "ControlLink")

        self.link: BaseLink | None = None
        self.buf = DataBuffer()
        self.manual = False
        self.paused = False
        self.t_origin: float | None = None
        self.mcu_t_offset = 0.0
        self.mcu_t_last: float | None = None
        self.rate_hist: deque[tuple[float, int]] = deque(maxlen=60)
        self.last_drive: tuple[float, float] | None = None
        self.last_drive_tx = 0.0
        self.last = (math.nan, math.nan, math.nan)

        self._build()
        self.keyfilter = KeyFilter(self)
        QApplication.instance().installEventFilter(self.keyfilter)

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

    # ------------------------------------------------------------ layout
    def _build(self) -> None:
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        # Top bar
        top = QFrame(objectName="topbar")
        top.setFixedHeight(52)
        th = QHBoxLayout(top)
        th.setContentsMargins(18, 0, 18, 0)
        th.addWidget(QLabel("BEATRIX", objectName="brand"))
        sub = QLabel("Control Link · STM32 F446RE", objectName="brandSub")
        th.addSpacing(8)
        th.addWidget(sub)
        th.addStretch(1)
        self.rate_lbl = QLabel("", objectName="brandSub")
        th.addWidget(self.rate_lbl)
        th.addSpacing(10)
        self.status = QLabel(objectName="pill")
        th.addWidget(self.status)
        v.addWidget(top)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        v.addLayout(body, 1)

        # Sidebar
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

        # Main area
        main = QWidget()
        mv = QVBoxLayout(main)
        mv.setContentsMargins(16, 12, 16, 12)
        mv.setSpacing(10)
        mv.addLayout(self._build_plot_toolbar())
        mv.addWidget(self._build_plots(), 1)
        mv.addWidget(self._build_console())
        body.addWidget(main, 1)

        self._set_status("idle")

    def _build_connection(self) -> QWidget:
        f, lay = card("Conexión")
        row = QHBoxLayout()
        row.setSpacing(6)
        self.port_cb = QComboBox()
        self.port_cb.setMinimumWidth(0)
        self.port_cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        row.addWidget(self.port_cb, 1)
        rb = QPushButton("↻", objectName="ghost")
        rb.setToolTip("Buscar puertos")
        rb.clicked.connect(self.refresh_ports)
        row.addWidget(rb)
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
                                 "(sin punto = ms), si no, el reloj de la PC.")
        g.addWidget(field("Tiempo", self.tmode_cb), 1)
        lay.addLayout(g)

        self.conn_btn = QPushButton("Conectar", objectName="primary")
        self.conn_btn.clicked.connect(self.toggle_connection)
        lay.addWidget(self.conn_btn)
        self.conn_hint = QLabel("", objectName="muted")
        self.conn_hint.setWordWrap(True)
        self.conn_hint.setVisible(False)
        lay.addWidget(self.conn_hint)
        return f

    def _build_mode(self) -> QWidget:
        f, lay = card("Modo")
        seg = QHBoxLayout()
        seg.setSpacing(0)
        self.auto_btn = QPushButton("Automático", objectName="segL", checkable=True)
        self.man_btn = QPushButton("Manual", objectName="segR", checkable=True)
        self.auto_btn.setChecked(True)
        self.auto_btn.clicked.connect(lambda: self.set_manual(False))
        self.man_btn.clicked.connect(lambda: self.set_manual(True))
        seg.addWidget(self.auto_btn, 1)
        seg.addWidget(self.man_btn, 1)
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
        sb = QPushButton("Enviar", objectName="primary")
        sb.clicked.connect(self.send_reference)
        rr.addWidget(sb)
        rw = QWidget()
        rw.setLayout(rr)
        rr.setContentsMargins(0, 0, 0, 0)
        al.addWidget(field("Referencia r", rw))
        quick = QHBoxLayout()
        quick.setSpacing(6)
        for txt, fn in [("r = 0", lambda: self.send_reference(0.0)),
                        ("Invertir", lambda: self.send_reference(-self.ref_spin.value())),
                        ("Paro", self.emergency_stop)]:
            b = QPushButton(txt, objectName="danger" if txt == "Paro" else "")
            b.clicked.connect(fn)
            quick.addWidget(b, 1)
        al.addLayout(quick)
        self.mode_pages.append(a)
        lay.addWidget(a)

        # Manual
        m = QWidget()
        ml = QVBoxLayout(m)
        ml.setContentsMargins(0, 4, 0, 0)
        ml.setSpacing(10)
        pad_row = QHBoxLayout()
        pad_row.addStretch(1)
        self.dpad = DPad(lambda: None, self.emergency_stop)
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
        hint = QLabel("Teclado: W A S D o flechas · Espacio = paro", objectName="muted")
        hint.setWordWrap(True)
        ml.addWidget(hint)
        self.mode_pages.append(m)
        lay.addWidget(m)
        m.setVisible(False)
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
        self.m_hint = QLabel("Cambia la referencia para medir.", objectName="muted")
        self.m_hint.setWordWrap(True)
        lay.addWidget(self.m_hint)
        return f

    def _build_plot_toolbar(self) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setSpacing(6)
        title = QLabel("Respuesta del sistema")
        title.setStyleSheet("font-size: 15px; font-weight: 600;")
        h.addWidget(title)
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
        self.pause_btn = QPushButton("Pausar", objectName="ghost", checkable=True)
        self.pause_btn.toggled.connect(self._pause)
        h.addWidget(self.pause_btn)
        clr = QPushButton("Limpiar", objectName="ghost")
        clr.clicked.connect(self.clear_data)
        h.addWidget(clr)
        exp = QPushButton("Exportar CSV", objectName="ghost")
        exp.clicked.connect(self.export_csv)
        h.addWidget(exp)
        self.cons_btn = QPushButton("Consola", objectName="ghost", checkable=True)
        self.cons_btn.toggled.connect(lambda on: self.console_box.setVisible(on))
        h.addWidget(self.cons_btn)
        return h

    def _build_plots(self) -> QWidget:
        pg.setConfigOptions(antialias=True, background=T.BG_BASE, foreground=(230, 230, 230, 184))
        frame = QFrame(objectName="card")
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(6, 6, 6, 6)
        self.glw = pg.GraphicsLayoutWidget()
        self.glw.setBackground(T.BG_SURFACE)
        fl.addWidget(self.glw)

        axis_pen = pg.mkPen((180, 180, 180, 60))
        text_pen = pg.mkPen((230, 230, 230, 140))

        def style(p: pg.PlotItem, ylabel: str):
            p.showGrid(x=True, y=True, alpha=0.08)
            for ax in ("left", "bottom"):
                a = p.getAxis(ax)
                a.setPen(axis_pen)
                a.setTextPen(text_pen)
                a.setStyle(tickLength=-4)
            p.getAxis("left").setWidth(56)
            p.setLabel("left", ylabel, color="#8a8a8a")
            p.setClipToView(True)
            p.setDownsampling(auto=True, mode="peak")
            p.hideButtons()

        self.p1 = self.glw.addPlot(row=0, col=0)
        style(self.p1, "r, y")
        self.p1.setLabel("bottom", "")
        leg1 = self.p1.addLegend(offset=(-10, 8), labelTextColor=(230, 230, 230, 184),
                                 brush=pg.mkBrush(20, 20, 20, 200), pen=pg.mkPen(180, 180, 180, 40))
        leg1.setColumnCount(3)
        self.c_r = self.p1.plot(name="Referencia r", pen=pg.mkPen(T.C_REF, width=1.6, style=Qt.DashLine))
        self.c_y = self.p1.plot(name="Salida y", pen=pg.mkPen(T.C_Y, width=2))
        self.c_e = pg.PlotDataItem(pen=pg.mkPen(T.C_E, width=1.2))
        self.leg1 = leg1

        self.p2 = self.glw.addPlot(row=1, col=0)
        style(self.p2, "u")
        self.p2.setLabel("bottom", "tiempo [s]", color="#8a8a8a")
        self.p2.addLegend(offset=(-10, 8), labelTextColor=(230, 230, 230, 184),
                          brush=pg.mkBrush(20, 20, 20, 200), pen=pg.mkPen(180, 180, 180, 40))
        self.c_u = self.p2.plot(name="Entrada u", pen=pg.mkPen(T.C_U, width=1.8))
        self.p2.setXLink(self.p1)
        self.glw.ci.layout.setRowStretchFactor(0, 3)
        self.glw.ci.layout.setRowStretchFactor(1, 2)
        self.glw.ci.layout.setSpacing(8)
        return frame

    def _build_console(self) -> QWidget:
        self.console_box = QFrame(objectName="card")
        lay = QVBoxLayout(self.console_box)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(6)
        self.console = QPlainTextEdit(objectName="console")
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(2000)
        self.console.setFixedHeight(150)
        lay.addWidget(self.console)
        row = QHBoxLayout()
        self.cmd = QLineEdit()
        self.cmd.setPlaceholderText("Comando manual para la STM32 (ej. R,2.5) y Enter")
        self.cmd.returnPressed.connect(self._send_raw)
        row.addWidget(self.cmd, 1)
        self.show_tx = QCheckBox("Mostrar TX")
        row.addWidget(self.show_tx)
        lay.addLayout(row)
        self.console_box.setVisible(False)
        return self.console_box

    # ------------------------------------------------------------ status
    def _set_status(self, kind: str, text: str = "") -> None:
        colors = {"idle": T.H_DIM, "busy": T.WARN, "ok": T.OK, "warn": T.WARN, "err": T.ERR}
        labels = {"idle": "Desconectado", "busy": "Conectando…", "ok": "Conectado",
                  "warn": "Sin datos", "err": "Error"}
        c = colors[kind]
        self.status.setText(f'<span style="color:{c}">●</span>&nbsp; {text or labels[kind]}')
        self._status_kind = kind

    def log(self, kind: str, text: str, force: bool = False) -> None:
        if kind == "tx" and not force and not self.show_tx.isChecked():
            return
        col = {"rx": T.H_TEXT_2, "tx": T.C_Y, "sys": T.H_MUTED, "err": T.ERR}.get(kind, T.H_TEXT_2)
        prefix = {"rx": "←", "tx": "→", "sys": "·", "err": "!"}.get(kind, " ")
        ts = time.strftime("%H:%M:%S")
        safe = text.replace("&", "&amp;").replace("<", "&lt;")
        self.console.appendHtml(f'<span style="color:{T.H_DIM}">{ts}</span> '
                                f'<span style="color:{col}">{prefix} {safe}</span>')
        if kind == "err" and not self.cons_btn.isChecked():
            self.cons_btn.setChecked(True)

    # ------------------------------------------------------------ puertos
    def _hint(self, text: str) -> None:
        self.conn_hint.setText(text)
        self.conn_hint.setVisible(bool(text))

    def refresh_ports(self) -> None:
        current = self.port_cb.currentData()
        self._ports_sig = None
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
            self._hint("No hay puertos. Empareja el HC-05 en Bluetooth de Windows "
                                   "(PIN 1234 o 0000) o usa el modo Demo.")
        elif bt:
            self._hint(f"{len(bt)} puerto(s) Bluetooth. Si uno no responde, "
                                   "prueba el otro (Windows crea 2 por módulo).")
        else:
            self._hint("")

    def _auto_refresh_ports(self) -> None:
        if self.link and self.link.alive:
            return
        sig = tuple(p.device for p in list_serial_ports())
        if sig != getattr(self, "_ports_sig", None):
            self.refresh_ports()

    # ------------------------------------------------------------ conexión
    def toggle_connection(self) -> None:
        if self.link and self.link.alive:
            self.disconnect_link()
        else:
            self.connect_link()

    def connect_link(self) -> None:
        port = self.port_cb.currentData()
        if not port:
            return
        tmode = self.tmode_cb.currentData()
        unit = "auto" if tmode in ("auto", "pc") else tmode
        if port == DEMO_PORT:
            self.link = DemoLink(unit)
        else:
            try:
                baud = int(self.baud_cb.currentText())
            except ValueError:
                QMessageBox.warning(self, "Baudios", "Valor de baudios inválido.")
                return
            self.link = SerialLink(port, baud, unit)
        self.clear_data()
        self.link.start()
        self._synced = False
        self.conn_btn.setText("Cancelar")
        self.conn_btn.setObjectName("")
        self._restyle(self.conn_btn)
        self._set_status("busy")
        self._save()

    def disconnect_link(self) -> None:
        if self.link:
            if self.link.connected:
                self.link.send(P.cmd_stop())
                time.sleep(0.05)
            self.link.stop()
        self._drain_once()
        self.link = None
        self.conn_btn.setText("Conectar")
        self.conn_btn.setObjectName("primary")
        self._restyle(self.conn_btn)
        self._set_status("idle")
        self.rate_lbl.setText("")

    @staticmethod
    def _restyle(w: QWidget) -> None:
        w.style().unpolish(w)
        w.style().polish(w)

    def send(self, text: str) -> bool:
        if self.link and self.link.connected:
            self.link.send(text)
            return True
        return False

    # ------------------------------------------------------------ comandos
    def send_reference(self, value: float | None = None) -> None:
        if value is not None and not isinstance(value, bool):
            self.ref_spin.setValue(value)
        if self.manual:
            self.set_manual(False)
        if not self.send(P.cmd_reference(self.ref_spin.value())):
            self.log("sys", "No conectado: la referencia no se envió.")

    def set_manual(self, on: bool) -> None:
        self.manual = on
        self.auto_btn.setChecked(not on)
        self.man_btn.setChecked(on)
        self.mode_pages[0].setVisible(not on)
        self.mode_pages[1].setVisible(on)
        self.keyfilter.keys.clear()
        self.send(P.cmd_stop())
        self.send(P.cmd_mode(on))
        self.last_drive = None
        if on:
            self.setFocus()

    def emergency_stop(self) -> None:
        if hasattr(self, "keyfilter"):
            self.keyfilter.keys.clear()
        self.send(P.cmd_stop())
        self.last_drive = (0.0, 0.0)
        self.last_drive_tx = time.perf_counter()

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

    def _drive_tick(self) -> None:
        if not self.manual or not (self.link and self.link.connected):
            return
        keys = self.dpad.pressed() | self.keyfilter.keys
        s = self.speed.value() / 100.0
        v = s * ((1 if "up" in keys else 0) - (1 if "down" in keys else 0))
        w = s * ((1 if "left" in keys else 0) - (1 if "right" in keys else 0))
        now = time.perf_counter()
        changed = self.last_drive != (v, w)
        # mientras se mueve, reenviar cada 200 ms (para el watchdog de la STM32)
        keepalive = (v or w) and now - self.last_drive_tx > 0.2
        if changed or keepalive:
            self.link.send(P.cmd_drive(v, w))
            self.last_drive = (v, w)
            self.last_drive_tx = now

    # ------------------------------------------------------------ datos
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
        for k, t in logs:
            self.log(k, t)
        if not samples:
            return 0
        use_pc = self.tmode_cb.currentData() == "pc"
        n = len(samples)
        tt = np.empty(n)
        rr = np.empty(n)
        yy = np.empty(n)
        uu = np.empty(n)
        for i, (pc_t, s) in enumerate(samples):
            if s.t is not None and not use_pc:
                if self.mcu_t_last is not None and s.t + self.mcu_t_offset < self.mcu_t_last - 0.5:
                    # el MCU se reinició: continuar la gráfica
                    self.mcu_t_offset = self.mcu_t_last - s.t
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
        self.last = (rr[-1], yy[-1], uu[-1])
        self.rate_hist.append((time.perf_counter(), n))
        return n

    def _on_tick(self) -> None:
        link = self.link
        if link is None:
            return
        self._drain_once()

        # estado
        if not link.alive:
            err = link.error or "conexión cerrada"
            self.disconnect_link()
            self._set_status("err", "Error")
            self.log("err", f"{err}")
            hint = ("Revisa que el módulo esté emparejado y encendido, que no haya otro programa "
                    "usando el puerto y prueba el otro COM del módulo.")
            self._hint(hint)
            return
        if link.connected and not getattr(self, "_synced", True):
            self._synced = True
            link.send(P.cmd_mode(self.manual))
        now = time.perf_counter()
        while self.rate_hist and now - self.rate_hist[0][0] > 1.0:
            self.rate_hist.popleft()
        rate = sum(n for _, n in self.rate_hist)
        if link.connected:
            self.conn_btn.setText("Desconectar")
            if link.stats.samples == 0 or now - link.stats.last_rx > 2.0:
                self._set_status("warn", "Conectado · sin datos")
            else:
                self._set_status("ok")
            self.rate_lbl.setText(f"{rate} muestras/s" if rate else "")

        # valores en vivo
        r, y, u = self.last
        self.s_r.set(r)
        self.s_y.set(y)
        self.s_u.set(u)
        self.s_e.set(r - y if math.isfinite(r) and math.isfinite(y) else None)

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
        # basta con los últimos 120 s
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
        default = time.strftime("control_%Y%m%d_%H%M%S.csv")
        path, _ = QFileDialog.getSaveFileName(self, "Exportar CSV", default, "CSV (*.csv)")
        if not path:
            return
        t, r, y, u = self.buf.view(None)
        with open(path, "w", newline="") as fh:
            wr = csv.writer(fh)
            wr.writerow(["t_s", "r", "y", "u"])
            for row in zip(t, r, y, u):
                wr.writerow([f"{v:.6g}" for v in row])
        self.log("sys", f"Exportado {len(t)} muestras a {path}")

    # ------------------------------------------------------------ settings
    def _restore(self) -> None:
        s = self.settings
        port = s.value("port", "")
        i = self.port_cb.findData(port)
        if i >= 0:
            self.port_cb.setCurrentIndex(i)
        self.baud_cb.setCurrentText(str(s.value("baud", "9600")))
        i = self.tmode_cb.findData(s.value("tmode", "auto"))
        self.tmode_cb.setCurrentIndex(max(0, i))
        self.win_spin.setValue(int(s.value("window", 10)))
        self.speed.setValue(int(s.value("speed", 50)))
        self.ref_spin.setValue(float(s.value("ref", 1.0)))

    def _save(self) -> None:
        s = self.settings
        s.setValue("port", self.port_cb.currentData())
        s.setValue("baud", self.baud_cb.currentText())
        s.setValue("tmode", self.tmode_cb.currentData())
        s.setValue("window", self.win_spin.value())
        s.setValue("speed", self.speed.value())
        s.setValue("ref", self.ref_spin.value())

    def closeEvent(self, ev) -> None:  # noqa: N802
        self._save()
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
    app.setWindowIcon(QIcon(os.path.join(os.path.dirname(__file__), "icon.png")))
    w = MainWindow()
    w.show()
    if "--demo" in sys.argv:
        i = w.port_cb.findData(DEMO_PORT)
        w.port_cb.setCurrentIndex(i)
        w.connect_link()
    return app.exec()
