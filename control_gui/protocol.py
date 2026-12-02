"""Protocolo de texto entre la STM32 y la PC.

STM32 -> PC (una muestra por línea, terminada en '\\n'):
    r,y,u            -> 3 números: referencia, salida, entrada de control
    t,r,y,u          -> 4 números: tiempo del MCU + lo anterior
    r=1.0 y=0.8 u=2  -> pares clave=valor (o clave:valor) en cualquier orden
Separadores aceptados: coma, punto y coma, espacio o tabulador.
Cualquier línea que no se pueda interpretar se muestra en la consola (sirve para
mandar mensajes de depuración desde la STM32 sin romper las gráficas).

PC -> STM32 (una orden por línea, terminada en '\\n'):
    R,<valor>        nueva referencia (modo automático)
    M,<0|1>          modo: 0 = automático (lazo cerrado), 1 = manual
    D,<v>,<w>        manual: avance v y giro w, ambos en [-1, 1]
    S                paro inmediato (u = 0)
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

    kv = _KV_RE.findall(s)
    if kv:
        vals: dict[str, float] = {}
        for k, v in kv:
            key = _KEYS.get(k.lower())
            fv = _to_float(v)
            if key and fv is not None:
                vals[key] = fv
        if not any(k in vals for k in ("r", "y", "u")):
            return None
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


def cmd_mode(manual: bool) -> str:
    return f"M,{1 if manual else 0}\n"


def cmd_drive(v: float, w: float) -> str:
    v = max(-1.0, min(1.0, v))
    w = max(-1.0, min(1.0, w))
    return f"D,{_fmt(v)},{_fmt(w)}\n"


def cmd_stop() -> str:
    return "S\n"
