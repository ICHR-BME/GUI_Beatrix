"""Rutas a partir de un mapa (Google Maps) o de tramos medidos con cinta.

En vez de grabar manejando (la odometría se ensucia con el pasto y las juntas del piso), la
ruta se define a mano y el robot la sigue en lazo cerrado con «Seguir ruta + evasión».

Formatos aceptados (una línea por punto):

- Coordenadas, tal cual las copia Google Maps (clic derecho → copiar):
      25.6509239, -100.2889544
  La primera línea es la salida (X). Se convierten a metros con una proyección local
  (suficiente para pistas de cientos de metros).
- Tramos medidos:  ``distancia_m, giro_grados``  — avanza esa distancia y luego gira
  (+ izquierda, − derecha). Ej.: ``4.2, 90`` = 4.2 m y vuelta a la izquierda.

El marco del robot es el de siempre: arranca en (0, 0) mirando a +x, y positiva a la izquierda.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

from . import routines as R

EARTH_R = 6371008.8          # m
_NUM = r"[-+]?\d+(?:\.\d+)?"


@dataclass
class MapRoute:
    points: list[tuple[float, float]]          # m, marco del robot, incluye (0, 0)
    legs: list[tuple[float, float]]            # (distancia m, giro ° antes del tramo; + izq.)
    heading_deg: float                         # rumbo inicial (° desde el norte, horario); nan si no aplica

    def length(self) -> float:
        return sum(d for d, _ in self.legs)


def parse_lines(text: str) -> list[tuple[float, float]]:
    out = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        nums = re.findall(_NUM, line)
        if len(nums) < 2:
            raise ValueError(f"No entiendo esta línea: «{raw.strip()}» (se esperan dos números)")
        out.append((float(nums[0]), float(nums[1])))
    return out


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Rumbo de 1 a 2, grados desde el norte en sentido horario."""
    e, n = _en(lat1, lon1, lat2, lon2)
    return math.degrees(math.atan2(e, n)) % 360.0


def _en(lat0: float, lon0: float, lat: float, lon: float) -> tuple[float, float]:
    """Este y norte (m) de (lat, lon) respecto a (lat0, lon0)."""
    k = math.pi / 180.0 * EARTH_R
    return (lon - lon0) * k * math.cos(math.radians(lat0)), (lat - lat0) * k


def from_coordinates(coords: list[tuple[float, float]], heading_deg: float | None = None,
                     close_loop: bool = False) -> MapRoute:
    """coords: (lat, lon); la primera es la salida. heading_deg: hacia dónde mira el robot al
    arrancar (° desde el norte, horario); None = mirando al primer punto."""
    if len(coords) < 2:
        raise ValueError("Hacen falta al menos la salida y un punto.")
    for lat, lon in coords:
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError(f"{lat}, {lon} no parece una coordenada (latitud, longitud).")
    pts = list(coords)
    if close_loop and pts[-1] != pts[0]:
        pts.append(pts[0])
    lat0, lon0 = pts[0]
    if heading_deg is None:
        heading_deg = bearing_deg(lat0, lon0, *pts[1])
    psi = math.radians(heading_deg)
    xy = []
    for lat, lon in pts:
        e, n = _en(lat0, lon0, lat, lon)
        # x adelante (rumbo psi), y a la izquierda
        xy.append((e * math.sin(psi) + n * math.cos(psi), -e * math.cos(psi) + n * math.sin(psi)))
    return MapRoute(xy, _legs(xy), heading_deg)


def to_coordinates(points: list[tuple[float, float]], lat0: float, lon0: float,
                   heading_deg: float) -> list[tuple[float, float]]:
    """Inverso de from_coordinates: puntos del marco del robot → (lat, lon), con la salida en
    (lat0, lon0) y el robot mirando a heading_deg (° desde el norte, horario)."""
    psi = math.radians(heading_deg)
    k = math.pi / 180.0 * EARTH_R
    out = []
    for x, y in points:
        e = x * math.sin(psi) - y * math.cos(psi)
        n = x * math.cos(psi) + y * math.sin(psi)
        out.append((lat0 + n / k, lon0 + e / (k * math.cos(math.radians(lat0)))))
    return out


def coords_text(coords: list[tuple[float, float]]) -> str:
    lines = ["# lat, lon como en Google Maps. Salida (X) primero, luego cada punto en orden."]
    lines += [f"{lat:.7f}, {lon:.7f}" for lat, lon in coords]
    return "\n".join(lines) + "\n"


def heading_from_notes(notes: str) -> float | None:
    m = re.search(r"Rumbo inicial\s+(" + _NUM + r")\s*°", notes or "")
    return float(m.group(1)) if m else None


def from_legs(legs: list[tuple[float, float]]) -> MapRoute:
    """legs: (distancia m, giro ° DESPUÉS del tramo, + izquierda)."""
    if not legs:
        raise ValueError("Escribe al menos un tramo.")
    x = y = th = 0.0
    pts = [(0.0, 0.0)]
    for d, turn in legs:
        if d < 0:
            raise ValueError("Las distancias deben ser positivas (gira 180° para regresar).")
        x += d * math.cos(th)
        y += d * math.sin(th)
        pts.append((x, y))
        th += math.radians(turn)
    return MapRoute(pts, _legs(pts), float("nan"))


def _legs(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    legs = []
    prev = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        d = math.hypot(x1 - x0, y1 - y0)
        if d < 1e-6:
            continue
        a = math.atan2(y1 - y0, x1 - x0)
        turn = math.degrees(math.atan2(math.sin(a - prev), math.cos(a - prev)))
        legs.append((d, turn))
        prev = a
    return legs


def simplify(pts: list[tuple[float, float]], tol: float = 0.05) -> list[tuple[float, float]]:
    """Ramer–Douglas–Peucker: deja solo las esquinas (los puntos que se salen más de `tol` m
    de la recta entre sus vecinos)."""
    if len(pts) < 3:
        return list(pts)
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (x0, y0), (x1, y1) = pts[a], pts[b]
        L = math.hypot(x1 - x0, y1 - y0)
        best, bi = -1.0, -1
        for i in range(a + 1, b):
            x, y = pts[i]
            d = (abs((x1 - x0) * (y0 - y) - (x0 - x) * (y1 - y0)) / L) if L > 1e-9 else math.hypot(x - x0, y - y0)
            if d > best:
                best, bi = d, i
        if bi >= 0 and best > tol:
            keep[bi] = True
            stack += [(a, bi), (bi, b)]
    return [p for p, k in zip(pts, keep) if k]


def legs_text(mr_or_pts) -> str:
    """Texto «distancia, giro después» (lo que lee from_legs) que rehace la misma ruta."""
    legs = mr_or_pts.legs if isinstance(mr_or_pts, MapRoute) else _legs(list(mr_or_pts))
    lines = ["# distancia en m, giro en grados después del tramo (+ izquierda, − derecha)"]
    if legs and abs(legs[0][1]) > 0.05:
        lines.append(f"0, {legs[0][1]:.1f}        # gira antes de arrancar")
    for i, (d, _) in enumerate(legs):
        nxt = legs[i + 1][1] if i + 1 < len(legs) else 0.0
        lines.append(f"{d:.2f}, {nxt:.1f}")
    return "\n".join(lines) + "\n"


def densify(pts: list[tuple[float, float]], step: float = 0.10) -> list[tuple[float, float]]:
    out = [pts[0]]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        d = math.hypot(x1 - x0, y1 - y0)
        n = max(1, int(math.ceil(d / step)))
        for i in range(1, n + 1):
            out.append((x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n))
    return out


def to_routine(name: str, mr: MapRoute, v_max: float, w_max: float, notes: str = "",
               v: float = 0.5, w: float = 0.5) -> R.Routine:
    """Rutina con la ruta (para «Seguir ruta») y segmentos aproximados (girar en su lugar y
    avanzar) para «Por tiempo» y la vista previa."""
    segs = []
    for d, turn in mr.legs:
        if abs(turn) > 1:
            dt = abs(math.radians(turn)) / max(w * w_max, 1e-3)
            segs.append(R.Segment(0.0, math.copysign(w, turn), round(dt, 3)))
        segs.append(R.Segment(v, 0.0, round(d / max(v * v_max, 1e-3), 3)))
    dense = densify(mr.points)
    t, path = 0.0, []
    for i, (x, y) in enumerate(dense):
        if i:
            t += math.hypot(x - dense[i - 1][0], y - dense[i - 1][1]) / max(v * v_max, 1e-3)
        path.append([round(t, 3), round(x, 4), round(y, 4), 0.0])
    leg_txt = " → ".join(f"{d:.2f} m" + (f" (gira {t:+.0f}°)" if abs(t) > 1 else "") for d, t in mr.legs)
    head = "" if math.isnan(mr.heading_deg) else f"Rumbo inicial {mr.heading_deg:.0f}° desde el norte. "
    return R.Routine(name=name, segments=segs, notes=(notes + " " if notes else "") + head
                     + f"Total {mr.length():.1f} m: {leg_txt}", path=path)
