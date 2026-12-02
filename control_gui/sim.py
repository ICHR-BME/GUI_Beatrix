"""STM32 simulada para el modo demo (no se usa con hardware real).

Simula dos cosas a la vez, igual que hará el firmware:
  - el lazo de control r/y/u (planta de 1er orden + PI, mientras llega el modelo real),
  - el robot diferencial en una pista con paredes: encoders, IMU y 4 ultrasónicos,
    modo manual, evasión de obstáculos y rutinas guardadas en "la STM32".
"""
from __future__ import annotations

import math
import random

from .robot import RobotGeometry

# Pista de prueba (m): rectángulo de 4 x 3 m con tres cajas.
ARENA_W, ARENA_H = 4.0, 3.0


def _box(cx, cy, w, h):
    x0, x1, y0, y1 = cx - w / 2, cx + w / 2, cy - h / 2, cy + h / 2
    return [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]


START_POSE = (-1.4, 0.9, 0.0)


def make_track(seed: int | None) -> list[tuple[float, float, float, float]]:
    """Obstáculos aleatorios (cx, cy, ancho, alto) en m, como en la pista real.

    Deja libre la zona de salida y no encima uno de otro. Con la misma semilla
    sale la misma pista (la GUI y el simulador la generan por separado)."""
    rnd = random.Random(seed)
    boxes: list[tuple[float, float, float, float]] = []
    n = rnd.randint(5, 8)
    tries = 0
    while len(boxes) < n and tries < 500:
        tries += 1
        w, h = rnd.uniform(0.15, 0.45), rnd.uniform(0.15, 0.45)
        cx = rnd.uniform(-ARENA_W / 2 + w / 2 + 0.1, ARENA_W / 2 - w / 2 - 0.1)
        cy = rnd.uniform(-ARENA_H / 2 + h / 2 + 0.1, ARENA_H / 2 - h / 2 - 0.1)
        if math.hypot(cx - START_POSE[0], cy - START_POSE[1]) < 0.65:
            continue
        if any(abs(cx - bx) < (w + bw) / 2 + 0.35 and abs(cy - by) < (h + bh) / 2 + 0.35
               for bx, by, bw, bh in boxes):
            continue
        boxes.append((round(cx, 3), round(cy, 3), round(w, 3), round(h, 3)))
    return boxes


def make_walls(boxes) -> list:
    return _box(0.0, 0.0, ARENA_W, ARENA_H) + [seg for b in boxes for seg in _box(*b)]


DEFAULT_SEED = 7
BOXES = make_track(DEFAULT_SEED)
WALLS = make_walls(BOXES)


def ray_cast(x, y, ang, walls, max_d=4.0):
    dx, dy = math.cos(ang), math.sin(ang)
    best = max_d
    for (ax, ay), (bx, by) in walls:
        ex, ey = bx - ax, by - ay
        den = dx * ey - dy * ex
        if abs(den) < 1e-12:
            continue
        t = ((ax - x) * ey - (ay - y) * ex) / den
        u = ((ax - x) * dy - (ay - y) * dx) / den
        if 0 < t < best and 0 <= u <= 1:
            best = t
    return best


class DemoPlant:
    """G(s) = K / (tau s + 1) con control PI y saturación en u + robot simulado."""

    def __init__(self, K: float = 2.0, tau: float = 0.6, kp: float = 1.2,
                 ki: float = 2.5, umax: float = 5.0) -> None:
        self.K, self.tau, self.umax = K, tau, umax
        self.params = {"kp": kp, "ki": ki, "d_stop": 25.0, "d_slow": 50.0, "v_evasion": 0.5, "r_safe": 1.0}
        self.r = 1.0
        self.y = 0.0
        self.integ = 0.0
        self.mode = 0
        self.v = 0.0
        self.w = 0.0
        self.last_drive = 0.0
        self.t = 0.0
        # robot
        self.geom = RobotGeometry()
        self.px, self.py, self.pth = START_POSE
        self.enc_l = 0.0
        self.enc_r = 0.0
        self.avoid_turn = 0.0
        self.avoid_dir = 1
        self.backup = 0.0
        self.blocked_t = 0.0
        self.stuck_total = 0.0
        self.ghost = 0.0
        self.routine: list[tuple[float, float, float]] = []
        self.r_run = False
        self.r_idx = 0
        self.r_t = 0.0
        self.r_loops = 1
        self.events: list[str] = []
        self.pins: dict[str, str] = {}
        self.set_track(DEFAULT_SEED)

    def set_track(self, seed) -> None:
        self.seed = seed
        self.boxes = make_track(seed)
        self.walls = make_walls(self.boxes)
        self.px, self.py, self.pth = START_POSE
        self.backup = self.avoid_turn = self.blocked_t = self.stuck_total = self.ghost = 0.0

    # ------------------------------------------------ comandos
    def command(self, msg: str) -> str | None:
        parts = [p.strip() for p in msg.strip().split(",")]
        c = parts[0].upper() if parts else ""
        try:
            if c == "R" and len(parts) >= 2:
                self.r = float(parts[1])
                return f"OK ref={self.r:g}"
            if c == "M" and len(parts) >= 2:
                self.mode = int(float(parts[1]))
                self.integ = 0.0
                self.v = self.w = 0.0
                self.r_run = False
                return {0: "OK modo auto", 1: "OK modo manual", 2: "OK modo evasion"}.get(self.mode, "OK")
            if c == "D" and len(parts) >= 3:
                self.v, self.w = float(parts[1]), float(parts[2])
                self.last_drive = self.t
                return None
            if c == "S":
                self.v = self.w = 0.0
                self.integ = 0.0
                if self.r_run:
                    self.r_run = False
                    self.events.append("QE")
                return "OK stop"
            if c == "K" and len(parts) >= 3:
                self.params[parts[1]] = float(parts[2])
                return f"OK {parts[1]}={float(parts[2]):g}"
            if c == "P" and len(parts) >= 3:
                self.pins[parts[1]] = parts[2]
                return f"OK pin {parts[1]}={parts[2]}"
            if c == "Z":
                self.enc_l = self.enc_r = 0.0
                return "OK zero"
            if c == "SIM" and len(parts) >= 3 and parts[1].upper() == "TRACK":
                self.set_track(int(float(parts[2])))
                self.enc_l = self.enc_r = 0.0
                return f"OK pista {self.seed} ({len(self.boxes)} obstaculos)"
            if c == "?":
                return "INFO,beatrix-demo fw=sim-2 segs_max=128"
            if c == "Q" and len(parts) >= 2:
                sub = parts[1].upper()
                if sub == "C":
                    self.routine.clear()
                    self.r_run = False
                    return "OK rutina borrada"
                if sub == "A" and len(parts) >= 5:
                    if len(self.routine) >= 128:
                        return "ERR rutina llena (128)"
                    self.routine.append((float(parts[2]), float(parts[3]), float(parts[4]) / 1000))
                    return None
                if sub == "R":
                    self.r_loops = int(float(parts[2])) if len(parts) >= 3 else 1
                    self.r_run = bool(self.routine)
                    self.r_idx, self.r_t = 0, 0.0
                    if self.r_run:
                        self.events.append("QS,0")
                    return f"OK rutina {len(self.routine)} segs x{self.r_loops}"
                if sub == "X":
                    self.r_run = False
                    self.events.append("QE")
                    return "OK rutina abortada"
        except ValueError:
            return f"ERR {msg.strip()}"
        return f"ERR comando desconocido: {msg.strip()}"

    # ------------------------------------------------ simulación
    def distances(self) -> list[float]:
        out = []
        c, s = math.cos(self.pth), math.sin(self.pth)
        for sp in self.geom.sensors:
            sx = self.px + c * sp.x - s * sp.y
            sy = self.py + s * sp.x + c * sp.y
            d = ray_cast(sx, sy, self.pth + math.radians(sp.angle_deg), self.walls)
            d = d * 100 + random.gauss(0, 0.4)
            out.append(min(400.0, max(2.0, d)))
        return out

    def _drive_cmd(self, dt: float) -> tuple[float, float]:
        if self.r_run and self.params.get("r_safe", 0) and self.mode != 0:
            fl, fr = self.distances()[:2]
            if min(fl, fr) < self.params["d_stop"]:  # obstáculo: la rutina espera
                return 0.0, 0.0
        if self.r_run:
            v, w, dur = self.routine[self.r_idx]
            self.r_t += dt
            if self.r_t >= dur:
                self.r_t -= dur
                self.r_idx += 1
                if self.r_idx >= len(self.routine):
                    self.r_loops -= 1
                    self.r_idx = 0
                    if self.r_loops <= 0:
                        self.r_run = False
                        self.events.append("QE")
                        return 0.0, 0.0
                self.events.append(f"QS,{self.r_idx}")
            return v, w
        if self.mode == 1:
            if self.t - self.last_drive > 0.5:  # watchdog
                return 0.0, 0.0
            return self.v, self.w
        if self.mode == 2:
            return self._avoid(dt)
        return 0.0, 0.0

    def _avoid(self, dt: float) -> tuple[float, float]:
        d = self.distances()
        fl, fr, l, r = d
        front = min(fl, fr)
        stop, slow = self.params["d_stop"], self.params["d_slow"]
        vmax = self.params["v_evasion"]
        if self.backup > 0:  # atascado (los encoders no avanzan): reversa y luego gira
            self.backup -= dt
            if self.blocked_t > 0.1:  # tampoco puede ir para atrás: solo girar
                self.backup = 0.0
            if self.backup <= 0:
                self.blocked_t = 0.0
                self.avoid_dir = 1 if l > r else -1
                self.avoid_turn = 0.5
            return -0.4, 0.0
        if self.blocked_t > 0.3:
            self.blocked_t = 0.0
            self.backup = 0.4
            return -0.4, 0.0
        if self.avoid_turn > 0:
            self.avoid_turn -= dt
            return 0.0, 0.8 * self.avoid_dir
        if front < stop:
            self.avoid_dir = 1 if l + fl > r + fr else -1
            self.avoid_turn = 0.35 + random.random() * 0.3
            return 0.0, 0.8 * self.avoid_dir
        v = vmax if front > slow else vmax * (front - stop) / (slow - stop)
        w = 0.0
        if l < stop * 0.8:
            w = -0.3
        elif r < stop * 0.8:
            w = 0.3
        return max(0.1, v), w

    def step(self, dt: float) -> tuple[float, float, float]:
        self.t += dt
        # lazo de control r/y/u (demo)
        if self.mode == 0:
            e = self.r - self.y
            u_unsat = self.params["kp"] * e + self.params["ki"] * self.integ
            u = max(-self.umax, min(self.umax, u_unsat))
            if u == u_unsat:
                self.integ += e * dt
            r = self.r
        else:
            u = 0.0
            r = float("nan")
        self.y += dt * (self.K * u - self.y) / self.tau
        y_meas = self.y + random.gauss(0, 0.004)

        # robot
        v, w = self._drive_cmd(dt)
        g = self.geom
        vl = (v * g.v_max - w * g.w_max * g.track / 2)
        vr = (v * g.v_max + w * g.w_max * g.track / 2)
        ds, dth = (vl + vr) / 2 * dt, (vr - vl) / g.track * dt
        nx = self.px + ds * math.cos(self.pth + dth / 2)
        ny = self.py + ds * math.sin(self.pth + dth / 2)
        c_new = self._clearance(nx, ny, self.pth + dth)
        if self.stuck_total > 2.0:  # demo: si lleva mucho atorado, lo deja zafarse
            self.ghost = 0.6
            self.stuck_total = 0.0
        if self.ghost > 0:
            self.ghost -= dt
        if c_new >= 0 or c_new > self._clearance(self.px, self.py, self.pth) or self.ghost > 0:
            self.px, self.py = nx, ny
            self.pth += dth
            self.enc_l += vl * dt / g.meters_per_tick
            self.enc_r += vr * dt / g.meters_per_tick
            self.blocked_t = 0.0
            if c_new >= 0:
                self.stuck_total = max(0.0, self.stuck_total - dt)
        else:
            self.stuck_total += dt
            if abs(v) > 1e-3:
                self.blocked_t += dt
        if self.mode != 0:
            u = v
        return r, y_meas, u

    BODY_R = 0.15  # el chasis se aproxima con un círculo centrado en el cuerpo

    def _clearance(self, x, y, th) -> float:
        g = self.geom
        cxb = (g.body_front + g.body_back) / 2
        bx, by = x + math.cos(th) * cxb, y + math.sin(th) * cxb
        d = min(ARENA_W / 2 - abs(bx), ARENA_H / 2 - abs(by))
        for cx, cy, w, h in self.boxes:
            dx = max(abs(bx - cx) - w / 2, 0.0)
            dy = max(abs(by - cy) - h / 2, 0.0)
            d = min(d, math.hypot(dx, dy) if (dx or dy) else -min(w / 2 - abs(bx - cx), h / 2 - abs(by - cy)))
        return d - self.BODY_R

    def _free(self, x, y, th) -> bool:
        return self._clearance(x, y, th) >= 0

    def telemetry_line(self) -> str:
        d = self.distances()
        yaw = math.degrees(self.pth) + random.gauss(0, 0.2)
        return (f"TEL,{int(self.t * 1000)},{int(self.enc_l)},{int(self.enc_r)},{yaw:.2f},"
                + ",".join(f"{x:.1f}" for x in d))

    def pop_events(self) -> list[str]:
        ev, self.events = self.events, []
        return ev
