"""Rutinas: grabar lo que hace la persona en modo manual y reproducirlo.

Una rutina es una lista de segmentos (v, w, duración). Se guarda como JSON
(un archivo por rutina, legible y fácil de versionar en git) y se puede:
  - reproducir desde la PC (la GUI manda D,v,w con el tiempo de cada segmento),
  - subir a la STM32 (Q,A,...) para que la corra sola, sin depender del Bluetooth,
  - exportar a un .h de C para dejarla fija en el firmware.
Si durante la grabación llega telemetría (TEL), también se guardan los encoders
y la ruta medida, para compararla luego con la reproducción.
"""
from __future__ import annotations

import json
import math
import os
import re
import time
from dataclasses import dataclass, field

FORMAT = "beatrix-routine"
VERSION = 1


@dataclass
class Segment:
    v: float
    w: float
    dt: float  # s

    def scaled(self, k: float) -> "Segment":
        return Segment(self.v * k, self.w * k, self.dt / k if k > 0 else self.dt)


@dataclass
class Routine:
    name: str
    segments: list[Segment] = field(default_factory=list)
    created: str = ""
    notes: str = ""
    speed_pct: int = 50              # slider de velocidad al grabar (referencia)
    # opcionales: grabados si había telemetría
    path: list[list[float]] = field(default_factory=list)       # [[t, x, y, th], ...]
    encoders: list[list[float]] = field(default_factory=list)   # [[t, encL, encR], ...]
    source: dict = field(default_factory=dict)   # rutas del mapa: lo escrito en el diálogo (para editarlas)
    file: str = ""                   # ruta del archivo (no se guarda)

    @property
    def duration(self) -> float:
        return sum(s.dt for s in self.segments)

    def to_json(self) -> dict:
        d = {
            "format": FORMAT, "version": VERSION, "name": self.name,
            "created": self.created, "notes": self.notes, "speed_pct": self.speed_pct,
            "duration_s": round(self.duration, 3),
            "segments": [[round(s.v, 4), round(s.w, 4), round(s.dt, 4)] for s in self.segments],
        }
        if self.path:
            d["path"] = [[round(v, 4) for v in p] for p in self.path]
        if self.encoders:
            d["encoders"] = [[round(v, 4) for v in p] for p in self.encoders]
        if self.source:
            d["source"] = self.source
        return d

    @classmethod
    def from_json(cls, d: dict, file: str = "") -> "Routine":
        if d.get("format") != FORMAT:
            raise ValueError("No es un archivo de rutina de Beatrix")
        segs = []
        for s in d.get("segments", []):
            if isinstance(s, dict):
                segs.append(Segment(float(s["v"]), float(s["w"]), float(s["dt"])))
            else:
                segs.append(Segment(float(s[0]), float(s[1]), float(s[2])))
        return cls(name=d.get("name", "sin nombre"), segments=segs, created=d.get("created", ""),
                   notes=d.get("notes", ""), speed_pct=int(d.get("speed_pct", 50)),
                   path=d.get("path", []), encoders=d.get("encoders", []),
                   source=d.get("source", {}) if isinstance(d.get("source"), dict) else {}, file=file)


# ------------------------------------------------------------ grabación
class Recorder:
    """Acumula (t, v, w) en cada tick del modo manual y al final los compacta."""

    def __init__(self) -> None:
        self.samples: list[tuple[float, float, float]] = []
        self.path: list[list[float]] = []
        self.encoders: list[list[float]] = []
        self.t0: float | None = None
        self.active = False

    def start(self, now: float) -> None:
        self.samples.clear()
        self.path.clear()
        self.encoders.clear()
        self.t0 = now
        self.active = True

    def add(self, now: float, v: float, w: float) -> None:
        if self.active:
            self.samples.append((now - self.t0, v, w))

    def add_pose(self, now: float, x: float, y: float, th: float, enc_l: float, enc_r: float) -> None:
        if self.active:
            t = now - self.t0
            self.path.append([t, x, y, th])
            if math.isfinite(enc_l) and math.isfinite(enc_r):
                self.encoders.append([t, enc_l, enc_r])

    def elapsed(self, now: float) -> float:
        return now - self.t0 if self.active and self.t0 is not None else 0.0

    def stop(self, now: float, trim_idle: bool = True) -> list[Segment]:
        self.active = False
        if not self.samples:
            return []
        self.samples.append((now - self.t0, self.samples[-1][1], self.samples[-1][2]))
        return compress(self.samples, trim_idle=trim_idle)


def compress(samples: list[tuple[float, float, float]], tol: float = 1e-3,
             trim_idle: bool = True) -> list[Segment]:
    """Une muestras consecutivas con el mismo (v, w) en segmentos."""
    segs: list[Segment] = []
    for i in range(len(samples) - 1):
        t, v, w = samples[i]
        dt = samples[i + 1][0] - t
        if dt <= 0:
            continue
        if segs and abs(segs[-1].v - v) < tol and abs(segs[-1].w - w) < tol:
            segs[-1].dt += dt
        else:
            segs.append(Segment(v, w, dt))
    if trim_idle:
        while segs and segs[0].v == 0 and segs[0].w == 0:
            segs.pop(0)
        while segs and segs[-1].v == 0 and segs[-1].w == 0:
            segs.pop()
    # quita parpadeos menores a 40 ms (rebote de teclas) juntándolos con el anterior
    out: list[Segment] = []
    for s in segs:
        if out and s.dt < 0.04:
            out[-1].dt += s.dt
        elif out and abs(out[-1].v - s.v) < tol and abs(out[-1].w - s.w) < tol:
            out[-1].dt += s.dt
        else:
            out.append(Segment(s.v, s.w, s.dt))
    return out


# ------------------------------------------------------------ transformaciones
@dataclass
class PlayOptions:
    speed: float = 1.0     # 1 = igual que se grabó; 2 = el doble de rápido (mismo recorrido)
    loops: int = 1
    mirror: bool = False   # invierte los giros (izq <-> der)
    reverse: bool = False  # recorre la ruta de regreso (marcha atrás)


def apply_options(segs: list[Segment], opt: PlayOptions) -> tuple[list[Segment], bool]:
    """Regresa (segmentos, recortado). recortado=True si algún v/w pasó de ±1."""
    out = [Segment(s.v, s.w, s.dt) for s in segs]
    if opt.reverse:
        out = [Segment(-s.v, -s.w, s.dt) for s in reversed(out)]
    if opt.mirror:
        out = [Segment(s.v, -s.w, s.dt) for s in out]
    clipped = False
    if opt.speed != 1.0:
        out = [s.scaled(opt.speed) for s in out]
        for s in out:
            if abs(s.v) > 1 or abs(s.w) > 1:
                clipped = True
                s.v = max(-1.0, min(1.0, s.v))
                s.w = max(-1.0, min(1.0, s.w))
    return out * max(1, opt.loops), clipped


def predict_path(segs: list[Segment], v_max: float, w_max: float, step: float = 0.02):
    """Ruta esperada con el modelo uniciclo (sin deslizamiento). Regresa xs, ys."""
    x = y = th = 0.0
    xs, ys = [0.0], [0.0]
    for s in segs:
        n = max(1, int(math.ceil(s.dt / step)))
        h = s.dt / n
        for _ in range(n):
            v, w = s.v * v_max, s.w * w_max
            x += v * math.cos(th + w * h / 2) * h
            y += v * math.sin(th + w * h / 2) * h
            th += w * h
            xs.append(x)
            ys.append(y)
    return xs, ys


class Player:
    """Reproducción desde la PC: dado el tiempo transcurrido, qué (v, w) mandar."""

    def __init__(self, segs: list[Segment]) -> None:
        self.segs = segs
        self.ends = []
        acc = 0.0
        for s in segs:
            acc += s.dt
            self.ends.append(acc)
        self.total = acc

    def at(self, t: float) -> tuple[int, float, float] | None:
        """(índice, v, w) en el tiempo t, o None si ya terminó."""
        if t >= self.total or not self.segs:
            return None
        lo, hi = 0, len(self.ends) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if self.ends[mid] > t:
                hi = mid
            else:
                lo = mid + 1
        s = self.segs[lo]
        return lo, s.v, s.w


# ------------------------------------------------------------ archivos
def slug(name: str) -> str:
    s = re.sub(r"[^\w\-]+", "_", name.strip(), flags=re.UNICODE).strip("_")
    return s[:60] or "rutina"


def save(r: Routine, folder: str) -> str:
    os.makedirs(folder, exist_ok=True)
    if not r.created:
        r.created = time.strftime("%Y-%m-%d %H:%M:%S")
    path = r.file or os.path.join(folder, slug(r.name) + ".json")
    if not r.file:
        base, k = path[:-5], 2
        while os.path.exists(path):
            path = f"{base}_{k}.json"
            k += 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(dumps(r))
    r.file = path
    return path


def dumps(r: Routine) -> str:
    """JSON legible: una línea por segmento / punto (cómodo para editar y para git)."""
    d = r.to_json()
    big = {k: d.pop(k) for k in ("segments", "path", "encoders") if k in d}
    head = json.dumps(d, ensure_ascii=False, indent=1)[:-2]
    parts = [head]
    for k, rows in big.items():
        body = ",\n".join("  " + json.dumps(row) for row in rows)
        parts.append(f',\n "{k}": [\n{body}\n ]')
    return "".join(parts) + "\n}\n"


def load(path: str) -> Routine:
    with open(path, encoding="utf-8") as fh:
        return Routine.from_json(json.load(fh), file=path)


def list_folder(folder: str) -> list[Routine]:
    out = []
    if not os.path.isdir(folder):
        return out
    for fn in sorted(os.listdir(folder)):
        if fn.lower().endswith(".json"):
            try:
                out.append(load(os.path.join(folder, fn)))
            except Exception:  # noqa: BLE001 - archivos ajenos se ignoran
                pass
    out.sort(key=lambda r: r.created, reverse=True)
    return out


def export_c(r: Routine, segs: list[Segment] | None = None) -> str:
    segs = segs if segs is not None else r.segments
    ident = re.sub(r"\W", "_", slug(r.name)).lower()
    if ident[0].isdigit():
        ident = "r_" + ident
    lines = [
        f"/* Rutina \"{r.name}\" exportada por GUI Beatrix ({time.strftime('%Y-%m-%d %H:%M')}).",
        f" * {len(segs)} segmentos, {sum(s.dt for s in segs):.2f} s.  v, w en [-1, 1]; ms = duración. */",
        "#pragma once",
        "#include <stdint.h>",
        "",
        "#ifndef BEATRIX_SEGMENT_T",
        "#define BEATRIX_SEGMENT_T",
        "typedef struct { float v; float w; uint32_t ms; } BeatrixSegment;",
        "#endif",
        "",
        f"static const BeatrixSegment routine_{ident}[] = {{",
    ]
    for s in segs:
        lines.append(f"    {{ {s.v:+.4f}f, {s.w:+.4f}f, {int(round(s.dt * 1000))}u }},")
    lines += ["};", f"#define ROUTINE_{ident.upper()}_LEN {len(segs)}u", ""]
    return "\n".join(lines)
