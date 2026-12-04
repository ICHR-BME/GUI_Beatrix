"""Protocolo de texto entre la STM32 y la PC.

STM32 -> PC (una muestra por línea, terminada en '\\n'):
    r,y,u            -> 3 números: referencia, salida, entrada de control
    t,r,y,u          -> 4 números: tiempo del MCU + lo anterior
    r=1.0 y=0.8 u=2  -> pares clave=valor (o clave:valor) en cualquier orden
Separadores aceptados: coma, punto y coma, espacio o tabulador.
Cualquier línea que no se pueda interpretar se muestra en la consola (sirve para
mandar mensajes de depuración desde la STM32 sin romper las gráficas).

Telemetría del robot (opcional, STM32 -> PC):
    TEL,t_ms,encL,encR,yaw_deg,d1,d2,d3,d4
        encL/encR: cuentas acumuladas de los encoders
        yaw_deg:   orientación del IMU en grados (nan si no hay IMU)
        d1..d4:    distancias de los 4 ultrasónicos en cm (nan si no hay)
    Se aceptan menos columnas; las que falten cuentan como nan.
Brújula / IMU (STM32 -> PC, 2 Hz):
    MAG,rumbo,|B|,estado,bias,incl   rumbo de la brújula ya alineado al yaw (°, nan si no
                                     está calibrada), |B| normalizado (~1 = bien; durante la
                                     calibración: muestras), estado (1 corrigiendo, 0 sin
                                     corregir, 2 calibrando, −1 sin brújula), bias del gyro
                                     (°/s) e inclinación (°)
    MAGCAL,1,ox,oy,rx,ry,ejes,dir,vueltas   calibración lista (o MAGCAL,0,motivo)

Eventos (STM32 -> PC):
    QS,<i>     la rutina guardada en la STM32 empezó el segmento i
    QE         la rutina guardada en la STM32 terminó
    WS,<i>,<e> siguiendo la ruta: va en el punto i, estado e (0 sigue, 1 gira, 2 rodea)
    WE,<r>     terminó la ruta: 1 = llegó, 0 = bloqueado o abortado
    INFO,...   respuesta a "?" (nombre, versión del firmware, etc.)

PC -> STM32 (una orden por línea, terminada en '\\n'):
    R,<valor>        nueva referencia (modo automático)
    M,<0|1|2>        modo: 0 = automático (lazo cerrado), 1 = manual, 2 = evasión
    D,<v>,<w>        manual: avance v y giro w, ambos en [-1, 1]
    S                paro inmediato (u = 0, aborta rutinas)
    K,<nombre>,<v>   cambia un parámetro (kp, ki, d_stop, ...)
    P,<señal>,<pin>  reasigna el pin de una señal GPIO (ej. P,US1_TRIG,PB3)
    Q,C              borra la rutina guardada en la STM32
    Q,A,<v>,<w>,<ms> agrega un segmento a esa rutina
    Q,R,<veces>      la ejecuta (la STM32 la corre sola, sin Bluetooth)
    Q,X              la aborta
    W,C              borra la ruta guardada en la STM32
    W,A,<x>,<y>      agrega un punto de la ruta en mm (x adelante, y izquierda, desde el inicio)
    W,R,<v>          sigue la ruta con evasión a velocidad v (0–1)
    W,X              aborta
    Z                pone en cero encoders / odometría
    ?                pide INFO
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

_NUM = r"(?:[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?|nan|NaN|NAN)"
_KV_RE = re.compile(r"([A-Za-z_]+)\s*[:=]\s*(" + _NUM + r")")
_SPLIT_RE = re.compile(r"[,;\s]+")

# Alias aceptados en el formato clave=valor
_KEYS = {
    "t": "t", "time": "t", "ms": "t_ms",
    "r": "r", "ref": "r", "sp": "r", "setpoint": "r",
    "y": "y", "out": "y", "pv": "y", "output": "y",
    "u": "u", "in": "u", "cv": "u", "input": "u", "pwm": "u",
}


@dataclass
class Sample:
    r: float
    y: float
    u: float
    t: float | None = None  # tiempo del MCU en segundos, si viene


def _to_float(tok: str) -> float | None:
    try:
        v = float(tok)
    except ValueError:
        return None
    return None if math.isinf(v) else v  # 'nan' = valor ausente


def parse_line(line: str, mcu_time_unit: str = "auto") -> Sample | None:
    """Convierte una línea en Sample o regresa None si no es una muestra.

    mcu_time_unit: 'auto' | 's' | 'ms'. En 'auto', un tiempo sin punto decimal se
    interpreta como milisegundos (lo típico con HAL_GetTick()).
    """
    s = line.strip().lstrip("$>#").strip()
    if not s:
        return None
    head = s[:4].upper()
    if head.startswith(("OK", "ERR", "INFO")):
        return None  # respuestas a comandos, no datos

    kv = _KV_RE.findall(s)
    if kv:
        vals: dict[str, float] = {}
        for k, v in kv:
            key = _KEYS.get(k.lower())
            fv = _to_float(v)
            if key and fv is not None:
                vals[key] = fv
        if sum(k in vals for k in ("r", "y", "u")) < 2:
            return None  # una sola variable suele ser un mensaje ("ref=2"), no una muestra
        t = vals.get("t")
        if "t_ms" in vals:
            t = vals["t_ms"] / 1000.0
        nan = float("nan")
        return Sample(vals.get("r", nan), vals.get("y", nan), vals.get("u", nan), t)

    toks = [x for x in _SPLIT_RE.split(s) if x]
    if len(toks) not in (3, 4):
        return None
    nums = [_to_float(x) for x in toks]
    if any(n is None for n in nums):
        return None
    if len(nums) == 3:
        return Sample(nums[0], nums[1], nums[2])
    t = nums[0]
    unit = mcu_time_unit
    if unit == "auto":
        unit = "s" if any(c in toks[0] for c in ".eE") else "ms"
    if unit == "ms":
        t = t / 1000.0
    return Sample(nums[1], nums[2], nums[3], t)


def _fmt(x: float) -> str:
    return f"{x:.4f}".rstrip("0").rstrip(".") if x != 0 else "0"


def cmd_reference(value: float) -> str:
    return f"R,{_fmt(value)}\n"


MODE_AUTO, MODE_MANUAL, MODE_AVOID = 0, 1, 2


def cmd_mode(mode: int | bool) -> str:
    return f"M,{int(mode)}\n"


def cmd_drive(v: float, w: float) -> str:
    v = max(-1.0, min(1.0, v))
    w = max(-1.0, min(1.0, w))
    return f"D,{_fmt(v)},{_fmt(w)}\n"


def cmd_stop() -> str:
    return "S\n"


def cmd_param(name: str, value: float) -> str:
    return f"K,{name},{_fmt(value)}\n"


def cmd_pin(signal: str, pin: str) -> str:
    return f"P,{signal},{pin}\n"


def cmd_routine_clear() -> str:
    return "Q,C\n"


def cmd_routine_add(v: float, w: float, ms: int) -> str:
    v = max(-1.0, min(1.0, v))
    w = max(-1.0, min(1.0, w))
    return f"Q,A,{_fmt(v)},{_fmt(w)},{int(round(ms))}\n"


def cmd_routine_run(loops: int = 1) -> str:
    return f"Q,R,{int(loops)}\n"


def cmd_routine_abort() -> str:
    return "Q,X\n"


def cmd_path_clear() -> str:
    return "W,C\n"


def cmd_path_add(x_m: float, y_m: float) -> str:
    return f"W,A,{int(round(x_m * 1000))},{int(round(y_m * 1000))}\n"


def path_checksum(points) -> int:
    """Σ x_mm + 3·y_mm, como la cuenta la STM32 al recibir W,A (para saber si llegaron todos)."""
    return sum(int(round(x * 1000)) + 3 * int(round(y * 1000)) for x, y in points)


def cmd_path_run(v: float, n: int | None = None, checksum: int | None = None) -> str:
    v = _fmt(max(0.05, min(1.0, v)))
    if n is None or checksum is None:
        return f"W,R,{v}\n"
    return f"W,R,{v},{int(n)},{int(checksum)}\n"


def cmd_path_abort() -> str:
    return "W,X\n"


def cmd_zero() -> str:
    return "Z\n"


def cmd_info() -> str:
    return "?\n"


# ------------------------------------------------------------ telemetría
@dataclass
class Telemetry:
    t: float | None          # s (del MCU)
    enc_l: float
    enc_r: float
    yaw_deg: float
    dist: tuple[float, float, float, float]  # cm


@dataclass
class LoopSample:
    """Lazo de cada rueda (línea C,…): setpoint, velocidad medida, PWM y giro."""
    t: float | None          # s (del MCU)
    r_l: float               # setpoint rueda izq. (mm/s)
    r_r: float
    y_l: float               # velocidad medida con los encoders (mm/s)
    y_r: float
    u_l: float               # PWM aplicado (%)
    u_r: float
    g: float                 # giro medido (°/s, + = izquierda): giroscopio, o encoders sin IMU
    g_ref: float             # giro pedido (°/s)


def parse_loop(line: str) -> LoopSample | None:
    s = line.strip()
    if len(s) < 3 or s[0] not in "Cc" or s[1] != ",":
        return None
    vals = [_to_float(x) for x in s[2:].split(",")]
    if len(vals) < 9 or any(v is None for v in vals[:9]):
        return None
    return LoopSample(vals[0] / 1000.0, *vals[1:9])


def parse_telemetry(line: str) -> Telemetry | None:
    s = line.strip()
    if not s[:3].upper() == "TEL":
        return None
    toks = [x for x in _SPLIT_RE.split(s)[1:] if x]
    vals = []
    for tok in toks[:8]:
        v = _to_float(tok)
        vals.append(float("nan") if v is None else v)
    if not vals:
        return None
    vals += [float("nan")] * (8 - len(vals))
    t = vals[0] / 1000.0 if math.isfinite(vals[0]) else None
    return Telemetry(t, vals[1], vals[2], vals[3], (vals[4], vals[5], vals[6], vals[7]))


def parse_event(line: str) -> tuple | None:
    """Eventos de la STM32: ('qstep', i), ('qend',), ('info', texto)."""
    s = line.strip()
    up = s.upper()
    if up.startswith("QS,"):
        try:
            return ("qstep", int(float(s[3:].split(",")[0])))
        except ValueError:
            return None
    if up == "QE" or up.startswith("QE,"):
        return ("qend",)
    if up.startswith("WS,"):
        try:
            parts = s[3:].split(",")
            return ("wstep", int(float(parts[0])), int(float(parts[1])) if len(parts) > 1 else 0)
        except ValueError:
            return None
    if up.startswith("ERR RUTA INCOMPLETA"):
        try:
            got, total = s.split()[-1].split("/")
            return ("wincomplete", int(got), int(total))
        except ValueError:
            return ("wincomplete", -1, -1)
    if up.startswith("WE"):
        try:
            return ("wend", int(float(s[3:].split(",")[0])) if len(s) > 3 else 1)
        except ValueError:
            return ("wend", 0)
    if up.startswith("INFO"):
        return ("info", s[5:].strip() if len(s) > 5 else "")
    if up[:4] == "IDX,":                                   # error de una prueba de identificación
        return ("ident", "IDX", [s[4:].strip()])
    if up[:4] in ("IDS,", "IDF,", "IDQ,", "IDH,", "IDB,", "IDE,"):
        parts = s.split(",")
        return ("ident", parts[0].strip().upper(), [p.strip() for p in parts[1:]])
    if up.startswith("MAGCAL,"):
        parts = s.split(",")
        if len(parts) >= 9 and parts[1].strip() == "1":
            try:
                v = [float(x) for x in parts[2:9]]
            except ValueError:
                return ("magcal", False, "respuesta ilegible")
            return ("magcal", True, {"mag_ox": v[0], "mag_oy": v[1], "mag_rx": v[2], "mag_ry": v[3],
                                     "mag_axes": int(v[4]), "mag_dir": int(v[5]), "turns": v[6]})
        return ("magcal", False, ",".join(parts[2:]).strip() or "falló")
    if up.startswith("MAG,"):
        v = [_to_float(x) for x in s.split(",")[1:6]]
        v = [float("nan") if x is None else x for x in v] + [float("nan")] * (5 - len(v))
        return ("mag", v[0], v[1], int(v[2]) if math.isfinite(v[2]) else -1, v[3], v[4])
    return None
