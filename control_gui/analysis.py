"""Buffer de datos y métricas de respuesta al escalón."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


class DataBuffer:
    """Arreglos t, r, y, u con capacidad fija (descarta lo más viejo)."""

    def __init__(self, capacity: int = 300_000) -> None:
        self.cap = capacity
        self.t = np.empty(capacity)
        self.r = np.empty(capacity)
        self.y = np.empty(capacity)
        self.u = np.empty(capacity)
        self.n = 0

    def clear(self) -> None:
        self.n = 0

    def extend(self, t, r, y, u) -> None:
        k = len(t)
        if k == 0:
            return
        if k >= self.cap:
            t, r, y, u = t[-self.cap:], r[-self.cap:], y[-self.cap:], u[-self.cap:]
            k = self.cap
        if self.n + k > self.cap:
            keep = self.cap - k
            for a in (self.t, self.r, self.y, self.u):
                a[:keep] = a[self.n - keep:self.n]
            self.n = keep
        sl = slice(self.n, self.n + k)
        self.t[sl], self.r[sl], self.y[sl], self.u[sl] = t, r, y, u
        self.n += k

    def view(self, window_s: float | None = None):
        n = self.n
        if n == 0:
            e = np.empty(0)
            return e, e, e, e
        i0 = 0
        if window_s:
            i0 = int(np.searchsorted(self.t[:n], self.t[n - 1] - window_s))
        s = slice(i0, n)
        return self.t[s], self.r[s], self.y[s], self.u[s]


@dataclass
class StepMetrics:
    r0: float
    r1: float
    overshoot_pct: float | None
    rise_time: float | None
    settling_time: float | None
    ess: float | None
    t_step: float


def last_step_metrics(t, r, y, min_samples: int = 20, band: float = 0.02) -> StepMetrics | None:
    """Métricas del último cambio de referencia dentro de los datos dados."""
    if len(t) < min_samples:
        return None
    rv = np.where(np.isfinite(r), r, np.nan)
    d = np.abs(np.diff(rv))
    scale = max(1e-9, np.nanmax(np.abs(rv)) if np.any(np.isfinite(rv)) else 1.0)
    idx = np.where(d > 1e-6 * scale + 1e-9)[0]
    if len(idx) == 0:
        return None
    k = int(idx[-1]) + 1
    r0, r1 = rv[k - 1], rv[k]
    if not (np.isfinite(r0) and np.isfinite(r1)) or len(t) - k < min_samples:
        return None
    ts_, ys = t[k:] - t[k], y[k:]
    ok = np.isfinite(ys)
    ts_, ys = ts_[ok], ys[ok]
    if len(ys) < min_samples:
        return None
    dr = r1 - r0
    y0 = y[k - 1] if np.isfinite(y[k - 1]) else r0
    span = r1 - y0 if abs(r1 - y0) > 1e-9 else dr
    norm = (ys - y0) / span  # 0 -> 1

    peak = np.max(norm)
    overshoot = max(0.0, (peak - 1.0) * 100.0)

    rise = None
    i10 = np.argmax(norm >= 0.1) if np.any(norm >= 0.1) else None
    i90 = np.argmax(norm >= 0.9) if np.any(norm >= 0.9) else None
    if i10 is not None and i90 is not None and i90 >= i10:
        rise = float(ts_[i90] - ts_[i10])

    outside = np.where(np.abs(norm - 1.0) > band)[0]
    settle = None
    if len(outside) == 0:
        settle = 0.0
    elif outside[-1] < len(norm) - max(5, len(norm) // 20):
        settle = float(ts_[outside[-1] + 1])

    tail = ys[-max(5, len(ys) // 10):]
    ess = float(r1 - np.mean(tail))
    return StepMetrics(float(r0), float(r1), float(overshoot), rise, settle, ess, float(t[k]))
