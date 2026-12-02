"""Planta simulada para el modo demo (no se usa con hardware real)."""
from __future__ import annotations

import random


class DemoPlant:
    """G(s) = K / (tau s + 1) con control PI y saturación en u."""

    def __init__(self, K: float = 2.0, tau: float = 0.6, kp: float = 1.2,
                 ki: float = 2.5, umax: float = 5.0) -> None:
        self.K, self.tau, self.kp, self.ki, self.umax = K, tau, kp, ki, umax
        self.r = 1.0
        self.y = 0.0
        self.integ = 0.0
        self.manual = False
        self.v = 0.0
        self.w = 0.0

    def command(self, msg: str) -> str | None:
        parts = msg.strip().split(",")
        c = parts[0].upper() if parts else ""
        try:
            if c == "R" and len(parts) >= 2:
                self.r = float(parts[1])
                return f"OK ref={self.r:g}"
            if c == "M" and len(parts) >= 2:
                self.manual = parts[1].strip() == "1"
                self.integ = 0.0
                return "OK modo manual" if self.manual else "OK modo auto"
            if c == "D" and len(parts) >= 3:
                self.v, self.w = float(parts[1]), float(parts[2])
                return None
            if c == "S":
                self.v = self.w = 0.0
                self.integ = 0.0
                return "OK stop"
        except ValueError:
            return f"ERR {msg.strip()}"
        return f"ERR comando desconocido: {msg.strip()}"

    def step(self, dt: float) -> tuple[float, float, float]:
        if self.manual:
            u = self.v * self.umax
            r = float("nan")
        else:
            e = self.r - self.y
            u_unsat = self.kp * e + self.ki * self.integ
            u = max(-self.umax, min(self.umax, u_unsat))
            if u == u_unsat:  # anti-windup simple
                self.integ += e * dt
            r = self.r
        self.y += dt * (self.K * u - self.y) / self.tau
        y_meas = self.y + random.gauss(0, 0.004)
        return r, y_meas, u
