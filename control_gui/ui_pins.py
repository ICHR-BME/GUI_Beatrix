"""Pestaña Pines: a qué pin de la Nucleo va cada sensor, con validación."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QHeaderView,
                               QLabel, QMessageBox, QSplitter, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from . import pins as PN
from . import storage
from . import theme as T
from .ui_common import button, card, muted, scrollable

LEVEL_ICON = {"ok": ("✓", T.OK), "warn": ("!", T.WARN), "err": ("✗", T.ERR), "empty": ("·", T.FAINT)}
POSITIONS = [("FL", "Frontal izq."), ("FR", "Frontal der."), ("L", "Lateral izq."), ("R", "Lateral der."),
             ("—", "Sin usar")]
GROUP_COLORS = {"US": "#7da8e0", "ENC": "#c4a0e8", "IMU": "#8fbf8f", "BT": "#d4c88a", "MOT": "#d4a070"}  # paleta de ORION


def group_color(group: str) -> str:
    for k, c in GROUP_COLORS.items():
        if group.startswith(k):
            return c
    return T.H_TEXT_2


class PinsTab(QWidget):
    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
        self.cfg = self._load()
        self.combos: dict[str, QComboBox] = {}

        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        h.addWidget(split)

        # --- tabla
        tc, tl = card("Conexiones de la STM32", "NUCLEO-F446RE")
        top = QHBoxLayout()
        self.summary = QLabel()
        top.addWidget(self.summary, 1)
        top.addWidget(button("Restaurar", "ghost", "Vuelve al mapa de pines por defecto", slot=self.restore,
                             ico="rotate"))
        top.addWidget(button("Cargar", "ghost", slot=self.load_file, ico="folder"))
        top.addWidget(button("Guardar como", "ghost", slot=self.save_as, ico="download"))
        tl.addLayout(top)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Señal", "Pin", "Periférico", "Estado", "En caliente"])
        hh = self.table.horizontalHeader()
        for c, wdt in enumerate((215, 140, 140, 300, 80)):
            hh.setSectionResizeMode(c, QHeaderView.Interactive)
            self.table.setColumnWidth(c, wdt)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        hh.setMinimumSectionSize(60)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.setWordWrap(True)
        self.table.setTextElideMode(Qt.ElideRight)
        self.table.setSelectionMode(QTableWidget.NoSelection)
        tl.addWidget(self.table, 1)
        tl.addWidget(muted("Escribe el pin como D10, A0 o PB6. Los cambios se guardan solos. "
                           "\"En caliente\" = se puede cambiar sin recompilar (comando P). Los encoders, el I2C, "
                           "el UART y el PWM dependen del .ioc: cámbialos en CubeMX y regenera beatrix_pins.h."))
        split.addWidget(tc)

        # --- panel derecho
        side = QWidget()
        sv = QVBoxLayout(side)
        sv.setContentsMargins(12, 0, 0, 0)
        sv.setSpacing(12)

        uc, ul = card("Posición de cada ultrasónico")
        ug = QGridLayout()
        ug.setHorizontalSpacing(10)
        ug.setVerticalSpacing(6)
        self.pos_cb: dict[str, QComboBox] = {}
        for i, us in enumerate(("US1", "US2", "US3", "US4")):
            ug.addWidget(QLabel(f"{us} → d{i + 1}"), i, 0)
            cb = QComboBox()
            for code, name in POSITIONS:
                cb.addItem(f"{name} ({code})" if code != "—" else name, code)
            cb.setCurrentIndex(max(0, cb.findData(self.cfg.us_position.get(us, "—"))))
            cb.currentIndexChanged.connect(self._on_change)
            self.pos_cb[us] = cb
            ug.addWidget(cb, i, 1)
        ul.addLayout(ug)
        ul.addWidget(muted("Define qué distancia de la telemetría (d1…d4) se dibuja en cada lugar del robot."))
        sv.addWidget(uc)

        bc, bl = card("Headers Arduino")
        self.board = QGridLayout()
        self.board.setHorizontalSpacing(4)
        self.board.setVerticalSpacing(4)
        self.chips: dict[str, QLabel] = {}
        names = [f"D{i}" for i in range(16)] + [f"A{i}" for i in range(6)]
        for i, n in enumerate(names):
            lb = QLabel(n, objectName="chip")
            lb.setAlignment(Qt.AlignCenter)
            lb.setMinimumWidth(58)
            lb.setMinimumHeight(36)
            self.chips[n] = lb
            self.board.addWidget(lb, i // 3, i % 3)
        bl.addLayout(self.board)
        bl.addWidget(muted("Color = qué lo usa (azul ultrasónicos, violeta encoders, verde IMU, "
                           "amarillo Bluetooth, naranja motores). Rojo = conflicto."))
        sv.addWidget(bc)

        ac, al = card("Firmware")
        al.addWidget(button("Generar beatrix_pins.h", "primary",
                            "Cabecera con #define de cada pin + lista para CubeMX", slot=self.gen_header, ico="code"))
        al.addWidget(button("Copiar lista para CubeMX", "", slot=self.copy_checklist, ico="copy"))
        al.addWidget(button("Enviar pines GPIO a la STM32", "",
                            "Manda P,<señal>,<pin> para TRIG/ECHO/IN1/IN2 (sin recompilar)", slot=self.send_runtime,
                            ico="send"))
        sv.addWidget(ac)
        sv.addStretch(1)
        side.setMinimumWidth(280)
        side.setMaximumWidth(330)
        split.addWidget(scrollable(side, 340))
        split.setSizes([1000, 290])

        self._build_rows()
        self.validate()

    # ------------------------------------------------ datos
    def _load(self) -> PN.PinConfig:
        try:
            return PN.PinConfig.load(storage.pins_path())
        except (OSError, ValueError):
            return PN.PinConfig()

    def save(self) -> None:
        try:
            self.cfg.save(storage.pins_path())
        except OSError as exc:
            self.ctx.log("err", f"No se pudo guardar pines.json: {exc}")

    def _build_rows(self) -> None:
        self.table.setRowCount(0)
        self.combos.clear()
        options = [PN.pin_label(p) for p in sorted(PN.ARDUINO.values(), key=lambda p: (
            PN.PIN_TO_ARDUINO[p][0], int(PN.PIN_TO_ARDUINO[p][1:])))]
        options += [PN.pin_label(p) for p in PN.ALL_PINS if p not in PN.PIN_TO_ARDUINO]
        for s in self.cfg.signals:
            r = self.table.rowCount()
            self.table.insertRow(r)
            it = QTableWidgetItem(f"{s.label}\n{s.name}")
            it.setForeground(Qt.white)
            it.setToolTip(s.name)
            self.table.setItem(r, 0, it)
            cb = QComboBox()
            cb.setEditable(True)
            cb.addItem(PN.pin_label(""), "")
            for o in options:
                cb.addItem(o, PN.parse_pin(o))
            idx = cb.findData(s.pin)
            cb.setCurrentIndex(idx if idx >= 0 else 0)
            cb.setInsertPolicy(QComboBox.NoInsert)
            cb.activated.connect(lambda _i, name=s.name: self._combo_changed(name))
            cb.lineEdit().editingFinished.connect(lambda name=s.name: self._combo_changed(name))
            cb.setStyleSheet(f"QComboBox {{ border-left: 3px solid {group_color(s.group)}; }}")
            self.combos[s.name] = cb
            self.table.setCellWidget(r, 1, cb)
            for c in (2, 3, 4):
                self.table.setItem(r, c, QTableWidgetItem(""))
            self.table.item(r, 4).setText("sí" if s.kind in PN.RUNTIME_KINDS else "CubeMX")

    def _combo_changed(self, name: str) -> None:
        cb = self.combos[name]
        text = cb.currentText()
        try:
            pin = PN.parse_pin(text)
        except ValueError as exc:
            QMessageBox.warning(self, "Pin", str(exc))
            pin = self.cfg.get(name).pin
        sig = self.cfg.get(name)
        cb.blockSignals(True)
        idx = cb.findData(pin)
        cb.setCurrentIndex(idx if idx >= 0 else 0)
        cb.blockSignals(False)
        if sig.pin != pin:
            sig.pin = pin
            self._on_change()

    def _on_change(self, *_) -> None:
        for us, cb in self.pos_cb.items():
            self.cfg.us_position[us] = cb.currentData()
        self.save()
        self.validate()
        self.ctx.on_pins_changed()

    def validate(self) -> None:
        res = PN.validate(self.cfg)
        for r, s in enumerate(self.cfg.signals):
            c = res.get(s.name)
            icon, col = LEVEL_ICON[c.level]
            self.table.item(r, 2).setText(c.periph)
            st = self.table.item(r, 3)
            st.setText(f"{icon}  {c.msg}".strip())
            st.setForeground(pg_color(col))
            st.setToolTip(c.msg)
        e, w, p = PN.summary(res)
        parts = [f'<span style="color:{T.ERR if e else T.OK}">{e} errores</span>',
                 f'<span style="color:{T.WARN if w else T.H_MUTED}">{w} avisos</span>',
                 f'<span style="color:{T.H_MUTED}">{p} pendientes</span>']
        self.summary.setText(" · ".join(parts))
        # chips del header
        for n, lb in self.chips.items():
            pin = PN.ARDUINO[n]
            users = [s for s in self.cfg.signals if s.pin == pin]
            if not users:
                lb.setText(f"{n}\n{pin}")
                lb.setStyleSheet("")
                lb.setToolTip("Libre")
                continue
            bad = any(res[s.name].level == "err" for s in users)
            col = T.ERR if bad else group_color(users[0].group)
            lb.setText(f"{n}\n{users[0].name}")
            lb.setToolTip("\n".join(f"{s.name}: {s.label}" for s in users))
            lb.setStyleSheet(f"QLabel#chip {{ border-color: {col}; color: {col}; }}")
        self.result = res

    # ------------------------------------------------ acciones
    def restore(self) -> None:
        if QMessageBox.question(self, "Restaurar pines", "¿Volver al mapa de pines por defecto?") != QMessageBox.Yes:
            return
        self.cfg = PN.PinConfig()
        self._build_rows()
        for us, cb in self.pos_cb.items():
            cb.setCurrentIndex(max(0, cb.findData(self.cfg.us_position.get(us, "—"))))
        self._on_change()

    def load_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Cargar mapa de pines", "", "Pines (*.json)")
        if not path:
            return
        try:
            self.cfg = PN.PinConfig.load(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Pines", str(exc))
            return
        self._build_rows()
        for us, cb in self.pos_cb.items():
            cb.setCurrentIndex(max(0, cb.findData(self.cfg.us_position.get(us, "—"))))
        self._on_change()

    def save_as(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Guardar mapa de pines", "pines_beatrix.json", "Pines (*.json)")
        if path:
            self.cfg.save(path)

    def gen_header(self) -> None:
        e, _, _ = PN.summary(PN.validate(self.cfg))
        if e and QMessageBox.question(self, "beatrix_pins.h",
                                      f"Hay {e} errores en el mapa de pines. ¿Generar de todos modos?") != QMessageBox.Yes:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Generar beatrix_pins.h",
                                              os.path.join(storage.data_dir(), "beatrix_pins.h"),
                                              "Cabecera C (*.h)")
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(PN.generate_header(self.cfg))
            self.ctx.log("sys", f"Generado {path}. Cópialo a Core/Inc de tu proyecto de CubeIDE.")

    def copy_checklist(self) -> None:
        lines = PN.cubemx_checklist(self.cfg)
        QGuiApplication.clipboard().setText("\n".join(lines))
        self.ctx.log("sys", "Lista para CubeMX copiada:\n  " + "\n  ".join(lines))

    def send_runtime(self) -> None:
        sigs = [s for s in self.cfg.signals if s.kind in PN.RUNTIME_KINDS and s.pin]
        if not sigs:
            return
        if not self.ctx.is_connected():
            QMessageBox.information(self, "Pines", "Conéctate primero a la STM32.")
            return
        self.ctx.send_paced([f"P,{s.name},{s.pin}\n" for s in sigs])
        self.ctx.log("sys", f"Enviados {len(sigs)} pines GPIO. El firmware debe usar CtrlLink_GetPin().")

    def us_order(self) -> list[int | None]:
        """Para FL, FR, L, R: qué índice d1..d4 (0..3) le toca, o None."""
        out = []
        for code in ("FL", "FR", "L", "R"):
            idx = None
            for i, us in enumerate(("US1", "US2", "US3", "US4")):
                if self.cfg.us_position.get(us) == code:
                    idx = i
                    break
            out.append(idx)
        return out


def pg_color(hex_or_name: str):
    from PySide6.QtGui import QColor
    return QColor(hex_or_name)
