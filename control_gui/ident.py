"""Pruebas de identificación de la planta (PWM → velocidad de rueda).

La STM32 genera la entrada, la aplica a las dos ruedas en lazo abierto, guarda cada 10 ms
el PWM y los encoders en RAM y luego la GUI la descarga. Este módulo tiene:

- ``IdentConfig``: los parámetros de la prueba y el comando ``I,S,…`` que la arranca.
- ``generate``: copia exacta del generador del firmware (firmware/stm32/ident.c), para
  dibujar la entrada antes de correrla. Con la misma semilla sale igual cada vez.
- ``Download``: arma los datos a partir de las líneas IDH / IDP / IDB / IDE.
- ``to_rows`` / ``save``: calcula velocidades y escribe el CSV.

Protocolo (PC → STM32):
    I,S,1,u0,x,pre_ms,hold_ms,post_ms,obst                     escalón
    I,S,2,u0,lo,hi,pre_ms,bit_ms,orden,periodos,binaria,semilla,post_ms,obst   PRBS
    I,A   aborta          I,D   descarga todo       I,D,b   reenvía el bloque b
    I,Q   estado
STM32 → PC:
    IDS,total_ms                          arrancó
    IDF,n,motivo                          terminó (0 ok, 1 paro, 2 obstáculo, 3 falla)
    IDQ,estado,n                          0 sin datos, 1 corriendo, 2 datos listos
    IDH,n,dt_ms,motivo                    inicio de la descarga
    IDP,k,pwm_l,pwm_r                     el PWM (−999…999) cambia en la muestra k
    IDB,b,datos,cs                        bloque b: 20 muestras × 4 letras (Δencoders)
    IDE,bloques                           fin de la descarga
    IDX,mensaje                           error (configuración inválida, sin datos…)
"""

from __future__ import annotations

import csv
import math
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

TICK_MS = 10
BLOCK = 20
MAX_SAMPLES = 4000          # igual que IDENT_MAX en main.c (40 s)
PWM_MAX = 999
B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
B64_IDX = {c: i for i, c in enumerate(B64)}
STEP, PRBS = 1, 2
END_REASON = {0: "completa", 1: "paro (S / B1)", 2: "obstáculo enfrente", 3: "falla de motor/encoder"}


@dataclass
class IdentConfig:
    type: int = STEP
    u0: float = 0.0
    x: float = 50.0
    lo: float = 30.0
    hi: float = 70.0
    pre_ms: int = 1000
    hold_ms: int = 3000
    post_ms: int = 1000
    bit_ms: int = 100
    order: int = 7
    periods: int = 1
    binary: bool = False
    seed: int = 12345
    stop_on_obstacle: bool = True

    def total_ms(self) -> int:
        if self.type == STEP:
            return self.pre_ms + self.hold_ms + self.post_ms
        return self.pre_ms + ((1 << self.order) - 1) * self.periods * self.bit_ms + self.post_ms

    def check(self) -> str | None:
        def bad(v):
            return not (-100.0 <= v <= 100.0)
        if bad(self.u0):
            return "El PWM inicial debe estar entre −100 y 100 %."
        if self.type == STEP:
            if bad(self.x):
                return "El PWM del escalón debe estar entre −100 y 100 %."
            if self.hold_ms < TICK_MS:
                return "La duración del escalón es muy corta."
        else:
            if bad(self.lo) or bad(self.hi):
                return "Los niveles de la PRBS deben estar entre −100 y 100 %."
            if not 5 <= self.order <= 10:
                return "El orden de la PRBS va de 5 a 10."
            if self.periods < 1:
                return "Al menos un periodo."
            if self.bit_ms < TICK_MS or self.bit_ms % TICK_MS:
                return "El tiempo de bit debe ser múltiplo de 10 ms."
        if self.total_ms() // TICK_MS > MAX_SAMPLES:
            return (f"La prueba dura {self.total_ms() / 1000:.1f} s; la RAM de la STM32 guarda "
                    f"{MAX_SAMPLES * TICK_MS / 1000:.0f} s.")
        return None

    def command(self) -> str:
        ob = 1 if self.stop_on_obstacle else 0
        if self.type == STEP:
            return (f"I,S,1,{self.u0:g},{self.x:g},{self.pre_ms},{self.hold_ms},{self.post_ms},{ob}\n")
        return (f"I,S,2,{self.u0:g},{self.lo:g},{self.hi:g},{self.pre_ms},{self.bit_ms},{self.order},"
                f"{self.periods},{1 if self.binary else 0},{self.seed},{self.post_ms},{ob}\n")

    def describe(self) -> str:
        if self.type == STEP:
            return (f"Escalón {self.u0:g} → {self.x:g} → {self.u0:g} % "
                    f"({self.pre_ms} / {self.hold_ms} / {self.post_ms} ms)")
        kind = "PRBS" if self.binary else "APRBS"
        return (f"{kind} {self.lo:g}–{self.hi:g} %, bit {self.bit_ms} ms, orden {self.order}, "
                f"{self.periods} periodo(s), semilla {self.seed}, inicio/fin {self.u0:g} %")

    def to_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------- generador (= ident.c)
_M32 = 0xFFFFFFFF


def _lfsr_step(s: int, order: int) -> tuple[int, int]:
    out = s & 1
    if order == 5:
        b = (s ^ (s >> 2)) & 1
    elif order in (6, 7):
        b = (s ^ (s >> 1)) & 1
    elif order == 8:
        b = (s ^ (s >> 2) ^ (s >> 3) ^ (s >> 4)) & 1
    elif order == 9:
        b = (s ^ (s >> 4)) & 1
    else:
        b = (s ^ (s >> 3)) & 1
    return (s >> 1) | (b << (order - 1)), out


def _xorshift(x: int) -> int:
    x ^= (x << 13) & _M32
    x ^= x >> 17
    x ^= (x << 5) & _M32
    return x & _M32


def generate(cfg: IdentConfig) -> np.ndarray:
    """Entrada en % de PWM, una muestra cada 10 ms (igual que Ident_Next del firmware)."""
    n = cfg.total_ms() // TICK_MS
    out = np.empty(n, dtype=np.float32)
    order = cfg.order if 5 <= cfg.order <= 10 else 7
    lfsr = (cfg.seed % ((1 << order) - 1)) + 1
    rng = (cfg.seed ^ 0x9E3779B9) & _M32 or 1
    bit_idx, last_bit = 0, -1
    level = np.float32(cfg.u0)
    nbits = ((1 << cfg.order) - 1) * cfg.periods
    lo, hi = np.float32(cfg.lo), np.float32(cfg.hi)
    for k in range(n):
        t = k * TICK_MS
        u = np.float32(cfg.u0)
        if t >= cfg.pre_ms:
            tt = t - cfg.pre_ms
            if cfg.type == STEP:
                u = np.float32(cfg.x) if tt < cfg.hold_ms else np.float32(cfg.u0)
            else:
                i = tt // cfg.bit_ms
                if i < nbits:
                    while bit_idx <= i:
                        lfsr, bit = _lfsr_step(lfsr, cfg.order)
                        if cfg.binary:
                            level = hi if bit else lo
                        elif bit != last_bit:
                            rng = _xorshift(rng)
                            frac = np.float32(rng % 1001) / np.float32(1000.0)
                            level = np.float32(lo + (hi - lo) * frac)
                        last_bit = bit
                        bit_idx += 1
                    u = level
        out[k] = u
    return out


def pct_to_raw(u: np.ndarray | float):
    """Como lo aplica el firmware: lroundf(u × 999 / 100)."""
    a = np.asarray(u, dtype=np.float32) * np.float32(PWM_MAX) / np.float32(100.0)
    return np.where(a >= 0, np.floor(a + 0.5), np.ceil(a - 0.5)).astype(int)


# --------------------------------------------------------------------- descarga
def encode(enc_l, enc_r, prev_l: int = 0, prev_r: int = 0) -> tuple[str, int]:
    """Lo mismo que Ident_Encode (para pruebas y el Demo)."""
    out = []
    for a, b in zip(enc_l, enc_r):
        for d in (a - prev_l, b - prev_r):
            u = max(-2048, min(2047, int(d))) + 2048
            out.append(B64[(u >> 6) & 63] + B64[u & 63])
        prev_l, prev_r = a, b
    s = "".join(out)
    return s, sum(map(ord, s)) & 0xFF


def decode(s: str) -> list[tuple[int, int]]:
    vals = []
    for i in range(0, len(s) - 3, 4):
        a = (B64_IDX[s[i]] << 6 | B64_IDX[s[i + 1]]) - 2048
        b = (B64_IDX[s[i + 2]] << 6 | B64_IDX[s[i + 3]]) - 2048
        vals.append((a, b))
    return vals


@dataclass
class Download:
    n: int = 0
    reason: int = 0
    dt_ms: int = TICK_MS
    blocks: dict[int, list[tuple[int, int]]] = field(default_factory=dict)
    pwm_changes: dict[int, tuple[int, int]] = field(default_factory=dict)
    finished: bool = False

    def nblocks(self) -> int:
        return (self.n + BLOCK - 1) // BLOCK

    def missing(self) -> list[int]:
        return [b for b in range(self.nblocks()) if b not in self.blocks]

    def feed(self, kind: str, parts: list[str]) -> bool:
        """Procesa una línea ID*. Devuelve False si un bloque llegó corrupto."""
        if kind == "IDH":
            self.n, self.dt_ms, self.reason = int(parts[0]), int(parts[1]), int(parts[2])
            self.finished = False
        elif kind == "IDP":
            self.pwm_changes[int(parts[0])] = (int(parts[1]), int(parts[2]))
        elif kind == "IDB":
            b, data, cs = int(parts[0]), parts[1], int(parts[2], 16)
            if (sum(map(ord, data)) & 0xFF) != cs or len(data) % 4:
                return False
            self.blocks[b] = decode(data)
        elif kind == "IDE":
            self.finished = True
        return True

    def complete(self) -> bool:
        return self.n > 0 and not self.missing()

    def arrays(self):
        """t (s), pwm_l, pwm_r (−999…999), enc_l, enc_r (cuentas desde el inicio)."""
        n = self.n
        dl = np.zeros(n, dtype=np.int64)
        dr = np.zeros(n, dtype=np.int64)
        for b, vals in self.blocks.items():
            for j, (a, c) in enumerate(vals):
                k = b * BLOCK + j
                if k < n:
                    dl[k], dr[k] = a, c
        pl = np.zeros(n, dtype=int)
        pr = np.zeros(n, dtype=int)
        cur = (0, 0)
        for k in range(n):
            cur = self.pwm_changes.get(k, cur)
            pl[k], pr[k] = cur
        t = np.arange(n) * self.dt_ms / 1000.0
        return t, pl, pr, np.cumsum(dl), np.cumsum(dr)


def speeds(enc: np.ndarray, mm_per_tick: float, dt: float) -> np.ndarray:
    """Velocidad (mm/s) por diferencia centrada (±1 muestra); en los bordes, hacia un lado."""
    e = enc.astype(float)
    v = np.zeros_like(e)
    if len(e) >= 3:
        v[1:-1] = (e[2:] - e[:-2]) / (2 * dt)
        v[0] = (e[1] - e[0]) / dt
        v[-1] = (e[-1] - e[-2]) / dt
    elif len(e) == 2:
        v[:] = (e[1] - e[0]) / dt
    return v * mm_per_tick


def mm_per_tick(cpr: float, wheel_mm: float) -> float:
    return math.pi * wheel_mm / (4.0 * max(cpr, 1.0))


HEADER = ["rep", "t_s", "pwm_l_pct", "pwm_r_pct", "enc_l", "enc_r",
          "vel_l_mm_s", "vel_r_mm_s", "v_long_mm_s"]


def to_rows(rep: int, d: Download, mm_l: float, mm_r: float) -> list[list]:
    t, pl, pr, el, er = d.arrays()
    dt = d.dt_ms / 1000.0
    vl = speeds(el, mm_l, dt)
    vr = speeds(er, mm_r, dt)
    rows = []
    for k in range(len(t)):
        rows.append([rep, round(float(t[k]), 3), round(pl[k] * 100 / PWM_MAX, 2),
                     round(pr[k] * 100 / PWM_MAX, 2), int(el[k]), int(er[k]),
                     round(float(vl[k]), 2), round(float(vr[k]), 2),
                     round(float((vl[k] + vr[k]) / 2), 2)])
    return rows


def new_folder(base: Path, cfg: IdentConfig) -> Path:
    name = time.strftime("%Y%m%d_%H%M%S") + ("_escalon" if cfg.type == STEP else "_prbs")
    p = base / "identificacion" / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def write_csv(path: Path, rows: list[list]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(rows)


def write_info(folder: Path, cfg: IdentConfig, params: dict, reps: list[dict]) -> None:
    lines = [
        "Prueba de identificación — Beatrix",
        f"Fecha: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"Prueba: {cfg.describe()}",
        f"Comando: {cfg.command().strip()}",
        f"Duración: {cfg.total_ms() / 1000:.2f} s · muestreo {TICK_MS} ms",
        f"Encoders: cpr_l={params.get('cpr_l')} cpr_r={params.get('cpr_r')} "
        f"wheel_mm={params.get('wheel_mm')} (×4 cuentas por pulso)",
        "",
        "Columnas: rep, t_s, pwm_l_pct, pwm_r_pct (PWM aplicado, %), enc_l, enc_r (cuentas desde",
        "el inicio de la repetición), vel_l_mm_s, vel_r_mm_s (diferencia centrada de ±10 ms),",
        "v_long_mm_s = (vel_l + vel_r) / 2.",
        "",
        "Repeticiones:",
    ]
    for r in reps:
        lines.append(f"  {r['rep']:>2}: {r['n']} muestras, {END_REASON.get(r['reason'], r['reason'])}, "
                     f"{r['file']}")
    lines += ["", "MATLAB:", "  T = readtable('todas.csv'); r1 = T(T.rep == 1, :);",
              "  data = iddata(r1.vel_l_mm_s, r1.pwm_l_pct, 0.01);"]
    (folder / "info.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
