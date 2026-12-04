"""Doble cambio de carril (ISO 3888-1 escalado) como ruta para «Seguir ruta».

Tramos (en metros, x hacia adelante, y a la izquierda):
    entrada recta → cambio al otro carril → recto en el otro carril → regreso → salida recta

Cada cambio es una media coseno, y = ±W/2·(1 − cos(π·s/L)): empieza y termina sin pendiente,
así el seguidor no recibe esquinas. Las longitudes por defecto son las de ISO 3888-1
(15 / 30 / 25 / 25 / 15 m, desplazamiento 3.5 m) a escala 1:10 para un robot de ~30 cm.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from . import routines as R


@dataclass
class DLCParams:
    entry: float = 1.5        # m, recta de entrada
    change: float = 3.0       # m, cambio al otro carril
    lane: float = 2.5         # m, recto en el otro carril
    back: float = 2.5         # m, regreso al carril original
    exit: float = 1.5         # m, recta de salida
    offset: float = 0.35      # m, distancia entre los centros de los carriles
    left_first: bool = True

    def total(self) -> float:
        return self.entry + self.change + self.lane + self.back + self.exit

    @classmethod
    def from_dict(cls, d: dict) -> "DLCParams":
        keys = cls.__dataclass_fields__.keys()
        return cls(**{k: d[k] for k in keys if k in d})


def points(p: DLCParams, step: float = 0.02) -> list[tuple[float, float]]:
    """Ruta densa (cada `step` m en x)."""
    if min(p.entry, p.change, p.lane, p.back, p.exit) < 0 or p.change <= 0 or p.back <= 0:
        raise ValueError("los tramos de cambio deben ser mayores que 0 y ninguno negativo")
    side = 1.0 if p.left_first else -1.0
    x1 = p.entry
    x2 = x1 + p.change
    x3 = x2 + p.lane
    x4 = x3 + p.back
    x5 = x4 + p.exit

    def y_at(x: float) -> float:
        if x <= x1:
            return 0.0
        if x <= x2:
            return side * p.offset / 2 * (1 - math.cos(math.pi * (x - x1) / p.change))
        if x <= x3:
            return side * p.offset
        if x <= x4:
            return side * p.offset / 2 * (1 + math.cos(math.pi * (x - x3) / p.back))
        return 0.0

    n = max(2, int(math.ceil(x5 / step)) + 1)
    return [(x5 * i / (n - 1), y_at(x5 * i / (n - 1))) for i in range(n)]


def max_curvature(p: DLCParams) -> float:
    """1/m: el pico de la media coseno es (W/2)·(π/L)²."""
    return max(p.offset / 2 * (math.pi / L) ** 2 for L in (p.change, p.back))


def max_slope_deg(p: DLCParams) -> float:
    return math.degrees(math.atan(max(p.offset / 2 * math.pi / L for L in (p.change, p.back))))


def check(p: DLCParams, v_mps: float, w_max: float, lookahead: float) -> list[str]:
    """Avisos con lo que sabemos del carro (giro máximo medido y look-ahead del seguidor)."""
    out = []
    w_need = v_mps * max_curvature(p)
    if w_need > 0.6 * w_max:
        out.append(f"el cambio pide {w_need:.2f} rad/s de giro y el carro da {w_max:.1f} como máximo: "
                   "alarga los cambios o baja la velocidad")
    if min(p.change, p.back) < 2 * lookahead:
        out.append(f"un cambio de {min(p.change, p.back):.2f} m es corto para mirar {lookahead:.2f} m adelante "
                   "(nav_ld): el carro va a cortar la curva y no llegará a todo el desplazamiento")
    if p.offset < 0.15:
        out.append("con menos de 15 cm de desplazamiento el seguidor casi no gira (zona muerta de 3°)")
    return out


def to_routine(name: str, p: DLCParams, v_max: float, w_max: float, v: float = 0.5,
               dt: float = 0.2) -> R.Routine:
    """Rutina con la ruta (para «Seguir ruta») y segmentos por tiempo (v, w cada `dt` s)
    calculados con la curvatura, para «Por tiempo» y la vista previa."""
    pts = points(p)
    vel = max(v * v_max, 1e-3)
    path, t = [], 0.0
    for i, (x, y) in enumerate(pts):
        if i:
            t += math.hypot(x - pts[i - 1][0], y - pts[i - 1][1]) / vel
        path.append([round(t, 3), round(x, 4), round(y, 4), 0.0])
    # segmentos: rumbo a lo largo de la ruta → w = dθ/dt
    segs: list[R.Segment] = []
    head = [math.atan2(pts[i + 1][1] - pts[i][1], pts[i + 1][0] - pts[i][0]) for i in range(len(pts) - 1)]
    total_t, k = path[-1][0], 0
    tt = 0.0
    while tt < total_t - 1e-6:
        t1 = min(total_t, tt + dt)
        i0 = k
        while k < len(head) - 1 and path[k + 1][0] < t1:
            k += 1
        dth = head[k] - head[i0]
        w = (dth / max(t1 - tt, 1e-3)) / w_max
        segs.append(R.Segment(round(v, 4), round(max(-1.0, min(1.0, w)), 4), round(t1 - tt, 3)))
        tt = t1
    side = "izquierda" if p.left_first else "derecha"
    notes = (f"Doble cambio de carril (ISO 3888-1 a escala): {p.entry:g} m recto, cambio de {p.change:g} m "
             f"a la {side} ({p.offset * 100:.0f} cm), {p.lane:g} m en el otro carril, regreso en {p.back:g} m, "
             f"{p.exit:g} m de salida. Total {p.total():.1f} m.")
    src = {"mode": "dlc", **asdict(p)}
    return R.Routine(name=name, segments=segs, notes=notes, path=path, source=src)
