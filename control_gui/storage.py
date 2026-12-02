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
    ["kp", 1.2, "Ganancia proporcional"],
    ["ki", 2.5, "Ganancia integral"],
    ["kd", 0.0, "Ganancia derivativa"],
    ["ts_ms", 10, "Periodo de muestreo del lazo (ms)"],
    ["d_stop", 25, "Evasión: distancia para frenar y girar (cm)"],
    ["d_slow", 50, "Evasión: distancia para empezar a bajar velocidad (cm)"],
    ["v_evasion", 0.5, "Evasión: velocidad de crucero (0–1)"],
    ["r_safe", 1, "Rutina en la STM32: esperar si hay obstáculo enfrente (1 = sí, 0 = no)"],
]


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
