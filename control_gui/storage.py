"""Dónde se guardan las cosas.

Por defecto todo vive en  Documentos/Beatrix/ :
    rutinas/      un .json por rutina grabada
    logs/         sesiones en CSV (si está activado)
    pines.json    mapa de pines de la pestaña "Pines"
    config.json   geometría del robot, parámetros del firmware y opciones
La carpeta se puede cambiar en Parámetros → Datos.
"""
from __future__ import annotations

import csv
import json
import os
import time

from PySide6.QtCore import QSettings, QStandardPaths

DEFAULT_PARAMS = [
    # firmware de Beatrix (Core/Src/main.c): lazo de velocidad de rueda en mm/s
    ["kp_l", 0.5806, "PI rueda izquierda: Kp (% de PWM por mm/s; SIMC sobre la planta identificada)"],
    ["ki_l", 1.7822, "PI rueda izquierda: Ki (% de PWM por mm)"],
    ["kp_r", 0.5309, "PI rueda derecha: Kp (% de PWM por mm/s; SIMC sobre la planta identificada)"],
    ["ki_r", 1.6930, "PI rueda derecha: Ki (% de PWM por mm)"],
    ["auto_max_s", 8, "Automático: se detiene solo tras estos segundos (0 = nunca)"],
    ["drive_pi", 0, "Manual/rutinas/evasión por velocidad con el PI (1) o PWM directo (0)"],
    ["vmax_mm", 600, "Con drive_pi = 1: velocidad de rueda para v = 1 (mm/s)"],
    ["enc_l_sign", -1, "Signo del encoder izquierdo (+1 / −1): al avanzar debe subir"],
    ["enc_r_sign", -1, "Signo del encoder derecho (+1 / −1)"],
    ["yaw_sign", 1, "Signo del giroscopio: girar a la izquierda debe subir el ángulo"],
    ["d_stop", 25, "Evasión: distancia para frenar y girar (cm)"],
    ["d_slow", 50, "Evasión: distancia para empezar a bajar velocidad (cm)"],
    ["v_evasion", 0.5, "Evasión: velocidad de crucero (0–1)"],
    ["r_safe", 1, "Rutina en la STM32: esperar si hay obstáculo enfrente (1 = sí, 0 = no)"],
    ["w_dz", 0.25, "Giro mínimo (0–1): cualquier giro pedido arranca aquí, porque con menos las ruedas traseras no dejan girar. 0 = apagado"],
    ["nav_ld", 0.7, "Seguir ruta: distancia (m) del punto al que apunta. Corto = zigzag; largo = corta las esquinas"],
    ["us_side_min", 15, "Ultrasónicos laterales: lecturas más cerca que esto (cm) son el propio robot y se ignoran"],
    ["pwm_ramp", 4, "Rampa del PWM (× 100 % por segundo; 4 = de 0 a tope en 0.25 s, 0 = sin rampa)"],
    # ir recto: lazo externo de rumbo con el yaw del IMU
    ["hh_on", 1, "Ir recto con el giroscopio cuando solo se avanza (1 = sí, 0 = no)"],
    ["hh_kp", 2.0, "Ir recto: rapidez de corrección del rumbo (1/s; ~ cruce del lazo)"],
    ["hh_ki", 1.0, "Ir recto: parte integral (1/s²); quita el error que deja una deriva constante"],
    ["hh_wg", 3.8, "Ir recto: giro real por unidad de w (rad/s), de la prueba fishhook"],
    # odometría (firmware)
    ["cpr_l", 493.87, "Encoder izq.: pulsos por vuelta de rueda contando un flanco de A"],
    ["cpr_r", 493.69, "Encoder der.: pulsos por vuelta de rueda contando un flanco de A"],
    ["wheel_mm", 102, "Diámetro de rueda (mm)"],
    ["track_mm", 197.1, "Distancia entre ruedas (mm), para la odometría sin IMU"],
    # brújula QMC5883P: los mag_* los llena «Calibrar brújula» (pestaña Robot)
    ["mag_k", 0.05, "Brújula: qué tan rápido corrige el yaw del giroscopio (1/s, 0 = no usarla)"],
    ["mag_ox", 0, "Brújula (calibración): centro del eje 1"],
    ["mag_oy", 0, "Brújula (calibración): centro del eje 2"],
    ["mag_rx", 0, "Brújula (calibración): radio del eje 1 (0 = sin calibrar)"],
    ["mag_ry", 0, "Brújula (calibración): radio del eje 2"],
    ["mag_axes", 0, "Brújula (calibración): ejes horizontales 0 = x,y · 1 = x,z · 2 = y,z"],
    ["mag_dir", 1, "Brújula (calibración): sentido respecto al giroscopio (+1 / −1)"],
]

# parámetros de la plantilla anterior (antes del firmware real) que ya no usa nadie
OLD_PARAMS = {"kp": 1.2, "ki": 2.5, "kd": 0.0, "ts_ms": 10}


# Ganancias del PI de rueda antes de pasarlas a % de PWM (estaban en cuentas, 999 = 100 %)
OLD_PI_COUNTS = {"kp_l": 0.2659, "ki_l": 1.4436, "kp_r": 0.3267, "ki_r": 1.4402}


def _migrate_pi(p: list) -> list:
    """kp/ki de rueda guardados en cuentas → % de PWM. Los defaults viejos pasan a los de SIMC."""
    if p[0] not in OLD_PI_COUNTS or (len(p) > 2 and "%" in str(p[2])):
        return p
    new = next(list(d) for d in DEFAULT_PARAMS if d[0] == p[0])
    if abs(float(p[1]) - OLD_PI_COUNTS[p[0]]) > 1e-9:
        new[1] = round(float(p[1]) * 100.0 / 999.0, 4)   # valor propio: mismo efecto, otra unidad
    return new


def migrate_params(saved: list) -> list:
    """Quita los de la plantilla vieja si no se tocaron y agrega los nuevos que falten."""
    out = [_migrate_pi(list(p)) for p in saved
           if not (p[0] in OLD_PARAMS and float(p[1]) == OLD_PARAMS[p[0]])]
    names = {p[0] for p in out}
    for p in DEFAULT_PARAMS:
        if p[0] not in names:
            out.append(list(p))
    order = {p[0]: i for i, p in enumerate(DEFAULT_PARAMS)}
    return sorted(out, key=lambda p: order.get(p[0], len(order)))


def default_data_dir() -> str:
    docs = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation) or os.path.expanduser("~")
    return os.path.join(docs, "Beatrix")


def data_dir() -> str:
    d = QSettings("Beatrix", "ControlLink").value("data_dir", "") or default_data_dir()
    os.makedirs(d, exist_ok=True)
    return d


def set_data_dir(path: str) -> None:
    QSettings("Beatrix", "ControlLink").setValue("data_dir", path)


def routines_dir() -> str:
    d = os.path.join(data_dir(), "rutinas")
    os.makedirs(d, exist_ok=True)
    return d


def logs_dir() -> str:
    d = os.path.join(data_dir(), "logs")
    os.makedirs(d, exist_ok=True)
    return d


def pins_path() -> str:
    return os.path.join(data_dir(), "pines.json")


def config_path() -> str:
    return os.path.join(data_dir(), "config.json")


def load_config() -> dict:
    try:
        with open(config_path(), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict) -> None:
    with open(config_path(), "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=1, ensure_ascii=False)


class SessionLogger:
    """Guarda la sesión en dos CSV: control (t,r,y,u) y telemetría."""

    def __init__(self) -> None:
        self.f_ctl = self.f_tel = None
        self.w_ctl = self.w_tel = None
        self.base = ""

    @property
    def active(self) -> bool:
        return self.f_ctl is not None

    def start(self) -> str:
        self.stop()
        self.base = os.path.join(logs_dir(), time.strftime("sesion_%Y%m%d_%H%M%S"))
        self.f_ctl = open(self.base + "_control.csv", "w", newline="")
        self.f_tel = open(self.base + "_telemetria.csv", "w", newline="")
        self.w_ctl = csv.writer(self.f_ctl)
        self.w_tel = csv.writer(self.f_tel)
        self.w_ctl.writerow(["t_s", "r", "y", "u"])
        self.w_tel.writerow(["t_s", "encL", "encR", "yaw_deg", "d1_cm", "d2_cm", "d3_cm", "d4_cm",
                             "x_m", "y_m", "th_rad"])
        return self.base

    def control(self, t, r, y, u) -> None:
        if self.w_ctl:
            for row in zip(t, r, y, u):
                self.w_ctl.writerow([f"{v:.6g}" for v in row])

    def telemetry(self, t, tel, pose) -> None:
        if self.w_tel:
            self.w_tel.writerow([f"{t:.4f}", tel.enc_l, tel.enc_r, tel.yaw_deg, *tel.dist,
                                 f"{pose[0]:.4f}", f"{pose[1]:.4f}", f"{pose[2]:.4f}"])

    def stop(self) -> None:
        for f in (self.f_ctl, self.f_tel):
            if f:
                f.close()
        self.f_ctl = self.f_tel = self.w_ctl = self.w_tel = None
