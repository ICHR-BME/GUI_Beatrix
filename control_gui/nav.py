"""Seguir una ruta con evasión de obstáculos.

La rutina grabada se convierte en una lista de puntos (la ruta). El robot la sigue
con *pure pursuit* usando la odometría. Si un sensor frontal ve algo más cerca que
d_stop, hace un rodeo:

  1. TURN   gira en sitio hacia el lado con más espacio hasta ver libre (+ margen).
  2. SHIFT  avanza hasta quedar a `offset` metros a un lado de la ruta.
  3. BESIDE sigue una copia de la ruta desplazada `offset` hacia ese lado, mientras
            el sensor lateral siga viendo el obstáculo; cuando lo deja atrás (más el
            largo de la cola), vuelve a la ruta original.

Si mientras rodea vuelve a encontrar algo enfrente, repite con un desplazamiento
mayor. Como la ruta se sigue por posición y no por tiempo, después del rodeo el robot
regresa a ella. Esta misma lógica está en C en firmware/stm32/nav.c y la usa el
simulador del modo Demo.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

FOLLOW, TURN, SHIFT, BESIDE, DONE, BLOCKED = "follow", "turn", "shift", "beside", "done", "blocked"
PASS = SHIFT  # compatibilidad
STATE_CODE = {FOLLOW: 0, TURN: 1, SHIFT: 2, BESIDE: 2, DONE: 3, BLOCKED: 4}
STATE_NAME = {0: "siguiendo la ruta", 1: "esquivando: girando", 2: "esquivando: rodeando",
              3: "llegó", 4: "bloqueado"}
MAX_ONBOARD_POINTS = 800   # puntos que guarda la STM32 (CTRL_LINK_MAX_WAYPOINTS en ctrl_link.h)
REAR_MARGIN = 0.25         # m: del sensor lateral (≈10 cm detrás del eje) a la cola (≈25 cm) + holgura


def resample(points: list[tuple[float, float]], step: float = 0.05) -> list[tuple[float, float]]:
    """Puntos cada `step` m a lo largo de la polilínea (quita los repetidos)."""
    if not points:
        return []
    out = [points[0]]
    acc = 0.0
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        seg = math.hypot(x1 - x0, y1 - y0)
        if seg < 1e-9:
            continue
        d = step - acc
        while d <= seg:
            t = d / seg
            out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
            d += step
        acc = seg - (d - step)
    if math.hypot(out[-1][0] - points[-1][0], out[-1][1] - points[-1][1]) > 1e-6:
        out.append(points[-1])
    return out


def _rdp(pts: list[tuple[float, float]], tol: float) -> list[tuple[float, float]]:
    """Ramer–Douglas–Peucker iterativo: deja las esquinas."""
    if len(pts) < 3:
        return list(pts)
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        (x0, y0), (x1, y1) = pts[i], pts[j]
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy)
        best, k = -1.0, -1
        for m in range(i + 1, j):
            px, py = pts[m]
            d = (abs(dy * (px - x0) - dx * (py - y0)) / L) if L > 1e-9 else math.hypot(px - x0, py - y0)
            if d > best:
                best, k = d, m
        if k >= 0 and best > tol:
            keep[k] = True
            stack += [(i, k), (k, j)]
    return [p for p, kp in zip(pts, keep) if kp]


def onboard_points(pts: list[tuple[float, float]], max_n: int = MAX_ONBOARD_POINTS
                   ) -> tuple[list[tuple[float, float]], float]:
    """Puntos para la STM32: las esquinas exactas (RDP, 2 cm) y, entre ellas, puntos cada
    `step` m. step = 5 cm en rutas cortas, hasta 25 cm en las largas, y más si no caben en
    `max_n` (una vuelta de 150 m queda cada ~25 cm en unos 600 puntos)."""
    corners = _rdp(resample(pts, 0.02), 0.02) if len(pts) > 2 else list(pts)
    length = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(corners, corners[1:]))
    step = max(0.05, min(0.25, length / 200.0))

    def build(st):
        out = [corners[0]]
        for (x0, y0), (x1, y1) in zip(corners, corners[1:]):
            seg = math.hypot(x1 - x0, y1 - y0)
            k = max(1, int(math.ceil(seg / st - 1e-9)))
            out += [(x0 + (x1 - x0) * i / k, y0 + (y1 - y0) * i / k) for i in range(1, k + 1)]
        return out

    out = build(step)
    while len(out) > max_n:
        step *= 1.1
        out = build(step)
    return out, step


def path_from_pose_log(path: list[list[float]]) -> list[tuple[float, float]]:
    """Ruta medida al grabar ([t, x, y, th] en el marco de la odometría) llevada al
    marco del inicio de la rutina (x adelante, y izquierda)."""
    if not path:
        return []
    _, x0, y0, th0 = path[0][:4]
    c, s = math.cos(-th0), math.sin(-th0)
    return [(c * (p[1] - x0) - s * (p[2] - y0), s * (p[1] - x0) + c * (p[2] - y0)) for p in path]


def _wrap(a: float) -> float:
    return math.atan2(math.sin(a), math.cos(a))


@dataclass
class NavParams:
    v_cruise: float = 0.5      # 0–1, fracción de v_max
    d_stop: float = 25.0       # cm
    d_slow: float = 50.0       # cm
    lookahead: float = 0.25    # m
    goal_tol: float = 0.08     # m
    goal_tol_avoid: float = 0.35  # m: si hay un obstáculo junto a la meta, basta con llegar a esto
    offset: float = 0.35       # m: separación del rodeo respecto a la ruta
    offset_step: float = 0.2   # m extra cada vez que se vuelve a topar durante el rodeo
    turn_w: float = 0.6        # 0–1, giro en sitio durante la evasión
    turn_extra: float = 20.0   # grados que sigue girando después de ver libre (margen)
    max_avoid_s: float = 15.0  # s seguidos esquivando sin volver a la ruta -> bloqueado
    reuse_side: bool = True    # si se topa otra vez con lo mismo al volver, rodea por el mismo lado
    shift_cap: float = 0.8     # m máximos que avanza al separarse de la ruta
    side_min: float = 15.0     # cm: lecturas laterales más cerca que esto son el propio robot (se ignoran)


class PathFollower:
    """Pose (m, rad) y distancias (cm: FL, FR, L, R) entran; (v, w) en [-1, 1] salen."""

    def __init__(self, waypoints: list[tuple[float, float]], v_max: float, w_max: float,
                 params: NavParams | None = None) -> None:
        self.wp = list(waypoints)
        self.v_max = max(1e-3, v_max)
        self.w_max = max(1e-3, w_max)
        self.p = params or NavParams()
        self.idx = 0
        self.state = FOLLOW if len(self.wp) >= 2 else DONE
        self.side = 1.0            # lado del rodeo: +1 izquierda, -1 derecha
        self.cur_offset = 0.0
        self.turn_t = 0.0
        self.th_turn0 = 0.0
        self.clear_at: float | None = None
        self.seen_obstacle = False
        self.clear_from: tuple[float, float] | None = None
        self.beside_from = (0.0, 0.0)
        self.avoid_t = 0.0
        self.best_idx = 0
        self.last_hit_idx = -999
        self.last_offset = 0.0
        self.shift_from = (0.0, 0.0)
        self.avoids = 0
        self.target = self.wp[0] if self.wp else (0.0, 0.0)

    @property
    def progress(self) -> float:
        return self.idx / max(1, len(self.wp) - 1)

    # ---------------------------------------------------------------- utilidades
    def _nearest_ahead(self, x: float, y: float, window: int = 60) -> int:
        best, bi = 1e9, self.idx
        for i in range(self.idx, min(len(self.wp), self.idx + window)):
            d = (self.wp[i][0] - x) ** 2 + (self.wp[i][1] - y) ** 2
            if d < best:
                best, bi = d, i
        return bi

    def _normal(self, i: int) -> tuple[float, float]:
        a = self.wp[max(0, i - 1)]
        b = self.wp[min(len(self.wp) - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1.0
        return -dy / n, dx / n                     # normal a la izquierda

    def _point(self, i: int, offset: float) -> tuple[float, float]:
        nx, ny = self._normal(i)
        return self.wp[i][0] + nx * offset, self.wp[i][1] + ny * offset

    def _pursue(self, x, y, th, offset, l, r, front, slow=1.0) -> tuple[float, float]:
        """Pure pursuit sobre la ruta (desplazada `offset` m a la izquierda)."""
        p = self.p
        ti = self.idx
        while ti < len(self.wp) - 1:
            tx, ty = self._point(ti, offset)
            if math.hypot(tx - x, ty - y) >= p.lookahead:
                break
            ti += 1
        tx, ty = self._point(ti, offset)
        self.target = (tx, ty)
        alpha = _wrap(math.atan2(ty - y, tx - x) - th)
        if abs(alpha) > math.radians(60):          # muy desviado
            wn = max(-1.0, min(1.0, 1.5 * alpha / math.pi))
            if min(l, r) < p.d_slow:               # algo al costado: no girar en sitio (la cola barre)
                return 0.3 * p.v_cruise, math.copysign(0.35, wn)
            return 0.0, wn
        v = p.v_cruise * self.v_max * slow
        if front < p.d_slow:                       # obstáculo a la vista: más despacio
            v *= max(0.35, (front - p.d_stop) / max(1.0, p.d_slow - p.d_stop))
        ld = max(1e-3, math.hypot(tx - x, ty - y))
        w = v * 2.0 * math.sin(alpha) / ld          # pure pursuit, igual que control.c [5]
        if abs(alpha) < math.radians(3):            # casi alineado: derecho (sin zigzag por la zona muerta)
            w = 0.0
        vn, wn = v / self.v_max, w / self.w_max
        if abs(wn) > 1.0:
            vn, wn = vn / abs(wn), math.copysign(1.0, wn)
        return vn, wn

    def _start_turn(self, x, y, th, fl, fr, l, r) -> tuple[float, float]:
        p = self.p
        if self.state == FOLLOW:
            self.best_idx = self.idx
            if p.reuse_side and self.avoids and self.idx - self.last_hit_idx < 25:
                # se topó otra vez con lo mismo al volver: mismo lado, rodeo más abierto
                self.cur_offset = self.last_offset + p.offset_step
            else:
                self.side = 1.0 if (l + fl) >= (r + fr) - 1.0 else -1.0  # empate (±1 cm): izquierda
                self.cur_offset = p.offset
            self.last_hit_idx = self.idx
            self.avoids += 1
        else:                                       # se volvió a topar durante el rodeo
            self.cur_offset += p.offset_step
        self.last_offset = self.cur_offset
        self.state = TURN
        self.turn_t = 0.0
        self.th_turn0 = th
        self.clear_at = None
        return 0.0, p.turn_w * self.side

    # ---------------------------------------------------------------- paso
    def step(self, x: float, y: float, th: float, dist_cm, dt: float) -> tuple[float, float]:
        if self.state in (DONE, BLOCKED):
            return 0.0, 0.0
        fl, fr, l, r = [d if (d is not None and math.isfinite(d)) else 400.0 for d in dist_cm]
        p = self.p
        # un lateral que lee menos que side_min casi siempre ve una rueda o el chasis: sin ese
        # filtro la regla «costado pegado: derecho» deja al robot sin poder girar nunca
        if l < p.side_min:
            l = 400.0
        if r < p.side_min:
            r = 400.0
        front = min(fl, fr)

        if self.state == FOLLOW:
            self.idx = self._nearest_ahead(x, y)
            gx, gy = self.wp[-1]
            if self.idx >= len(self.wp) - 6 and math.hypot(gx - x, gy - y) < p.goal_tol:
                self.state = DONE
                return 0.0, 0.0
            if front < p.d_stop:
                return self._start_turn(x, y, th, fl, fr, l, r)
            self.avoid_t = 0.0
            vn, wn = self._pursue(x, y, th, 0.0, l, r, front)
            if min(l, r) < 0.8 * p.d_stop:         # costado pegado: derecho (girar barre la cola)
                wn = 0.0
            return vn, wn

        # -------- rodeo
        self.avoid_t += dt
        if self.avoid_t > p.max_avoid_s:
            self.state = BLOCKED
            return 0.0, 0.0
        obst_side = r if self.side > 0 else l      # rodeando por la izq. -> obstáculo a la der.

        if self.state == TURN:
            # Girar en sitio mueve la cola hacia el lado contrario al giro; si ese costado
            # va pegado a algo y el otro no, conviene girar hacia el otro lado.
            swing = l if self.side < 0 else r
            other = r if self.side < 0 else l
            if swing < 0.6 * p.d_stop and other > swing + 10:
                self.side = -self.side
                self.turn_t = 0.0
                self.clear_at = None
                self.th_turn0 = th                  # medir el giro desde aquí, no desde el inicio
            self.turn_t += dt
            turned = abs(_wrap(th - self.th_turn0))
            if front > p.d_slow and self.clear_at is None:
                self.clear_at = turned
            if self.clear_at is not None and turned >= self.clear_at + math.radians(p.turn_extra):
                self.state = SHIFT
                self.seen_obstacle = False
                self.shift_from = (x, y)
                return 0.0, 0.0
            if self.turn_t > 3.5:                  # no se libera hacia ese lado: prueba el otro
                self.side = -self.side
                self.turn_t = 0.0
                self.clear_at = None
                self.th_turn0 = th
            return 0.0, p.turn_w * self.side

        if front < p.d_stop:
            return self._start_turn(x, y, th, fl, fr, l, r)

        # distancia con signo a la ruta (positiva hacia el lado del rodeo)
        self.idx = self._nearest_ahead(x, y, window=120)
        gx, gy = self.wp[-1]
        if self.idx >= len(self.wp) - 3 and math.hypot(gx - x, gy - y) < p.goal_tol_avoid:
            self.state = DONE                       # la meta está tapada: llegar cerca cuenta
            return 0.0, 0.0
        if self.idx > self.best_idx + 2:            # avanza sobre la ruta: no está atorado
            self.best_idx = self.idx
            self.avoid_t = 0.0
        nx, ny = self._normal(self.idx)
        lateral = ((x - self.wp[self.idx][0]) * nx + (y - self.wp[self.idx][1]) * ny) * self.side

        if self.state == SHIFT:
            moved = math.hypot(x - self.shift_from[0], y - self.shift_from[1])
            if lateral >= self.cur_offset - 0.05 or moved > p.shift_cap:
                self.state = BESIDE
                self.beside_from = (x, y)
                self.clear_from = None
            return 0.6 * p.v_cruise, 0.0           # derecho, alejándose de la ruta

        # BESIDE: sigue la ruta desplazada mientras el obstáculo va al costado
        if obst_side < 1.6 * p.d_slow:
            self.seen_obstacle = True
            self.clear_from = None
        elif self.clear_from is None:
            self.clear_from = (x, y)
        gone = self.clear_from is not None and \
            math.hypot(x - self.clear_from[0], y - self.clear_from[1]) >= REAR_MARGIN
        traveled = math.hypot(x - self.beside_from[0], y - self.beside_from[1])
        if (self.seen_obstacle and gone) or (not self.seen_obstacle and traveled > 0.6):
            self.state = FOLLOW                    # libre: de regreso a la ruta
            return self._pursue(x, y, th, 0.0, l, r, front)
        vn, wn = self._pursue(x, y, th, self.side * self.cur_offset, l, r, front, slow=0.7)
        if obst_side < 0.5 * p.d_stop:             # muy pegado al obstáculo: derecho
            wn = 0.0
        return vn, wn
