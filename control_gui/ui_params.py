"""Pestaña Parámetros: geometría del robot, parámetros del firmware (K,...) y datos."""
from __future__ import annotations

import math

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QDoubleSpinBox, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog,
                               QHeaderView, QLabel, QLineEdit, QMessageBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from . import storage
from .robot import RobotGeometry
from .ui_common import button, card, muted


def spin(lo, hi, val, dec=3, step=0.01, suffix="") -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(dec)
    s.setSingleStep(step)
    s.setValue(val)
    if suffix:
        s.setSuffix(suffix)
    return s


class ParamsTab(QWidget):
    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
        cfg = ctx.config
        g = ctx.geom

        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)

        # ---------------- parámetros del firmware
        pc, pl = card("Parámetros del firmware", "comando K")
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Nombre", "Valor", "Descripción"])
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.setColumnWidth(1, 110)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setAlternatingRowColors(True)
        for name, val, desc in storage.migrate_params(cfg.get("params", storage.DEFAULT_PARAMS)):
            self._add(name, val, desc)
        self.table.itemChanged.connect(lambda *_: self._save())
        pl.addWidget(self.table, 1)
        r = QHBoxLayout()
        r.setSpacing(6)
        r.addWidget(button("Agregar", "", slot=lambda: self._add("nuevo", 0, ""), ico="plus"))
        r.addWidget(button("Quitar", "", slot=self._remove, ico="minus"))
        r.addWidget(button("", "ghost", "Restaurar los parámetros por defecto", slot=self._restore, ico="rotate"))
        r.addStretch(1)
        r.addWidget(button("Enviar fila", "", "Envía el parámetro seleccionado", slot=self.send_selected, ico="send"))
        r.addWidget(button("Enviar todos", "primary", slot=self.send_all, ico="send"))
        pl.addLayout(r)
        self.auto_send = QCheckBox("Enviar todos al conectar")
        self.auto_send.setChecked(bool(cfg.get("params_on_connect", False)))
        self.auto_send.toggled.connect(lambda *_: self._save())
        pl.addWidget(self.auto_send)
        pl.addWidget(muted("Cada fila se manda como K,<nombre>,<valor>. En el firmware léelos con "
                           "CtrlLink_Param(\"kp\", 1.0f). Agrega los que necesite tu controlador cuando "
                           "esté el modelo de la planta."))
        h.addWidget(pc, 3)

        # ---------------- robot + datos
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(12)

        gc, gl = card("Robot", "medidas del STEP")
        gg = QGridLayout()
        gg.setHorizontalSpacing(10)
        gg.setVerticalSpacing(8)
        self.g_wd = spin(10, 500, g.wheel_diameter * 1000, 1, 0.5, " mm")
        self.g_tr = spin(10, 1000, g.track * 1000, 1, 0.5, " mm")
        self.g_to = spin(10, 2000, g.track_odo * 1000, 1, 1, " mm")
        self.g_to.setToolTip("Para el rumbo con encoders cuando no hay IMU. Las ruedas patinan al girar, "
                             "así que es mayor que la vía real. Usa «Calibrar giro…».")
        self.g_tk = spin(1, 1e6, g.ticks_per_rev, 1, 1, "")
        self.g_vm = spin(0.01, 5, g.v_max, 3, 0.05, " m/s")
        self.g_wm = spin(0.1, 30, g.w_max, 2, 0.1, " rad/s")
        rows = [("Diámetro de rueda", self.g_wd), ("Vía (entre ruedas motrices)", self.g_tr),
                ("Vía efectiva (rumbo sin IMU)", self.g_to),
                ("Cuentas por vuelta de rueda", self.g_tk), ("v máx. (v = 1)", self.g_vm),
                ("ω máx. (w = 1)", self.g_wm)]
        for i, (lbl, w) in enumerate(rows):
            gg.addWidget(QLabel(lbl, objectName="muted"), i, 0)
            gg.addWidget(w, i, 1)
            w.valueChanged.connect(self._geom_changed)
        gl.addLayout(gg)
        gl.addWidget(button("Calibrar giro…", "ghost", "Mide la vía efectiva girando el robot vueltas completas",
                            slot=self._cal_turn, ico="crosshair"))
        gl.addWidget(muted("Diámetro y vía salen del STEP. Cuentas por vuelta = PPR del encoder × 4 × "
                           "reducción (JGA25-371 de 140 RPM: 11 PPR; confirma la reducción). v_max y ω_max (por defecto, los nominales "
                           "de 140 RPM sin carga) solo "
                           "afectan la vista previa de las rutinas: mídelas con una corrida real."))
        rv.addWidget(gc)

        dc, dl = card("Datos")
        dr = QHBoxLayout()
        self.dir_edit = QLineEdit(storage.data_dir())
        self.dir_edit.setReadOnly(True)
        dr.addWidget(self.dir_edit, 1)
        dr.addWidget(button("Cambiar", "", slot=self._change_dir, ico="folder"))
        dl.addLayout(dr)
        dl.addWidget(button("Abrir carpeta de datos", "ghost", ico="folder",
                            slot=lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(storage.data_dir()))))
        self.log_chk = QCheckBox("Guardar cada sesión en CSV (logs/)")
        self.log_chk.setChecked(bool(cfg.get("log_sessions", False)))
        self.log_chk.toggled.connect(lambda *_: self._save())
        dl.addWidget(self.log_chk)
        self.countdown = QCheckBox("Cuenta regresiva de 3 s antes de grabar")
        self.countdown.setChecked(bool(cfg.get("countdown", True)))
        self.countdown.toggled.connect(lambda *_: self._save())
        dl.addWidget(self.countdown)
        self.trim = QCheckBox("Quitar pausas al inicio y al final de la grabación")
        self.trim.setChecked(bool(cfg.get("trim_idle", True)))
        self.trim.toggled.connect(lambda *_: self._save())
        dl.addWidget(self.trim)
        self.autorec = QCheckBox("Reconectar solo si se cae el Bluetooth")
        self.autorec.setChecked(bool(cfg.get("auto_reconnect", True)))
        self.autorec.toggled.connect(lambda *_: self._save())
        dl.addWidget(self.autorec)
        rv.addWidget(dc)
        rv.addStretch(1)
        h.addWidget(right, 2)

    # ------------------------------------------------ tabla
    def _add(self, name, val, desc) -> None:
        self.table.blockSignals(True)
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(str(name)))
        v = QTableWidgetItem(f"{float(val):g}")
        v.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.table.setItem(r, 1, v)
        self.table.setItem(r, 2, QTableWidgetItem(str(desc)))
        self.table.blockSignals(False)
        self._save()

    def _remove(self) -> None:
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)
            self._save()

    def _restore(self) -> None:
        if QMessageBox.question(self, "Parámetros", "¿Restaurar los parámetros por defecto?") != QMessageBox.Yes:
            return
        self.table.setRowCount(0)
        for n, v, d in storage.DEFAULT_PARAMS:
            self._add(n, v, d)

    def params(self) -> list[list]:
        out = []
        for r in range(self.table.rowCount()):
            try:
                name = self.table.item(r, 0).text().strip()
                val = float(self.table.item(r, 1).text().replace(",", "."))
            except (ValueError, AttributeError):
                continue
            desc = self.table.item(r, 2).text() if self.table.item(r, 2) else ""
            if name and "," not in name:
                out.append([name, val, desc])
        return out

    def value(self, name: str, default: float) -> float:
        for n, v, _ in self.params():
            if n == name:
                return v
        return default

    def set_value(self, name: str, val: float) -> None:
        for r in range(self.table.rowCount()):
            if self.table.item(r, 0).text().strip() == name:
                self.table.item(r, 1).setText(f"{val:g}")
                return
        self._add(name, val, "")

    def send_selected(self) -> None:
        r = self.table.currentRow()
        ps = self.params()
        if 0 <= r < len(ps):
            self.ctx.send_paced([f"K,{ps[r][0]},{ps[r][1]:g}\n"])

    def send_all(self) -> None:
        if not self.ctx.is_connected():
            QMessageBox.information(self, "Parámetros", "Conéctate primero a la STM32.")
            return
        self.ctx.send_paced([f"K,{n},{v:g}\n" for n, v, _ in self.params()])

    # ------------------------------------------------ robot / datos
    def geometry(self) -> RobotGeometry:
        g = RobotGeometry.from_dict(self.ctx.geom.to_dict())
        g.wheel_diameter = self.g_wd.value() / 1000
        g.track = self.g_tr.value() / 1000
        g.track_odo = self.g_to.value() / 1000
        g.ticks_per_rev = self.g_tk.value()
        g.v_max = self.g_vm.value()
        g.w_max = self.g_wm.value()
        return g

    def _cal_turn(self) -> None:
        """Vía efectiva = (avance der. − avance izq.) / (2π · vueltas). Sin IMU el rumbo sale de
        aquí, y es lo que hace que el carro se vaya separando de la ruta poco a poco."""
        odo = self.ctx.robot_tab.odo
        if not self.ctx.is_connected() or odo._l is None:
            QMessageBox.information(self, "Calibrar giro", "Conéctate primero: hace falta la telemetría con los encoders.")
            return
        n, ok = QInputDialog.getInt(self, "Calibrar giro",
                                    "1. Pon una marca en el piso hacia donde apunta el frente del robot.\n"
                                    "2. Elige cuántas vueltas completas le vas a dar (más = más exacto).\n"
                                    "3. Pulsa OK, gíralo en su lugar con A o D en modo Manual, sobre el mismo piso de la\n"
                                    "   pista, hasta que vuelva a apuntar exacto a la marca, y luego pulsa «Terminar».\n\n"
                                    "Vueltas:", 3, 1, 20)
        if not ok:
            return
        l0, r0 = odo._l, odo._r
        box = QMessageBox(QMessageBox.Information, "Calibrar giro",
                          f"Gíralo {n} vuelta(s) completas y deténlo apuntando a la marca.", parent=self)
        box.addButton("Terminar", QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Cancel)
        box.setModal(False)
        box.setWindowModality(Qt.NonModal)

        def done(btn):
            if box.buttonRole(btn) != QMessageBox.AcceptRole:
                return
            k = self.ctx.geom.meters_per_tick
            diff = abs((odo._r - r0) - (odo._l - l0)) * k
            if diff < 0.05:
                QMessageBox.warning(self, "Calibrar giro", "Los encoders casi no cambiaron: ¿llegó la telemetría?")
                return
            track = diff / (2 * math.pi * n)
            old = self.g_to.value()
            self.g_to.setValue(track * 1000)
            QMessageBox.information(self, "Calibrar giro",
                                    f"Vía efectiva: {track * 1000:.0f} mm (antes {old:.0f} mm; la vía real es "
                                    f"{self.g_tr.value():.0f} mm). Se manda a la STM32 al conectar y al correr "
                                    "rutas en la STM32.")
            if self.ctx.is_connected():
                self.ctx.send_cmd(f"K,odo_track,{track * 1000:.1f}\n")
        box.buttonClicked.connect(done)
        box.show()

    def _geom_changed(self, *_) -> None:
        self.ctx.set_geometry(self.geometry())
        self._save()

    def _change_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Carpeta de datos", storage.data_dir())
        if d:
            storage.set_data_dir(d)
            self.dir_edit.setText(storage.data_dir())
            self.ctx.on_data_dir_changed()

    def _save(self) -> None:
        cfg = self.ctx.config
        cfg["params"] = self.params()
        cfg["params_on_connect"] = self.auto_send.isChecked() if hasattr(self, "auto_send") else False
        if hasattr(self, "log_chk"):
            cfg["log_sessions"] = self.log_chk.isChecked()
            cfg["countdown"] = self.countdown.isChecked()
            cfg["trim_idle"] = self.trim.isChecked()
            cfg["auto_reconnect"] = self.autorec.isChecked()
            cfg["geometry"] = self.geometry().to_dict()
        self.ctx.save_config()
