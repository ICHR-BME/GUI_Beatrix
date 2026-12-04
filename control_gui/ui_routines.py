"""Pestaña Rutinas: biblioteca, editor de segmentos, vista previa y reproducción."""
from __future__ import annotations

import math
import os
import shutil
import time

import pyqtgraph as pg
from PySide6.QtCore import QSettings, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QPlainTextEdit,
                               QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QProgressBar,
                               QSpinBox, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from . import nav as N
from . import routines as R
from . import storage
from . import theme as T
from .ui_common import Segmented, key_label, button, card, faint, icon_button, legend, muted, style_plot

MAX_ONBOARD = 128


def describe(v: float, w: float) -> str:
    if abs(v) < 1e-3 and abs(w) < 1e-3:
        return "Pausa"
    parts = []
    if abs(v) >= 1e-3:
        parts.append(("Adelante" if v > 0 else "Atrás") + f" {abs(v) * 100:.0f}%")
    if abs(w) >= 1e-3:
        parts.append(("gira izq." if w > 0 else "gira der.") + f" {abs(w) * 100:.0f}%")
    s = ", ".join(parts)
    return s[0].upper() + s[1:]


def fmt_dur(s: float) -> str:
    m, sec = divmod(s, 60)
    return f"{int(m)}:{sec:04.1f}" if m else f"{sec:.1f} s"


class RoutinesTab(QWidget):
    def __init__(self, ctx) -> None:
        super().__init__()
        self.ctx = ctx
        self.current: R.Routine | None = None
        self.dirty = False
        self._loading = False

        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        h.addWidget(split)

        # ---------------- biblioteca
        lib, ll = card("Rutinas guardadas")
        lib.setMinimumWidth(220)
        row = QHBoxLayout()
        self.rec_btn = button("Grabar nueva", "rec", f"Graba lo que hagas en modo manual ({key_label('Ctrl+R')})",
                              slot=lambda: self.ctx.toggle_record(), checkable=True, ico="rec")
        row.addWidget(self.rec_btn, 1)
        ll.addLayout(row)
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._on_select)
        self.list.itemDoubleClicked.connect(lambda *_: self.rename())
        ll.addWidget(self.list, 1)
        g = QGridLayout()
        g.setSpacing(6)
        g.addWidget(button("Renombrar", "ghost", slot=self.rename, ico="edit"), 0, 0)
        g.addWidget(button("Duplicar", "ghost", slot=self.duplicate, ico="copy"), 0, 1)
        g.addWidget(button("Importar", "ghost", "Copia un .json de rutina a la carpeta", slot=self.import_file,
                           ico="download"), 1, 0)
        g.addWidget(button("Eliminar", "ghost", slot=self.delete, ico="trash", ico_color="#f87171"), 1, 1)
        g.addWidget(button("Ruta desde mapa…", "ghost", "Crea una ruta con coordenadas de Google Maps o tramos "
                           "medidos con cinta, para «Seguir ruta + evasión»", slot=self.from_map, ico="map"), 2, 0, 1, 2)
        g.addWidget(button("Copiar y editar ruta…", "ghost", "Crea una copia de la rutina seleccionada como "
                           "tramos (distancia y giro) o coordenadas que puedes cambiar; la original no se toca",
                           slot=self.edit_copy, ico="edit"), 3, 0, 1, 2)
        g.addWidget(button("Doble cambio de carril…", "ghost", "Crea la maniobra de doble cambio de carril "
                           "(ISO 3888-1 a escala) como ruta para «Seguir ruta»", slot=self.lane_change,
                           ico="route"), 4, 0, 1, 2)
        g.addWidget(button("Abrir carpeta", "ghost", slot=self.open_folder, ico="folder"), 5, 0, 1, 2)
        ll.addLayout(g)
        self.folder_lbl = faint("")
        ll.addWidget(self.folder_lbl)
        split.addWidget(lib)

        # ---------------- detalle
        det = QWidget()
        dv = QVBoxLayout(det)
        dv.setContentsMargins(12, 0, 0, 0)
        dv.setSpacing(12)

        head, hl = card()
        r1 = QHBoxLayout()
        self.title = QLabel("Selecciona o graba una rutina", objectName="h2")
        r1.addWidget(self.title, 1)
        self.meta = muted("", wrap=False)
        r1.addWidget(self.meta)
        hl.addLayout(r1)
        self.notes = QLineEdit()
        self.notes.setPlaceholderText("Notas (ej. pista del examen, empezar pegado a la pared izquierda)")
        self.notes.textEdited.connect(self._mark_dirty)
        hl.addWidget(self.notes)
        dv.addWidget(head)

        mid = QSplitter(Qt.Horizontal)
        mid.setChildrenCollapsible(False)
        # tabla de segmentos
        tc, tl = card("Segmentos")
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["v (avance)", "w (giro)", "Duración [s]", "Qué hace"])
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        for c in range(3):
            self.table.horizontalHeader().setSectionResizeMode(c, QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.itemChanged.connect(self._on_cell)
        tl.addWidget(self.table, 1)
        tb = QHBoxLayout()
        tb.setSpacing(6)
        tb.addWidget(button("Agregar", "", "Agrega un segmento después del seleccionado", slot=self.add_row,
                            ico="plus"))
        tb.addWidget(button("Quitar", "", slot=self.remove_rows, ico="minus"))
        tb.addWidget(button("", "", "Subir", slot=lambda: self.move_row(-1), ico="up"))
        tb.addWidget(button("", "", "Bajar", slot=lambda: self.move_row(1), ico="down"))
        tb.addStretch(1)
        self.save_btn = button("Guardar cambios", "primary", slot=self.save_current)
        self.save_btn.setEnabled(False)
        tb.addWidget(self.save_btn)
        tl.addLayout(tb)
        tl.addWidget(faint("v y w van de −1 a 1 (fracción de la velocidad máxima). w > 0 gira a la izquierda."))
        mid.addWidget(tc)

        # vista previa
        pc, pl = card("Vista previa del recorrido")
        self.pw = pg.PlotWidget()
        self.pw.setBackground(T.BG_SURFACE)
        self.pp = self.pw.getPlotItem()
        style_plot(self.pp, "y [m]", "x [m]")
        self.pp.setAspectLocked(True)
        legend(self.pp)
        self.c_pred = self.pp.plot(name="Esperado (modelo)", pen=pg.mkPen(T.C_E, width=2))
        self.c_meas = self.pp.plot(name="Medido al grabar", pen=pg.mkPen(T.C_Y, width=1.5, style=Qt.DashLine))
        self.c_start = pg.ScatterPlotItem(size=10, brush=pg.mkBrush(T.OK), pen=None)
        self.c_end = pg.ScatterPlotItem(size=10, brush=pg.mkBrush(T.ERR), pen=None, symbol="s")
        self.pp.addItem(self.c_start)
        self.pp.addItem(self.c_end)
        pl.addWidget(self.pw, 1)
        self.pred_hint = faint("")
        pl.addWidget(self.pred_hint)
        mid.addWidget(pc)
        mid.setSizes([520, 420])
        dv.addWidget(mid, 1)

        # reproducción
        rc, rl = card("Reproducir")
        self.how = Segmented(["Por tiempo", "Seguir ruta + evasión"],
                             ["Repite los segmentos tal cual (lazo abierto)",
                              "Sigue la ruta por posición con la odometría y esquiva obstáculos"])
        self.how.changed.connect(self._how_changed)
        self.how.setMaximumWidth(330)
        self.how_hint = faint("Repite v, w y tiempos tal cual se grabaron.", wrap=True)
        hh = QHBoxLayout()
        hh.setSpacing(12)
        hh.addWidget(self.how)
        hh.addWidget(self.how_hint, 1)
        rl.addLayout(hh)
        o = QHBoxLayout()
        o.setSpacing(10)
        o.addWidget(QLabel("Velocidad", objectName="muted"))
        self.speed = QDoubleSpinBox()
        self.speed.setRange(0.25, 3.0)
        self.speed.setSingleStep(0.25)
        self.speed.setValue(1.0)
        self.speed.setSuffix(" ×")
        self.speed.setToolTip("Mismo recorrido, más rápido o más lento (escala v, w y tiempos)")
        self.speed.valueChanged.connect(self.update_preview)
        o.addWidget(self.speed)
        o.addWidget(QLabel("Repeticiones", objectName="muted"))
        self.loops = QSpinBox()
        self.loops.setRange(1, 99)
        self.loops.valueChanged.connect(self.update_preview)
        o.addWidget(self.loops)
        self.mirror = QCheckBox("Espejo")
        self.mirror.setToolTip("Invierte los giros (lo que era a la izquierda va a la derecha)")
        self.mirror.toggled.connect(self.update_preview)
        o.addWidget(self.mirror)
        self.reverse = QCheckBox("De regreso")
        self.reverse.setToolTip("Recorre la ruta al revés, en marcha atrás, para volver al inicio")
        self.reverse.toggled.connect(self.update_preview)
        o.addWidget(self.reverse)
        self.show_on_map = QCheckBox("Mostrar en el mapa")
        self.show_on_map.setChecked(True)
        self.show_on_map.toggled.connect(self.update_preview)
        self.safe = QCheckBox("Esperar si hay obstáculo")
        self.safe.setChecked(True)
        self.safe.setToolTip("Si un sensor frontal marca menos que «Frenar a», la rutina se detiene y "
                             "sigue cuando se libera el paso. Útil porque los obstáculos de la pista cambian.")
        o.addStretch(1)
        rl.addLayout(o)
        o2 = QHBoxLayout()
        o2.setSpacing(14)
        o2.addWidget(self.show_on_map)
        o2.addWidget(self.safe)
        self.avoid = QCheckBox("Esquivar obstáculos")
        self.avoid.setChecked(QSettings("Beatrix", "ControlLink").value("follow_avoid", "false") == "true")
        self.avoid.setToolTip("Seguir ruta: rodear lo que vean los ultrasónicos. Apagado, ignora los "
                              "sensores y solo sigue la línea (con «Esperar si hay obstáculo» se detiene "
                              "si algo se queda enfrente). Apágalo si los sensores marcan cosas que no hay.")
        self.avoid.toggled.connect(lambda on: QSettings("Beatrix", "ControlLink").setValue(
            "follow_avoid", "true" if on else "false"))
        o2.addWidget(self.avoid)
        self.onboard_chk = QCheckBox("Correr en la STM32")
        self.onboard_chk.setChecked(QSettings("Beatrix", "ControlLink").value("follow_onboard", "true") == "true")
        self.onboard_chk.setToolTip("Seguir ruta: la ruta se sube a la STM32 y ella la recorre sola, con su "
                                    "odometría. Si se cae el Bluetooth sigue hasta el final de la vuelta. "
                                    "Apagado, la sigue la PC por Bluetooth (se detiene si se pierde la señal).")
        self.onboard_chk.toggled.connect(lambda on: QSettings("Beatrix", "ControlLink").setValue(
            "follow_onboard", "true" if on else "false"))
        o2.addWidget(self.onboard_chk)
        o2.addStretch(1)
        rl.addLayout(o2)

        p = QHBoxLayout()
        p.setSpacing(6)
        self.play_btn = button("Reproducir", "play",
                               "La GUI manda los comandos por Bluetooth con el tiempo de cada segmento (F5)",
                               slot=self.play, ico="play")
        p.addWidget(self.play_btn)
        self.stop_btn = button("Detener", "danger", slot=lambda: self.ctx.stop_playback(user=True), ico="stop")
        p.addWidget(self.stop_btn)
        p.addSpacing(10)
        self.upload_btn = button("Subir", "", "Guarda la rutina en la STM32 (Q,C + Q,A…). Con «Seguir ruta + evasión» usa «Correr en STM32»",
                                 slot=self.upload, ico="upload")
        p.addWidget(self.upload_btn)
        p.addWidget(button("Correr en STM32", "", "La STM32 corre la rutina sola, sin depender del Bluetooth",
                           slot=self.run_onboard, ico="cpu"))
        p.addStretch(1)
        p.addWidget(icon_button("code", "Exportar como .h (arreglo de C para dejarla fija en el firmware)",
                                self.export_c))
        p.addWidget(icon_button("file", "Exportar el .json de la rutina", self.export_json))
        rl.addLayout(p)
        pr = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        pr.addWidget(self.progress, 1)
        self.prog_lbl = muted("Listo.", wrap=False)
        self.prog_lbl.setMinimumWidth(200)
        pr.addWidget(self.prog_lbl)
        rl.addLayout(pr)
        dv.addWidget(rc)
        split.addWidget(det)
        split.setSizes([280, 1000])

        self.refresh_list()

    # ------------------------------------------------ biblioteca
    def refresh_list(self, select_file: str | None = None) -> None:
        folder = storage.routines_dir()
        self.folder_lbl.setText(folder)
        keep = select_file or (self.current.file if self.current else None)
        self.items = R.list_folder(folder)
        self.list.blockSignals(True)
        self.list.clear()
        sel = -1
        for i, r in enumerate(self.items):
            it = QListWidgetItem(f"{r.name}\n{len(r.segments)} seg · {fmt_dur(r.duration)}"
                                 + (" · ruta medida" if r.path else ""))
            it.setToolTip(f"{os.path.basename(r.file)}\nGrabada: {r.created}\n{r.notes}")
            self.list.addItem(it)
            if keep and os.path.normcase(r.file) == os.path.normcase(keep):
                sel = i
        self.list.blockSignals(False)
        if self.items:
            self.list.setCurrentRow(sel if sel >= 0 else 0)
            self._on_select(self.list.currentRow())
        else:
            self.current = None
            self._show(None)

    def _on_select(self, row: int) -> None:
        if self.dirty and self.current and not self._confirm_discard():
            return
        self.current = self.items[row] if 0 <= row < len(self.items) else None
        self._show(self.current)

    def _confirm_discard(self) -> bool:
        r = QMessageBox.question(self, "Cambios sin guardar",
                                 f"La rutina «{self.current.name}» tiene cambios sin guardar. ¿Guardarlos?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            self.save_current()
        return r != QMessageBox.Cancel

    def _show(self, r: R.Routine | None) -> None:
        self._loading = True
        self.table.setRowCount(0)
        if r is None:
            self.title.setText("Selecciona o graba una rutina")
            self.meta.setText("")
            self.notes.setText("")
        else:
            self.title.setText(r.name)
            self.meta.setText(f"{len(r.segments)} segmentos · {fmt_dur(r.duration)} · {r.created}")
            self.notes.setText(r.notes)
            for s in r.segments:
                self._append_row(s)
            if is_map_route(r):
                # sus segmentos son solo una aproximación: por tiempo nunca da las vueltas
                self._how_changed(1)
        self._loading = False
        self.dirty = False
        self.save_btn.setEnabled(False)
        self.update_preview()

    def _append_row(self, s: R.Segment, at: int | None = None) -> None:
        row = self.table.rowCount() if at is None else at
        self.table.insertRow(row)
        for c, val in enumerate((s.v, s.w, s.dt)):
            it = QTableWidgetItem(f"{val:.3f}" if c < 2 else f"{val:.2f}")
            it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, c, it)
        d = QTableWidgetItem(describe(s.v, s.w))
        d.setFlags(d.flags() & ~Qt.ItemIsEditable)
        d.setForeground(pg.mkColor(T.H_TEXT_2))
        self.table.setItem(row, 3, d)

    def segments(self) -> list[R.Segment]:
        out = []
        for r in range(self.table.rowCount()):
            try:
                v = float(self.table.item(r, 0).text())
                w = float(self.table.item(r, 1).text())
                dt = float(self.table.item(r, 2).text())
            except (ValueError, AttributeError):
                continue
            out.append(R.Segment(max(-1, min(1, v)), max(-1, min(1, w)), max(0.0, dt)))
        return out

    def options(self) -> R.PlayOptions:
        return R.PlayOptions(self.speed.value(), self.loops.value(), self.mirror.isChecked(),
                             self.reverse.isChecked())

    def _on_cell(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        if item.column() < 3:
            try:
                val = float(item.text().replace(",", "."))
                lim = (-1, 1) if item.column() < 2 else (0, 3600)
                val = max(lim[0], min(lim[1], val))
                self._loading = True
                item.setText(f"{val:.3f}" if item.column() < 2 else f"{val:.2f}")
                r = item.row()
                v = float(self.table.item(r, 0).text())
                w = float(self.table.item(r, 1).text())
                self.table.item(r, 3).setText(describe(v, w))
                self._loading = False
            except (ValueError, AttributeError):
                self._loading = False
        self._mark_dirty()

    def _mark_dirty(self, *_) -> None:
        if self.current is None or self._loading:
            return
        self.dirty = True
        self.save_btn.setEnabled(True)
        self.update_preview()

    # ------------------------------------------------ edición
    def add_row(self) -> None:
        if self.current is None:
            self.current = R.Routine(name="Rutina nueva")
            self.title.setText(self.current.name)
        sel = self.table.currentRow()
        self._loading = True
        self._append_row(R.Segment(0.5, 0.0, 1.0), sel + 1 if sel >= 0 else None)
        self._loading = False
        self._mark_dirty()

    def remove_rows(self) -> None:
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)
        if rows:
            self._mark_dirty()

    def move_row(self, d: int) -> None:
        r = self.table.currentRow()
        n = r + d
        if r < 0 or not (0 <= n < self.table.rowCount()):
            return
        segs = self.segments()
        segs[r], segs[n] = segs[n], segs[r]
        self._loading = True
        self.table.setRowCount(0)
        for s in segs:
            self._append_row(s)
        self._loading = False
        self.table.selectRow(n)
        self._mark_dirty()

    def save_current(self) -> None:
        if self.current is None:
            return
        self.current.segments = self.segments()
        self.current.notes = self.notes.text()
        R.save(self.current, storage.routines_dir())
        self.dirty = False
        self.save_btn.setEnabled(False)
        self.ctx.log("sys", f"Rutina guardada: {self.current.file}")
        self.refresh_list(self.current.file)

    def from_map(self) -> None:
        dlg = MapRouteDialog(self, self.ctx.geom)
        if dlg.exec() and dlg.route is not None:
            r = dlg.route
            r.name = dlg.name.text().strip() or "Pista"
            r.created = time.strftime("%Y-%m-%d %H:%M:%S")
            self.add_recorded(r)
            self._how_changed(1)                 # estas rutas se siguen con «Seguir ruta + evasión»
            self.ctx.log("sys", f"Ruta «{r.name}» creada desde el mapa: {r.notes}")

    def lane_change(self, params=None, name: str | None = None) -> None:
        dlg = LaneChangeDialog(self, self.ctx, params, name)
        if dlg.exec() and dlg.route is not None:
            r = dlg.route
            r.created = time.strftime("%Y-%m-%d %H:%M:%S")
            self.add_recorded(r)
            self._how_changed(1)                 # se sigue con «Seguir ruta», no por tiempo
            self.ctx.log("sys", f"Rutina «{r.name}» creada: {r.notes}")

    def edit_copy(self) -> None:
        """Copia editable: las rutas del mapa vuelven a abrir lo que se escribió; las grabadas (o
        las de solo segmentos) se convierten en tramos rectos con sus esquinas."""
        from . import maproute as MR
        cur = self.current
        if not cur:
            QMessageBox.information(self, "Copiar y editar", "Primero selecciona una rutina.")
            return
        src = dict(cur.source) if cur.source else {}
        if src.get("mode") == "dlc":
            from .lanechange import DLCParams
            self.lane_change(DLCParams.from_dict(src), f"{cur.name} (copia)")
            return
        if not src:
            if cur.path:
                pts = N.path_from_pose_log(cur.path)
            else:
                g = self.ctx.geom
                xs, ys = R.predict_path(self.segments(), g.v_max, g.w_max)
                pts = list(zip(xs, ys))
            corners = MR.simplify(pts, 0.05 if is_map_route(cur) else 0.15)
            if len(corners) < 2 or sum(math.hypot(b[0] - a[0], b[1] - a[1])
                                       for a, b in zip(corners, corners[1:])) < 0.05:
                QMessageBox.information(self, "Copiar y editar", "Esta rutina no recorre nada que se pueda editar.")
                return
            src = self._coords_source(cur, corners)
            if src is None:
                return
        dlg = MapRouteDialog(self, self.ctx.geom, source=src, name=f"{cur.name} (copia)",
                             title=f"Copiar y editar «{cur.name}»")
        if dlg.exec() and dlg.route is not None:
            r = dlg.route
            r.name = dlg.name.text().strip() or f"{cur.name} (copia)"
            r.created = time.strftime("%Y-%m-%d %H:%M:%S")
            r.speed_pct = cur.speed_pct
            self.add_recorded(r)
            self._how_changed(1)
            self.ctx.log("sys", f"Copia «{r.name}» creada a partir de «{cur.name}»: {r.notes}")

    def _coords_source(self, cur: R.Routine, corners) -> dict | None:
        """Rutas sin lo escrito guardado (las viejas o las grabadas): se vuelven coordenadas de
        Google Maps. Falta saber dónde está la salida y, si no viene en las notas, hacia dónde mira."""
        from . import maproute as MR
        st = QSettings("Beatrix", "ControlLink")
        txt, ok = QInputDialog.getText(
            self, "Copiar y editar",
            f"«{cur.name}» no guardó sus coordenadas. Pega la salida (X) como la copia Google Maps\n"
            "(vista satélite → clic derecho en el punto → clic en los números):",
            text=str(st.value("map_start", "")))
        if not ok:
            return None
        try:
            (lat0, lon0), = MR.parse_lines(txt)
            if not (-90 <= lat0 <= 90 and -180 <= lon0 <= 180):
                raise ValueError
        except ValueError:
            QMessageBox.warning(self, "Copiar y editar", "Eso no parece una coordenada: «lat, lon», p. ej. 25.6509239, -100.2889544.")
            return None
        st.setValue("map_start", f"{lat0:.7f}, {lon0:.7f}")
        head = MR.heading_from_notes(cur.notes)
        if head is None:
            head, ok = QInputDialog.getDouble(self, "Copiar y editar",
                                              "¿Hacia dónde mira el robot al arrancar? (° desde el norte, horario: "
                                              "0 norte, 90 este, 180 sur, 270 oeste)", 0.0, 0.0, 359.9, 1)
            if not ok:
                return None
        pts = list(corners)
        closed = len(pts) > 2 and math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]) < 0.3
        if closed:
            pts = pts[:-1]                      # «Cerrar la vuelta» agrega el regreso
        straight = abs(math.atan2(pts[1][1], pts[1][0])) < math.radians(1)
        return {"mode": 0, "text": MR.coords_text(MR.to_coordinates(pts, lat0, lon0, head)),
                "head_mode": 0 if straight else 1, "head": round(head % 360, 1), "close_loop": closed}

    def add_recorded(self, r: R.Routine) -> None:
        R.save(r, storage.routines_dir())
        self.dirty = False
        self.refresh_list(r.file)

    def rename(self) -> None:
        if not self.current:
            return
        name, ok = QInputDialog.getText(self, "Renombrar", "Nombre:", text=self.current.name)
        if ok and name.strip():
            old = self.current.file
            self.current.name = name.strip()
            self.current.file = ""
            self.current.segments = self.segments()
            R.save(self.current, storage.routines_dir())
            if old and os.path.exists(old) and os.path.normcase(old) != os.path.normcase(self.current.file):
                os.remove(old)
            self.refresh_list(self.current.file)

    def duplicate(self) -> None:
        if not self.current:
            return
        r = R.Routine(name=self.current.name + " (copia)", segments=self.segments(),
                      notes=self.notes.text(), speed_pct=self.current.speed_pct,
                      path=self.current.path, encoders=self.current.encoders)
        R.save(r, storage.routines_dir())
        self.refresh_list(r.file)

    def delete(self) -> None:
        if not self.current:
            return
        if QMessageBox.question(self, "Eliminar rutina",
                                f"¿Eliminar «{self.current.name}»? No se puede deshacer.") != QMessageBox.Yes:
            return
        if self.current.file and os.path.exists(self.current.file):
            os.remove(self.current.file)
        self.current = None
        self.dirty = False
        self.refresh_list()

    def import_file(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Importar rutinas", "", "Rutinas (*.json)")
        last = None
        for p in paths:
            try:
                r = R.load(p)
            except Exception as exc:  # noqa: BLE001
                QMessageBox.warning(self, "Importar", f"{os.path.basename(p)}: {exc}")
                continue
            dst = os.path.join(storage.routines_dir(), os.path.basename(p))
            if os.path.normcase(os.path.abspath(p)) != os.path.normcase(os.path.abspath(dst)):
                if os.path.exists(dst):
                    r.file = ""
                    R.save(r, storage.routines_dir())
                    dst = r.file
                else:
                    shutil.copyfile(p, dst)
            last = dst
        if last:
            self.refresh_list(last)

    def open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(storage.routines_dir()))

    def export_c(self) -> None:
        if not self.current:
            return
        segs, clipped = R.apply_options(self.segments(), self.options())
        path, _ = QFileDialog.getSaveFileName(self, "Exportar a C", f"routine_{R.slug(self.current.name).lower()}.h",
                                              "Cabecera C (*.h)")
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(R.export_c(self.current, segs))
            self.ctx.log("sys", f"Exportado {path}" + (" (se recortaron velocidades > 1)" if clipped else ""))

    def export_json(self) -> None:
        if not self.current:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Exportar rutina", R.slug(self.current.name) + ".json",
                                              "Rutina (*.json)")
        if path:
            r = R.Routine(**{**self.current.__dict__, "segments": self.segments(), "file": ""})
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(R.dumps(r))

    # ------------------------------------------------ vista previa
    def update_preview(self, *_) -> None:
        segs = self.segments() if self.current else []
        if not segs:
            for c in (self.c_pred, self.c_meas):
                c.setData([], [])
            self.c_start.setData([], [])
            self.c_end.setData([], [])
            self.pred_hint.setText("")
            self.ctx.robot_tab.set_overlay(None, None)
            return
        if is_map_route(self.current):
            # la ruta del mapa es la que se sigue; los segmentos son solo una aproximación por
            # tiempo, calculada con el v_max/ω_max de cuando se creó, y confunden en la vista
            pts = N.path_from_pose_log(self.current.path)
            if self.mirror.isChecked():
                pts = [(x, -y) for x, y in pts]
            if self.reverse.isChecked():
                ex, ey = pts[-1]
                pts = [(-(x - ex), -(y - ey)) for x, y in reversed(pts)]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            self.c_pred.setData([], [])
            self.c_meas.setData(xs, ys)
            self.c_start.setData([xs[0]], [ys[0]])
            self.c_end.setData([xs[-1]], [ys[-1]])
            length = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))
            self.pred_hint.setText(f"Ruta del mapa ({length:.1f} m): es la que sigue «Seguir ruta + evasión». "
                                   "Por tiempo no sirve para estas rutas.")
            self.ctx.robot_tab.set_overlay(xs if self.show_on_map.isChecked() else None,
                                           ys if self.show_on_map.isChecked() else None)
            return
        segs2, clipped = R.apply_options(segs, self.options())
        g = self.ctx.geom
        xs, ys = R.predict_path(segs2, g.v_max, g.w_max)
        self.c_pred.setData(xs, ys)
        self.c_start.setData([xs[0]], [ys[0]])
        self.c_end.setData([xs[-1]], [ys[-1]])
        if self.current.path and not (self.mirror.isChecked() or self.reverse.isChecked()):
            p = self.current.path
            x0, y0 = p[0][1], p[0][2]
            th0 = p[0][3]
            c, s = math.cos(-th0), math.sin(-th0)
            self.c_meas.setData([c * (q[1] - x0) - s * (q[2] - y0) for q in p],
                                [s * (q[1] - x0) + c * (q[2] - y0) for q in p])
        else:
            self.c_meas.setData([], [])
        total = sum(s.dt for s in segs2)
        txt = (f"Modelo uniciclo con v_max = {g.v_max:.2f} m/s y ω_max = {g.w_max:.1f} rad/s "
               f"(Parámetros → Robot). Duración: {fmt_dur(total)}.")
        if clipped:
            txt += " ⚠ A esa velocidad algunos segmentos pasan de 1 y se recortan: el recorrido cambia."
        self.pred_hint.setText(txt)
        if self.show_on_map.isChecked():
            self.ctx.robot_tab.set_overlay(xs, ys)
        else:
            self.ctx.robot_tab.set_overlay(None, None)

    # ------------------------------------------------ seguir ruta + evasión
    def follow_mode(self) -> bool:
        return self.how.btns[1].isChecked()

    def _how_changed(self, i: int) -> None:
        self.how.set(i)
        if i == 1:
            self.how_hint.setText("Sigue la ruta por posición (necesita telemetría con encoders) y, si algo "
                                  "estorba, lo rodea y regresa a la ruta. Repeticiones no aplica.")
        else:
            self.how_hint.setText("Repite v, w y tiempos tal cual se grabaron.")
        self.avoid.setEnabled(i == 1)
        self.onboard_chk.setEnabled(i == 1)
        self.loops.setEnabled(i == 0)
        # "Correr en STM32" sube la ruta y la arranca en un paso; "Subir" solo aplica a la rutina por tiempo
        self.upload_btn.setEnabled(i == 0)

    def route_points(self) -> list[tuple[float, float]] | None:
        """Ruta a seguir (m, marco del inicio). Usa la ruta medida al grabar si existe."""
        if not self.current:
            return None
        segs = self.segments()
        pts: list[tuple[float, float]] = []
        meas = N.path_from_pose_log(self.current.path) if self.current.path else []
        # se usa la ruta medida si recorre algo (una vuelta cerrada termina donde empezó)
        plen = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(meas, meas[1:]))
        if len(meas) >= 2 and plen > 0.05 and not self.dirty:
            pts = meas
            if self.mirror.isChecked():
                pts = [(x, -y) for x, y in pts]
        elif segs:
            g = self.ctx.geom
            segs2, _ = R.apply_options(segs, R.PlayOptions(1.0, 1, self.mirror.isChecked(), False))
            xs, ys = R.predict_path(segs2, g.v_max, g.w_max)
            pts = list(zip(xs, ys))
        if self.reverse.isChecked() and pts:
            # de regreso: misma ruta al revés, vista desde el punto final mirando hacia atrás
            ex, ey = pts[-1]
            pts = [(-(x - ex), -(y - ey)) for x, y in reversed(pts)]
        return pts or None

    def cruise_speed(self) -> float:
        vs = sorted(abs(s.v) for s in self.segments() if abs(s.v) > 1e-3)
        base = vs[len(vs) // 2] if vs else 0.5
        return max(0.15, min(1.0, base * self.speed.value()))

    # ------------------------------------------------ reproducción
    def _ready_segments(self) -> list[R.Segment] | None:
        if not self.current:
            QMessageBox.information(self, "Rutinas", "Primero selecciona una rutina.")
            return None
        segs, _ = R.apply_options(self.segments(), self.options())
        if not segs:
            QMessageBox.information(self, "Rutinas", "La rutina no tiene segmentos.")
            return None
        return segs

    def _map_by_time_ok(self) -> bool:
        if not (self.current and is_map_route(self.current)) or self.follow_mode():
            return True
        r = QMessageBox.question(
            self, "Ruta del mapa",
            "Esta ruta no se grabó manejando (viene del mapa o es el doble carril). «Por tiempo» solo "
            "repite avanzar y girar a ciegas, con tiempos "
            "calculados: el carro no sabe dónde está y casi nunca da las vueltas donde van.\n\n"
            "¿Cambiar a «Seguir ruta + evasión»?",
            QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes)
        if r == QMessageBox.Yes:
            self._how_changed(1)
        return r != QMessageBox.Cancel

    def play(self) -> None:
        if not self._map_by_time_ok():
            return
        if self.follow_mode():
            pts = self.route_points()
            if not pts:
                QMessageBox.information(self, "Rutinas", "Primero selecciona una rutina con movimiento.")
                return
            if self.onboard_chk.isChecked() and not self.ctx.is_demo():
                self.ctx.run_follow_onboard(pts, self.cruise_speed(), self.current.name)
            else:
                self.ctx.start_follow(pts, self.cruise_speed(), self.current.name)
            return
        segs = self._ready_segments()
        if segs:
            self.ctx.start_playback(segs, self.current.name)

    def upload(self) -> bool:
        segs = self._ready_segments()
        if not segs:
            return False
        base = R.apply_options(self.segments(), R.PlayOptions(self.speed.value(), 1,
                                                                self.mirror.isChecked(), self.reverse.isChecked()))[0]
        if len(base) > MAX_ONBOARD:
            QMessageBox.warning(self, "Subir a la STM32",
                                f"La rutina tiene {len(base)} segmentos y la STM32 guarda {MAX_ONBOARD}. "
                                "Quita segmentos o reprodúcela desde la PC.")
            return False
        self._uploaded_len = len(base)
        return self.ctx.upload_routine(base, self.current.name)

    def run_onboard(self) -> None:
        if not self._map_by_time_ok():
            return
        if self.follow_mode():
            pts = self.route_points()
            if not pts:
                QMessageBox.information(self, "Rutinas", "Primero selecciona una rutina con movimiento.")
                return
            self.ctx.run_follow_onboard(pts, self.cruise_speed(), self.current.name)
            return
        if not self.upload():
            return
        self.ctx.run_onboard(self.loops.value(), getattr(self, "_uploaded_len", 0))

    def set_progress(self, frac: float, text: str, row: int | None = None) -> None:
        self.progress.setValue(int(max(0.0, min(1.0, frac)) * 1000))
        self.prog_lbl.setText(text)
        if row is not None and 0 <= row < self.table.rowCount():
            self.table.selectRow(row)

    def set_recording(self, on: bool) -> None:
        from .icons import icon
        self.rec_btn.setText(" Detener grabación" if on else " Grabar nueva")
        self.rec_btn.setIcon(icon("stop" if on else "rec", T.BG_BASE if on else T.ERR))
        self.rec_btn.setChecked(on)



def is_map_route(r: R.Routine) -> bool:
    """Rutas hechas con «Ruta desde mapa»: traen la ruta pero no encoders grabados."""
    return bool(r.path) and not r.encoders and all(len(p) >= 4 and p[3] == 0.0 for p in r.path[:50])


class MapRouteDialog(QDialog):
    """«Ruta desde mapa»: coordenadas de Google Maps o tramos medidos → rutina para seguir."""

    EXAMPLE_COORDS = ("# EJEMPLO: borra y pega los tuyos. Salida (X) primero, luego cada punto en orden.\n"
                      "# Google Maps (vista satélite): clic derecho en el punto → clic en los números\n"
                      "25.650930, -100.288960\n25.650790, -100.289160\n25.651050, -100.289170\n")
    EXAMPLE_LEGS = ("# distancia en m, giro en grados después del tramo (+ izquierda, − derecha)\n"
                    "4.0, 90\n6.5, 90\n4.0, 90\n6.5, 0\n")

    def __init__(self, parent, geom, source: dict | None = None, name: str | None = None,
                 title: str = "Ruta desde mapa") -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(820, 560)
        self.geom = geom
        self.route: R.Routine | None = None
        root = QHBoxLayout(self)
        left = QVBoxLayout()
        self.mode = QComboBox()
        self.mode.addItems(["Coordenadas de Google Maps (lat, lon)", "Tramos medidos (m, giro °)"])
        self.mode.currentIndexChanged.connect(self._mode_changed)
        left.addWidget(self.mode)
        self.text = QPlainTextEdit()
        self.text.textChanged.connect(self._update)
        left.addWidget(self.text, 1)
        g = QGridLayout()
        self.head_mode = QComboBox()
        self.head_mode.addItems(["Mirando al primer punto", "Rumbo fijo (° desde el norte)"])
        self.head_mode.currentIndexChanged.connect(self._update)
        self.head = QDoubleSpinBox()
        self.head.setRange(0, 359.9)
        self.head.setSuffix(" °")
        self.head.valueChanged.connect(self._update)
        g.addWidget(QLabel("El robot arranca"), 0, 0)
        g.addWidget(self.head_mode, 0, 1)
        g.addWidget(self.head, 0, 2)
        self.close_loop = QCheckBox("Cerrar la vuelta (regresar a la salida)")
        self.close_loop.setChecked(True)
        self.close_loop.toggled.connect(self._update)
        g.addWidget(self.close_loop, 1, 0, 1, 3)
        self.name = QLineEdit("Pista")
        g.addWidget(QLabel("Nombre"), 2, 0)
        g.addWidget(self.name, 2, 1, 1, 2)
        left.addLayout(g)
        self.info = faint("")
        self.info.setWordWrap(True)
        left.addWidget(self.info)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Crear rutina")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        self.ok_btn = bb.button(QDialogButtonBox.Ok)
        left.addWidget(bb)
        root.addLayout(left, 1)
        self.plot = pg.PlotWidget()
        style_plot(self.plot.getPlotItem(), "y (m, izquierda)", "x (m, adelante)")
        self.plot.setAspectLocked(True)
        root.addWidget(self.plot, 1)
        if source:
            # editar una copia: lo que se escribió (o los tramos sacados de la ruta)
            self.mode.blockSignals(True)
            self.mode.setCurrentIndex(int(source.get("mode", 1)))
            self.mode.blockSignals(False)
            coords = self.mode.currentIndex() == 0
            for w in (self.head_mode, self.head, self.close_loop):
                w.setEnabled(coords)
            self.head_mode.setCurrentIndex(int(source.get("head_mode", 0)))
            self.head.setValue(float(source.get("head", 0.0)))
            self.close_loop.setChecked(bool(source.get("close_loop", True)))
            self.ok_btn.setText("Crear copia")
            if name:
                self.name.setText(name)
            self.text.setPlainText(str(source.get("text", "")))
        else:
            self._mode_changed(0)

    def _mode_changed(self, i: int) -> None:
        coords = i == 0
        self.text.setPlainText(self.EXAMPLE_COORDS if coords else self.EXAMPLE_LEGS)
        for w in (self.head_mode, self.head, self.close_loop):
            w.setEnabled(coords)
        self._update()

    def _update(self, *_a) -> None:
        import math as _m
        from . import maproute as MR
        self.plot.clear()
        self.route = None
        try:
            vals = MR.parse_lines(self.text.toPlainText())
            if self.mode.currentIndex() == 0:
                head = None if self.head_mode.currentIndex() == 0 else self.head.value()
                self.head.setEnabled(self.head_mode.currentIndex() == 1)
                mr = MR.from_coordinates(vals, head, self.close_loop.isChecked())
            else:
                mr = MR.from_legs(vals)
        except ValueError as exc:
            self.info.setText(f"⚠ {exc}")
            self.ok_btn.setEnabled(False)
            return
        xs = [p[0] for p in mr.points]
        ys = [p[1] for p in mr.points]
        self.plot.plot(xs, ys, pen=pg.mkPen(T.ACCENT, width=2), symbol="o", symbolSize=7,
                       symbolBrush=T.ACCENT)
        self.plot.plot([0], [0], pen=None, symbol="t1", symbolSize=14, symbolBrush="#4ade80")
        self.plot.plot([0, 0.6], [0, 0], pen=pg.mkPen("#4ade80", width=2))     # hacia dónde mira
        legs = " · ".join(f"{d:.2f} m" + (f" ↺{t:.0f}°" if t > 1 else (f" ↻{-t:.0f}°" if t < -1 else ""))
                          for d, t in mr.legs)
        head = "" if _m.isnan(mr.heading_deg) else f"Rumbo inicial {mr.heading_deg:.0f}° desde el norte. "
        self.info.setText(f"{head}{len(mr.legs)} tramos, {mr.length():.1f} m en total: {legs}. "
                          "El triángulo verde es la salida, mirando hacia +x.")
        self.route = MR.to_routine(self.name.text().strip() or "Pista", mr, self.geom.v_max, self.geom.w_max)
        self.route.source = {"mode": self.mode.currentIndex(), "text": self.text.toPlainText(),
                             "head_mode": self.head_mode.currentIndex(), "head": self.head.value(),
                             "close_loop": self.close_loop.isChecked()}
        self.ok_btn.setEnabled(True)


class LaneChangeDialog(QDialog):
    """Doble cambio de carril: tramos editables, vista previa y avisos con los datos del carro."""

    def __init__(self, parent, ctx, params=None, name: str | None = None) -> None:
        from .lanechange import DLCParams
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("Doble cambio de carril")
        self.resize(900, 520)
        self.route: R.Routine | None = None
        p = params or DLCParams()
        root = QHBoxLayout(self)
        left = QVBoxLayout()
        left.addWidget(muted("Recta → cambio al otro carril → recto → regreso → recta. Cada cambio es una "
                             "curva suave (media coseno). Por defecto: ISO 3888-1 a escala 1:10."))
        g = QGridLayout()
        self.spins = {}
        rows = [("entry", "Recta de entrada", p.entry, 0.0, 20.0, " m"),
                ("change", "Cambio de carril", p.change, 0.3, 20.0, " m"),
                ("lane", "Recto en el otro carril", p.lane, 0.0, 20.0, " m"),
                ("back", "Regreso al carril", p.back, 0.3, 20.0, " m"),
                ("exit", "Recta de salida", p.exit, 0.0, 20.0, " m"),
                ("offset", "Desplazamiento lateral", p.offset, 0.05, 3.0, " m")]
        for i, (k, lab, val, lo, hi, suf) in enumerate(rows):
            sp = QDoubleSpinBox()
            sp.setRange(lo, hi)
            sp.setDecimals(2)
            sp.setSingleStep(0.05 if k == "offset" else 0.25)
            sp.setSuffix(suf)
            sp.setValue(val)
            sp.valueChanged.connect(self._update)
            g.addWidget(QLabel(lab), i, 0)
            g.addWidget(sp, i, 1)
            self.spins[k] = sp
        self.side = QComboBox()
        self.side.addItems(["Primero a la izquierda", "Primero a la derecha"])
        self.side.setCurrentIndex(0 if p.left_first else 1)
        self.side.currentIndexChanged.connect(self._update)
        g.addWidget(QLabel("Lado"), len(rows), 0)
        g.addWidget(self.side, len(rows), 1)
        self.name = QLineEdit(name or "Doble carril")
        g.addWidget(QLabel("Nombre"), len(rows) + 1, 0)
        g.addWidget(self.name, len(rows) + 1, 1)
        left.addLayout(g)
        self.info = faint("")
        self.info.setWordWrap(True)
        left.addWidget(self.info)
        left.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Crear rutina")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        self.ok_btn = bb.button(QDialogButtonBox.Ok)
        left.addWidget(bb)
        root.addLayout(left, 1)
        self.plot = pg.PlotWidget()
        style_plot(self.plot.getPlotItem(), "y (m, izquierda)", "x (m, adelante)")
        self.plot.setAspectLocked(False)
        root.addWidget(self.plot, 2)
        self._update()

    def params(self):
        from .lanechange import DLCParams
        return DLCParams(**{k: sp.value() for k, sp in self.spins.items()},
                         left_first=self.side.currentIndex() == 0)

    def _update(self, *_a) -> None:
        from . import lanechange as LC
        self.plot.clear()
        self.route = None
        p = self.params()
        g = self.ctx.geom
        try:
            pts = LC.points(p)
        except ValueError as exc:
            self.info.setText(f"⚠ {exc}")
            self.ok_btn.setEnabled(False)
            return
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        side = 1.0 if p.left_first else -1.0
        half = max(0.12, min(0.3, p.offset * 0.6))        # medio carril, solo para dibujar
        x1, x2 = p.entry, p.entry + p.change
        x3, x4 = x2 + p.lane, x2 + p.lane + p.back
        for (a, b, y0) in ((0, x1, 0.0), (x2, x3, side * p.offset), (x4, p.total(), 0.0)):
            for yy in (y0 - half, y0 + half):
                self.plot.plot([a, b], [yy, yy], pen=pg.mkPen(T.MUTED, width=1, style=Qt.DashLine))
        self.plot.plot(xs, ys, pen=pg.mkPen(T.ACCENT, width=2.5))
        self.plot.plot([0], [0], pen=None, symbol="t1", symbolSize=14, symbolBrush="#4ade80")
        v_pct = self.ctx.speed.value() if hasattr(self.ctx, "speed") else 50
        v = v_pct / 100.0 * g.v_max
        ld = self.ctx.param("nav_ld", 0.7) if hasattr(self.ctx, "param") else 0.7
        warn = LC.check(p, v, g.w_max, ld)
        txt = (f"Total {p.total():.2f} m · curvatura máx. {LC.max_curvature(p):.2f} 1/m · pendiente máx. "
               f"{LC.max_slope_deg(p):.0f}° · a {v_pct} % ({v:.2f} m/s) tarda ~{p.total() / max(v, 1e-3):.0f} s "
               f"y pide hasta {v * LC.max_curvature(p):.2f} rad/s de giro (el carro da {g.w_max:.1f}).")
        if warn:
            txt += "\n⚠ " + "\n⚠ ".join(warn)
        self.info.setText(txt)
        self.route = LC.to_routine(self.name.text().strip() or "Doble carril", p, g.v_max, g.w_max,
                                   v=max(0.15, min(1.0, v_pct / 100.0)))
        self.ok_btn.setEnabled(True)

    def accept(self) -> None:
        self._update()
        if self.route is not None:
            self.route.name = self.name.text().strip() or "Doble carril"
        super().accept()
