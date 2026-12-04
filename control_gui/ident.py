"""Pruebas de identificación de la planta (PWM → velocidad de rueda).

La STM32 genera la entrada, la aplica a las dos ruedas en lazo abierto, guarda cada 10 ms
el PWM y los encoders en RAM y luego la GUI la descarga. Este módulo tiene:

- ``IdentConfig``: los parámetros de la prueba y el comando ``I,S,…`` que la arranca.
- ``generate``: copia exacta del generador del firmware (firmware/stm32/ident.c), para
  dibujar la entrada antes de correrla. Con la misma semilla sale igual cada vez.
- ``Download``: arma los datos a partir de las líneas IDH / IDB / IDE.
- ``to_rows`` / ``save``: calcula velocidades y escribe el CSV.

Protocolo (PC → STM32):
    I,S,1,u0,x,pre_ms,hold_ms,post_ms,obst,pi                  escalón
    I,S,2,u0,lo,hi,pre_ms,bit_ms,orden,periodos,binaria,semilla,post_ms,obst,pi   PRBS
    I,S,3,base,d1,d2,pre_ms,rampa_ms,dwell_ms,hold_ms,post_ms,dir,obst,pi       fishhook
    I,S,4,base,amp,periodo_ms,gap_ms,pre_ms,post_ms,dir,obst,pi                 doble carril
    pi = 1: los valores son % de vmax_mm y van como referencia de velocidad al PI de cada
    rueda (lazo cerrado); pi = 0: son % de PWM directo (lazo abierto).
    I,A   aborta          I,D   descarga todo       I,D,b   reenvía el bloque b
    I,Q   estado
STM32 → PC:
    IDS,total_ms                          arrancó
    IDF,n,motivo                          terminó (0 ok, 1 paro, 2 obstáculo, 3 falla)
    IDQ,estado,n                          0 sin datos, 1 corriendo, 2 datos listos
    IDH,n,dt_ms,motivo                    inicio de la descarga
    IDB,b,datos,cs                        bloque b: 6 muestras × 6 canales × 2 letras con las
                                          diferencias de pwm_l, pwm_r (−999…999), enc_l, enc_r
                                          y yaw (centésimas de grado), y el giro del gyro sin
                                          bias (absoluto, cuartos de °/s)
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
BLOCK = 6
CHANNELS = 6
ABS_CH = 5            # el giro del gyro va absoluto, no como diferencia
MAX_SAMPLES = 4000          # igual que IDENT_MAX en main.c (40 s)
PWM_MAX = 999
B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
B64_IDX = {c: i for i, c in enumerate(B64)}
STEP, PRBS, FISHHOOK, DLC = 1, 2, 3, 4
NAMES = {STEP: "escalon", PRBS: "prbs", FISHHOOK: "fishhook", DLC: "doble_carril"}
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
    # maniobras (giro δ: rueda izq = base − dir·δ, der = base + dir·δ)
    base: float = 40.0
    d1: float = 20.0
    d2: float = 30.0
    ramp_ms: int = 300
    dwell_ms: int = 250
    amp: float = 20.0
    period_ms: int = 1500
    gap_ms: int = 1000
    direction: int = 1
    closed: bool = False        # con el PI de ruedas: % de vmax_mm en vez de % de PWM

    def fishhook_times(self) -> list[int]:
        d1 = self.d1 if self.d1 > 0 else 1.0
        f = np.float32
        return [self.ramp_ms, self.dwell_ms,
                int(_round_half_away(f(self.ramp_ms) * (f(self.d1) + f(self.d2)) / f(d1))), self.hold_ms,
                int(_round_half_away(f(self.ramp_ms) * f(self.d2) / f(d1)))]

    def total_ms(self) -> int:
        if self.type == STEP:
            return self.pre_ms + self.hold_ms + self.post_ms
        if self.type == FISHHOOK:
            return self.pre_ms + sum(self.fishhook_times()) + self.post_ms
        if self.type == DLC:
            return self.pre_ms + 2 * self.period_ms + self.gap_ms + self.post_ms
        return self.pre_ms + ((1 << self.order) - 1) * self.periods * self.bit_ms + self.post_ms

    def is_maneuver(self) -> bool:
        return self.type in (FISHHOOK, DLC)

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
        elif self.is_maneuver():
            if bad(self.base):
                return "El PWM de avance debe estar entre −100 y 100 %."
            if self.type == FISHHOOK:
                if not (0 < self.d1 <= 100 and 0 < self.d2 <= 100):
                    return "Los giros del fishhook deben estar entre 0 y 100 %."
                if self.ramp_ms < TICK_MS:
                    return "La rampa del fishhook es muy corta."
            else:
                if not 0 < self.amp <= 100:
                    return "La amplitud debe estar entre 0 y 100 %."
                if self.period_ms < 100:
                    return "El periodo del cambio de carril es muy corto."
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

    def warning(self) -> str | None:
        """Avisos que no impiden correr la prueba."""
        if self.is_maneuver():
            d = max(self.d1, self.d2) if self.type == FISHHOOK else self.amp
            if abs(self.base) + d > 100:
                return "avance + giro pasa de 100 %: una rueda se recorta"
            if abs(self.base) - d < 0:
                return "la rueda interior se invierte (el robot casi gira en su lugar)"
        return None

    def command(self) -> str:
        ob = 1 if self.stop_on_obstacle else 0
        pi = 1 if self.closed else 0
        if self.type == STEP:
            return (f"I,S,1,{self.u0:g},{self.x:g},{self.pre_ms},{self.hold_ms},{self.post_ms},{ob},{pi}\n")
        if self.type == FISHHOOK:
            return (f"I,S,3,{self.base:g},{self.d1:g},{self.d2:g},{self.pre_ms},{self.ramp_ms},"
                    f"{self.dwell_ms},{self.hold_ms},{self.post_ms},{self.direction},{ob},{pi}\n")
        if self.type == DLC:
            return (f"I,S,4,{self.base:g},{self.amp:g},{self.period_ms},{self.gap_ms},{self.pre_ms},"
                    f"{self.post_ms},{self.direction},{ob},{pi}\n")
        return (f"I,S,2,{self.u0:g},{self.lo:g},{self.hi:g},{self.pre_ms},{self.bit_ms},{self.order},"
                f"{self.periods},{1 if self.binary else 0},{self.seed},{self.post_ms},{ob},{pi}\n")

    def describe(self) -> str:
        return self._describe() + (" · con PI de ruedas (% de vmax_mm)" if self.closed else " · lazo abierto (% de PWM)")

    def _describe(self) -> str:
        side = "izquierda" if self.direction > 0 else "derecha"
        if self.type == FISHHOOK:
            return (f"Fishhook a {self.base:g} %: giro {self.d1:g} % ({side} primero) → −{self.d2:g} %, "
                    f"rampa {self.ramp_ms} ms, dwell {self.dwell_ms} ms, sostener {self.hold_ms} ms")
        if self.type == DLC:
            return (f"Doble carril a {self.base:g} %: seno de {self.amp:g} % y {self.period_ms} ms "
                    f"({side} primero), recto {self.gap_ms} ms entre cambios")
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


def _round_half_away(v) -> float:
    return float(np.floor(v + 0.5)) if v >= 0 else float(np.ceil(v - 0.5))


def _maneuver_delta(cfg: IdentConfig, tt: int) -> np.float32:
    f = np.float32
    if cfg.type == FISHHOOK:
        t = cfg.fishhook_times()
        d1, d2 = f(cfg.d1), f(cfg.d2)
        if tt < t[0]:
            return d1 * f(tt) / f(t[0])
        tt -= t[0]
        if tt < t[1]:
            return d1
        tt -= t[1]
        if tt < t[2]:
            return d1 - (d1 + d2) * f(tt) / f(t[2])
        tt -= t[2]
        if tt < t[3]:
            return -d2
        tt -= t[3]
        if tt < t[4]:
            return -d2 * (f(1.0) - f(tt) / f(t[4]))
        return f(0.0)
    w = f(6.28318531) / f(cfg.period_ms)
    if tt < cfg.period_ms:
        return f(cfg.amp) * np.sin(w * f(tt), dtype=np.float32)
    tt -= cfg.period_ms
    if tt < cfg.gap_ms:
        return f(0.0)
    tt -= cfg.gap_ms
    if tt < cfg.period_ms:
        return -f(cfg.amp) * np.sin(w * f(tt), dtype=np.float32)
    return f(0.0)


def generate(cfg: IdentConfig) -> tuple[np.ndarray, np.ndarray]:
    """PWM (%) de la rueda izquierda y derecha, una muestra cada 10 ms (= Ident_Next)."""
    n = cfg.total_ms() // TICK_MS
    if cfg.is_maneuver():
        ul = np.empty(n, dtype=np.float32)
        ur = np.empty(n, dtype=np.float32)
        sgn = np.float32(-1 if cfg.direction < 0 else 1)
        base = np.float32(cfg.base)
        for k in range(n):
            t = k * TICK_MS
            d = np.float32(0.0) if t < cfg.pre_ms else sgn * _maneuver_delta(cfg, t - cfg.pre_ms)
            ul[k] = min(100.0, max(-100.0, base - d))
            ur[k] = min(100.0, max(-100.0, base + d))
        return ul, ur
    u = _generate_single(cfg)
    return u, u.copy()


def _generate_single(cfg: IdentConfig) -> np.ndarray:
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
def encode(samples, prev=None) -> tuple[str, int]:
    """Lo mismo que Ident_Encode: diferencias de 5 canales por muestra, 2 letras cada una."""
    p = list(prev) if prev is not None else [0] * CHANNELS
    out = []
    for smp in samples:
        for j in range(CHANNELS):
            d = int(smp[j]) if j == ABS_CH else int(smp[j]) - p[j]
            u = max(-2048, min(2047, d)) + 2048
            p[j] = int(smp[j])
            out.append(B64[(u >> 6) & 63] + B64[u & 63])
    s = "".join(out)
    return s, sum(map(ord, s)) & 0xFF


def decode(s: str) -> list[tuple[int, ...]]:
    vals = []
    step = 2 * CHANNELS
    for i in range(0, len(s) - step + 1, step):
        vals.append(tuple((B64_IDX[s[i + 2 * j]] << 6 | B64_IDX[s[i + 2 * j + 1]]) - 2048
                          for j in range(CHANNELS)))
    return vals


@dataclass
class Download:
    n: int = 0
    reason: int = 0
    dt_ms: int = TICK_MS
    blocks: dict[int, list[tuple[int, ...]]] = field(default_factory=dict)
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
        elif kind == "IDB":
            b, data, cs = int(parts[0]), parts[1], int(parts[2], 16)
            if (sum(map(ord, data)) & 0xFF) != cs or len(data) % (2 * CHANNELS):
                return False
            self.blocks[b] = decode(data)
        elif kind == "IDE":
            self.finished = True
        return True

    def complete(self) -> bool:
        return self.n > 0 and not self.missing()

    def arrays(self):
        """t (s), pwm_l, pwm_r (−999…999), enc_l, enc_r (cuentas), yaw (°), todo desde el inicio."""
        n = self.n
        d = np.zeros((n, CHANNELS), dtype=np.int64)
        for b, vals in self.blocks.items():
            for j, v in enumerate(vals):
                k = b * BLOCK + j
                if k < n:
                    d[k] = v
        c = np.cumsum(d, axis=0)
        t = np.arange(n) * self.dt_ms / 1000.0
        return t, c[:, 0], c[:, 1], c[:, 2], c[:, 3], c[:, 4] / 100.0, d[:, ABS_CH] * 0.25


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
          "vel_l_mm_s", "vel_r_mm_s", "v_long_mm_s",
          "yaw_deg", "yaw_rate_dps", "yaw_rate_enc_dps", "x_mm", "y_mm",
          "gyro_z_dps", "ref_l_mm_s", "ref_r_mm_s"]


def to_rows(rep: int, d: Download, mm_l: float, mm_r: float, track_mm: float = 197.1,
            cfg: IdentConfig | None = None, vmax_mm: float = 600.0) -> list[list]:
    """Una fila por muestra. yaw_rate_dps sale del yaw del IMU (giroscopio + brújula);
    yaw_rate_enc_dps de la diferencia de las ruedas (si no coinciden, el robot patina);
    x_mm, y_mm: trayectoria estimada con v_long y el yaw del IMU (empieza en 0,0 hacia +x)."""
    t, pl, pr, el, er, yaw, gz = d.arrays()
    ref_l = ref_r = None
    if cfg is not None and cfg.closed:                    # la referencia es la entrada: se regenera
        ul, ur = generate(cfg)
        ref_l = np.zeros(len(t))
        ref_r = np.zeros(len(t))
        m = min(len(t), len(ul))
        ref_l[:m] = ul[:m] * vmax_mm / 100
        ref_r[:m] = ur[:m] * vmax_mm / 100
    dt = d.dt_ms / 1000.0
    vl = speeds(el, mm_l, dt)
    vr = speeds(er, mm_r, dt)
    v = (vl + vr) / 2
    yr = speeds(np.round(yaw * 100).astype(np.int64), 0.01, dt)
    yr_enc = np.degrees((vr - vl) / max(track_mm, 1.0))
    th = np.radians(yaw)
    x = np.concatenate([[0.0], np.cumsum(v[:-1] * np.cos(th[:-1]) * dt)]) if len(v) else v
    y = np.concatenate([[0.0], np.cumsum(v[:-1] * np.sin(th[:-1]) * dt)]) if len(v) else v
    rows = []
    for k in range(len(t)):
        rows.append([rep, round(float(t[k]), 3), round(float(pl[k]) * 100 / PWM_MAX, 2),
                     round(float(pr[k]) * 100 / PWM_MAX, 2), int(el[k]), int(er[k]),
                     round(float(vl[k]), 2), round(float(vr[k]), 2), round(float(v[k]), 2),
                     round(float(yaw[k]), 2), round(float(yr[k]), 2), round(float(yr_enc[k]), 2),
                     round(float(x[k]), 1), round(float(y[k]), 1), round(float(gz[k]), 2),
                     "" if ref_l is None else round(float(ref_l[k]), 1),
                     "" if ref_r is None else round(float(ref_r[k]), 1)])
    return rows


def new_folder(base: Path, cfg: IdentConfig) -> Path:
    name = time.strftime("%Y%m%d_%H%M%S") + "_" + NAMES.get(cfg.type, "prueba")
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
        f"wheel_mm={params.get('wheel_mm')} (×4 cuentas por pulso) · track_mm={params.get('track_mm')} "
        f"· vmax_mm={params.get('vmax_mm')}",
        "",
        "Columnas: rep, t_s, pwm_l_pct, pwm_r_pct (PWM aplicado, %), enc_l, enc_r (cuentas desde",
        "el inicio de la repetición), vel_l_mm_s, vel_r_mm_s (diferencia centrada de ±10 ms),",
        "v_long_mm_s = (vel_l + vel_r) / 2, yaw_deg (IMU, + = izquierda), yaw_rate_dps (del IMU),",
        "yaw_rate_enc_dps (de las ruedas: (vel_r − vel_l) / vía), x_mm, y_mm (trayectoria estimada).",
        "Si yaw_rate_dps y yaw_rate_enc_dps no coinciden, las ruedas patinan.",
        "gyro_z_dps: giro crudo del giroscopio sin bias (más limpio que derivar el yaw).",
        "ref_l_mm_s, ref_r_mm_s: referencia de velocidad de cada rueda (solo con PI de ruedas).",
        "",
        "Repeticiones:",
    ]
    for r in reps:
        lines.append(f"  {r['rep']:>2}: {r['n']} muestras, {END_REASON.get(r['reason'], r['reason'])}, "
                     f"{r['file']}")
    lines += ["", "MATLAB:", "  T = readtable('todas.csv'); r1 = T(T.rep == 1, :);",
              "  data = iddata(r1.vel_l_mm_s, r1.pwm_l_pct, 0.01);"
              if not cfg.closed else "  data = iddata(r1.gyro_z_dps, (r1.ref_r_mm_s - r1.ref_l_mm_s)/2, 0.01);"]
    (folder / "info.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
