"""STM32 simulada para el modo demo (no se usa con hardware real).

Simula dos cosas a la vez, igual que hará el firmware:
  - el lazo de control r/y/u (planta de 1er orden + PI, mientras llega el modelo real),
  - el robot diferencial en una pista con paredes: encoders, IMU y 4 ultrasónicos,
    modo manual, evasión de obstáculos y rutinas guardadas en "la STM32".
"""
from __future__ import annotations

import math
import random

from . import ident as ID
from .nav import STATE_CODE, NavParams, PathFollower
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


# Contorno real del robot (m, marco del robot): de la punta de las ruedas delanteras
# a la cola, con el ancho de las ruedas. Las colisiones se revisan en estos puntos.
_F, _B, _H = 0.052, -0.254, 0.108
PERIM = ([(_F, -_H + 2 * _H * k / 6) for k in range(7)] + [(_B, -_H + 2 * _H * k / 6) for k in range(7)]
         + [(_B + (_F - _B) * k / 8, _H) for k in range(1, 8)] + [(_B + (_F - _B) * k / 8, -_H) for k in range(1, 8)])

DEFAULT_SEED = 7
BOXES = make_track(DEFAULT_SEED)
WALLS = make_walls(BOXES)


def sonar(x, y, ang, walls, half_deg=12.0, rays=5, max_d=4.0):
    """HC-SR04: devuelve el eco más cercano dentro de su cono (≈ ±15°)."""
    best = max_d
    for k in range(rays):
        a = ang + math.radians(-half_deg + 2 * half_deg * k / (rays - 1))
        best = min(best, ray_cast(x, y, a, walls, max_d))
    return best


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
        self.path: list[tuple[float, float]] = []
        self.nav: PathFollower | None = None
        self.tel_order = ["FL", "FR", "L", "R"]   # qué sensor va en d1..d4 (SIM,USPOS)
        self.nav_origin = (0.0, 0.0, 0.0)
        self._nav_last = None
        self._nav_t = 0.0
        # identificación (I,…): ruedas de 1er orden con zona muerta
        self.id_u: list[float] | None = None
        self.id_log: list[tuple[int, int, int, int]] = []
        self.id_state = 0
        self.id_reason = 0
        self.id_acc = 0.0
        self.id_vl = self.id_vr = 0.0
        self.id_el = self.id_er = 0.0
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
                self._nav_stop(False)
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
            if c == "W" and len(parts) >= 2:
                sub = parts[1].upper()
                if sub == "C":
                    self.path.clear()
                    self._nav_stop(False)
                    return "OK ruta borrada"
                if sub == "A" and len(parts) >= 4:
                    if len(self.path) >= 200:
                        return "ERR ruta llena (200)"
                    self.path.append((float(parts[2]) / 1000, float(parts[3]) / 1000))
                    return None
                if sub == "R":
                    if len(self.path) < 2:
                        return "ERR ruta vacia"
                    v = float(parts[2]) if len(parts) >= 3 else 0.5
                    self.nav_origin = (self.px, self.py, self.pth)
                    self.nav = PathFollower(self.path, self.geom.v_max, self.geom.w_max,
                                            NavParams(v_cruise=v, d_stop=self.params["d_stop"],
                                                      d_slow=self.params["d_slow"],
                                                      side_min=self.params.get("us_side_min", 15.0)))
                    self._nav_last = None
                    return f"OK ruta {len(self.path)} puntos v={v:g}"
                if sub == "X":
                    self._nav_stop(False)
                    return "OK ruta abortada"
            if c == "SIM" and len(parts) >= 6 and parts[1].upper() == "USPOS":
                self.tel_order = [p.strip().upper() for p in parts[2:6]]
                return "OK sensores " + ",".join(self.tel_order)
            if c == "SIM" and len(parts) >= 3 and parts[1].upper() == "TRACK":
                self.set_track(int(float(parts[2])))
                self.enc_l = self.enc_r = 0.0
                return f"OK pista {self.seed} ({len(self.boxes)} obstaculos)"
            if c == "?":
                return "INFO,beatrix-demo fw=sim-2 segs_max=128"
            if c == "I" and len(parts) >= 2:
                return self._ident_cmd(parts)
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
            d = sonar(sx, sy, self.pth + math.radians(sp.angle_deg), self.walls)
            d = d * 100 + random.gauss(0, 0.4)
            out.append(min(400.0, max(2.0, d)))
        return out

    def _nav_stop(self, arrived: bool) -> None:
        if self.nav is not None:
            self.events.append(f"WE,{1 if arrived else 0}")
        self.nav = None

    def _nav_cmd(self, dt: float) -> tuple[float, float]:
        ox, oy, oth = self.nav_origin
        c, s = math.cos(-oth), math.sin(-oth)
        x = c * (self.px - ox) - s * (self.py - oy)
        y = s * (self.px - ox) + c * (self.py - oy)
        v, w = self.nav.step(x, y, self.pth - oth, self.distances(), dt)
        code = STATE_CODE[self.nav.state]
        self._nav_t += dt
        key = (self.nav.idx, code)
        if key != self._nav_last and (self._nav_t > 0.2 or (self._nav_last and code != self._nav_last[1])):
            self.events.append(f"WS,{self.nav.idx},{code}")
            self._nav_last = key
            self._nav_t = 0.0
        if self.nav.state in ("done", "blocked"):
            self._nav_stop(self.nav.state == "done")
            return 0.0, 0.0
        return v, w

    def _drive_cmd(self, dt: float) -> tuple[float, float]:
        if self.nav is not None:
            return self._nav_cmd(dt)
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

    # ------------------------------------------------ identificación (I,…)
    def _ident_cmd(self, parts: list[str]) -> str | None:
        sub = parts[1].upper()
        a = [float(x) for x in parts[2:] if x]
        if sub == "S":
            if self.id_state == 1:
                return "IDX,ya hay una prueba corriendo"
            if a and int(a[0]) == ID.STEP and len(a) >= 7:
                cfg = ID.IdentConfig(type=ID.STEP, u0=a[1], x=a[2], pre_ms=int(a[3]), hold_ms=int(a[4]),
                                     post_ms=int(a[5]))
            elif a and int(a[0]) == ID.PRBS and len(a) >= 12:
                cfg = ID.IdentConfig(type=ID.PRBS, u0=a[1], lo=a[2], hi=a[3], pre_ms=int(a[4]),
                                     bit_ms=int(a[5]), order=int(a[6]), periods=int(a[7]),
                                     binary=a[8] > 0.5, seed=int(a[9]), post_ms=int(a[10]))
            elif a and int(a[0]) == ID.FISHHOOK and len(a) >= 11:
                cfg = ID.IdentConfig(type=ID.FISHHOOK, base=a[1], d1=a[2], d2=a[3], pre_ms=int(a[4]),
                                     ramp_ms=int(a[5]), dwell_ms=int(a[6]), hold_ms=int(a[7]),
                                     post_ms=int(a[8]), direction=-1 if a[9] < 0 else 1)
            elif a and int(a[0]) == ID.DLC and len(a) >= 9:
                cfg = ID.IdentConfig(type=ID.DLC, base=a[1], amp=a[2], period_ms=int(a[3]),
                                     gap_ms=int(a[4]), pre_ms=int(a[5]), post_ms=int(a[6]),
                                     direction=-1 if a[7] < 0 else 1)
            else:
                return "IDX,I,S: faltan valores"
            npar = {ID.STEP: 7, ID.PRBS: 12, ID.FISHHOOK: 11, ID.DLC: 9}[cfg.type]
            cfg.closed = len(a) > npar and a[npar] > 0.5
            err = cfg.check()
            if err:
                return "IDX," + err
            self.id_closed = cfg.closed
            ul, ur = ID.generate(cfg)
            self.id_u = list(zip(ul.tolist(), ur.tolist()))
            self.id_log, self.id_state, self.id_acc = [], 1, 0.0
            self.id_vl = self.id_vr = self.id_el = self.id_er = self.id_yaw = 0.0
            return f"IDS,{cfg.total_ms()}"
        if sub == "A":
            if self.id_state == 1:
                self._ident_finish(1)
            return None
        if sub == "Q":
            return f"IDQ,{self.id_state},{len(self.id_log)}"
        if sub == "D":
            if self.id_state != 2:
                return "IDX,no hay datos de identificacion"
            n = len(self.id_log)
            nb = (n + ID.BLOCK - 1) // ID.BLOCK
            blocks = [int(a[0])] if a else list(range(nb))
            if not a:
                self.events.append(f"IDH,{n},{ID.TICK_MS},{self.id_reason}")
            for b in blocks:
                k0, k1 = b * ID.BLOCK, min(n, (b + 1) * ID.BLOCK)
                prev = self.id_log[k0 - 1] if k0 else None
                s, cs = ID.encode(self.id_log[k0:k1], prev)
                if random.random() < 0.03 and not a:      # demo: a veces se pierde un bloque
                    continue
                self.events.append(f"IDB,{b},{s},{cs:02X}")
            self.events.append(f"IDE,{nb}")
            return None
        return "IDX,usa I,S I,A I,D o I,Q"

    def _ident_finish(self, reason: int) -> None:
        self.id_state, self.id_reason = 2, reason
        self.events.append(f"IDF,{len(self.id_log)},{reason}")

    def _ident_step(self, dt: float) -> None:
        self.id_acc += dt
        while self.id_state == 1 and self.id_acc >= ID.TICK_MS / 1000:
            self.id_acc -= ID.TICK_MS / 1000
            k = len(self.id_log)
            if k >= len(self.id_u):
                self._ident_finish(0)
                return
            h = ID.TICK_MS / 1000

            def target(p, gain):                         # zona muerta de 12 %, 650 mm/s a tope
                pct = p / ID.PWM_MAX * 100
                if abs(pct) < 12:
                    return 0.0
                return math.copysign((abs(pct) - 12) / 88 * gain, pct)
            if getattr(self, "id_closed", False):        # con PI: sigue la referencia más rápido
                rl, rr = self.id_u[k][0] * 6.0, self.id_u[k][1] * 6.0
                self.id_vl += h * (rl - self.id_vl) / 0.08
                self.id_vr += h * (rr - self.id_vr) / 0.08
                raw_l = int(max(-999, min(999, round((abs(rl) / 650 * 88 + 12) * 9.99 * (1 if rl >= 0 else -1))))) if rl else 0
                raw_r = int(max(-999, min(999, round((abs(rr) / 620 * 88 + 12) * 9.99 * (1 if rr >= 0 else -1))))) if rr else 0
            else:
                raw_l = int(ID.pct_to_raw(self.id_u[k][0]))
                raw_r = int(ID.pct_to_raw(self.id_u[k][1]))
                self.id_vl += h * (target(raw_l, 650) - self.id_vl) / 0.12
                self.id_vr += h * (target(raw_r, 620) - self.id_vr) / 0.14
            mm = ID.mm_per_tick(493.8, 102)
            self.id_el += self.id_vl * h / mm + random.gauss(0, 0.3)
            self.id_er += self.id_vr * h / mm + random.gauss(0, 0.3)
            # las ruedas traseras patinan: el robot gira ~70 % de lo que dicen los encoders
            rate = math.degrees(0.6 * (self.id_vr - self.id_vl) / 197.1)
            self.id_yaw += rate * h + random.gauss(0, 0.02)
            gz = max(-2047, min(2047, round((rate + random.gauss(0, 1.5)) * 4)))
            self.id_log.append((raw_l, raw_r, int(self.id_el), int(self.id_er), int(round(self.id_yaw * 100)), gz))

    def step(self, dt: float) -> tuple[float, float, float]:
        self.t += dt
        if self.id_state == 1:
            self._ident_step(dt)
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
        # las ruedas patinan al girar: giran como si la vía fuera track_odo (lo que miden los encoders)
        tr = g.track_odo if g.track_odo > 0 else g.track
        vl = (v * g.v_max - w * g.w_max * tr / 2)
        vr = (v * g.v_max + w * g.w_max * tr / 2)
        self._last_vw = (v, w)
        lag = min(1.0, dt / 0.3)          # las ruedas tardan ~0.3 s (como la planta identificada)
        pl, pr = getattr(self, "_last_wheels", (0.0, 0.0))
        self._last_wheels = (pl + (vl - pl) * lag, pr + (vr - pr) * lag)
        ds, dth = (vl + vr) / 2 * dt, (vr - vl) / tr * dt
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

    def _clearance(self, x, y, th) -> float:
        c, s = math.cos(th), math.sin(th)
        d = 9.0
        for px, py in PERIM:
            wx, wy = x + c * px - s * py, y + s * px + c * py
            d = min(d, ARENA_W / 2 - abs(wx), ARENA_H / 2 - abs(wy))
            for cx, cy, w, h in self.boxes:
                dx = abs(wx - cx) - w / 2
                dy = abs(wy - cy) - h / 2
                d = min(d, math.hypot(max(dx, 0.0), max(dy, 0.0)) if (dx > 0 or dy > 0) else max(dx, dy))
        return d

    def _free(self, x, y, th) -> bool:
        return self._clearance(x, y, th) >= 0

    def loop_line(self, t: float, r: float, y: float, u: float) -> str:
        """Línea C,… como la del firmware. En Automático usa el lazo PI de la demo (r en m/s
        → mm/s); si no, lo que se le pide a cada rueda y lo que hace el robot simulado."""
        vmax = 600.0
        if self.mode == 0:
            rl = rr = r * 100.0
            yl, yr = y * 100.0 + random.gauss(0, 2), y * 100.0 + random.gauss(0, 2)
            ul = ur = u / self.umax * 100.0
            g, gr = random.gauss(0, 0.5), 0.0
        else:
            v, w = getattr(self, "_last_vw", (0.0, 0.0))
            rl, rr = (v - w) * vmax, (v + w) * vmax
            vl, vr = getattr(self, "_last_wheels", (0.0, 0.0))
            yl, yr = vl * 1000.0, vr * 1000.0
            ul, ur = (v - w) * 100.0, (v + w) * 100.0
            tr = self.geom.track_odo if self.geom.track_odo > 0 else self.geom.track
            g = math.degrees((vr - vl) / tr)
            gr = math.degrees(w * self.geom.w_max)
        return "C,{:d},{:.0f},{:.0f},{:.0f},{:.0f},{:.0f},{:.0f},{:.0f},{:.0f}".format(
            int(t * 1000), rl, rr, yl, yr, ul, ur, g, gr)

    def telemetry_line(self) -> str:
        by_pos = dict(zip(("FL", "FR", "L", "R"), self.distances()))
        d = [by_pos.get(code, float("nan")) for code in self.tel_order]   # d1..d4 = US1..US4
        yaw = math.degrees(self.pth) + random.gauss(0, 0.2)
        return (f"TEL,{int(self.t * 1000)},{int(self.enc_l)},{int(self.enc_r)},{yaw:.2f},"
                + ",".join(f"{x:.1f}" for x in d))

    def pop_events(self) -> list[str]:
        ev, self.events = self.events, []
        return ev
