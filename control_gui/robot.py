"""Geometría de Beatrix y odometría.

Medidas sacadas de AutonomousVehicle.STEP (SolidWorks, mm):
  - Ruedas: Ø 104.1 mm, ancho ~16 mm.
  - Eje motriz adelante: 2 motorreductores JGA25-371 iguales de 140 RPM; eje trasero con baleros (libre).
  - Vía (centro a centro de ruedas motrices): 197.1 mm. Distancia entre ejes: 202.1 mm.
  - Chasis 175 x 250 mm. Tapa encima.
  - 4 HC-SR04: dos al frente (a ±50 mm del centro) y uno en cada costado.

Marco del robot: origen en el punto medio del eje motriz, x hacia adelante,
y hacia la izquierda, ángulos en sentido antihorario. Todo en metros.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field


@dataclass
class SensorPose:
    name: str          # FL, FR, L, R
    label: str
    x: float           # m, posición de la cara del sensor
    y: float
    angle_deg: float   # hacia dónde apunta (0 = adelante, 90 = izquierda)


DEFAULT_SENSORS = [
    SensorPose("FL", "Frontal izq.", 0.0272, 0.0498, 0.0),
    SensorPose("FR", "Frontal der.", 0.0272, -0.0503, 0.0),
    SensorPose("L", "Lateral izq.", -0.1012, 0.0880, 90.0),
    SensorPose("R", "Lateral der.", -0.1012, -0.0885, -90.0),
]


@dataclass
class RobotGeometry:
    wheel_diameter: float = 0.102       # m (medido; el STEP dice 104.1 mm)
    track: float = 0.1971               # m, vía del eje motriz
    # vía efectiva para el rumbo por encoders (sin IMU): las ruedas patinan al girar y los
    # encoders cuentan más giro del que hubo. Fishhook: 2.16 vs 3.8 °/s por % → 0.197·3.8/2.16
    track_odo: float = 0.347
    wheelbase: float = 0.2021           # m
    ticks_per_rev: float = 1975.5       # cuentas por vuelta de RUEDA: 493.9 por flanco de A medido, x4 en modo encoder
    # Nominales sin carga con 140 RPM: v = 140/60 · π · 0.1041 ≈ 0.76 m/s y
    # ω = v_rueda / (vía/2) ≈ 7.7 rad/s. Con carga y batería real serán menores: mídelos.
    v_max: float = 0.7                  # m/s cuando v = 1 (medido en la prueba de escalón)
    w_max: float = 3.8                  # rad/s cuando w = 1 (medido en el fishhook; las ruedas patinan)
    # contorno del chasis (x adelante, y izquierda), m
    body_front: float = 0.024
    body_back: float = -0.226
    body_half_width: float = 0.0875
    sensors: list[SensorPose] = field(default_factory=lambda: [SensorPose(**asdict(s)) for s in DEFAULT_SENSORS])

    @property
    def meters_per_tick(self) -> float:
        return math.pi * self.wheel_diameter / max(1e-9, self.ticks_per_rev)

    def to_dict(self) -> dict:
        d = asdict(self)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "RobotGeometry":
        d = dict(d)
        sens = d.pop("sensors", None)
        g = cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})
        if sens:
            g.sensors = [SensorPose(**s) for s in sens]
        return g

    # -------------------------------------------------- dibujo
    def outline(self) -> list[list[tuple[float, float]]]:
        """Polígonos (marco del robot) para dibujar: chasis y 4 ruedas."""
        f, b, h = self.body_front, self.body_back, self.body_half_width
        polys = [[(f, h), (f, -h), (b, -h), (b, h), (f, h)]]
        r = self.wheel_diameter / 2
        ww = 0.016
        yw = self.track / 2
        for xc in (0.0, -self.wheelbase):
            for side in (1, -1):
                y0 = side * yw
                polys.append([(xc + r, y0 + ww / 2), (xc + r, y0 - ww / 2), (xc - r, y0 - ww / 2),
                              (xc - r, y0 + ww / 2), (xc + r, y0 + ww / 2)])
        # flecha de frente
        polys.append([(f - 0.06, 0.03), (f - 0.01, 0.0), (f - 0.06, -0.03)])
        return polys


def transform(points, x: float, y: float, th: float):
    c, s = math.cos(th), math.sin(th)
    return [(x + c * px - s * py, y + s * px + c * py) for px, py in points]


class Odometry:
    """Integra encoders (+ yaw del IMU si existe) para estimar x, y, θ."""

    def __init__(self, geom: RobotGeometry) -> None:
        self.geom = geom
        self.reset()

    def reset(self) -> None:
        self.x = self.y = self.th = 0.0
        self._l = self._r = None
        self._yaw0: float | None = None
        self.dist = 0.0
        self.v = 0.0
        self.w = 0.0
        self._t: float | None = None

    def update(self, enc_l: float, enc_r: float, yaw_deg: float, t: float) -> None:
        if not (math.isfinite(enc_l) and math.isfinite(enc_r)):
            return
        if self._l is None:
            self._l, self._r, self._t = enc_l, enc_r, t
            if math.isfinite(yaw_deg):
                self._yaw0 = yaw_deg
            return
        k = self.geom.meters_per_tick
        dl = (enc_l - self._l) * k
        dr = (enc_r - self._r) * k
        was_zeroed = enc_l == 0 and enc_r == 0 and (self._l != 0 or self._r != 0)
        self._l, self._r = enc_l, enc_r
        if was_zeroed or abs(dl) > 1.5 or abs(dr) > 1.5:
            # salto imposible entre dos muestras: la STM32 puso los encoders en cero (Z,
            # reinicio, pista nueva). Se toma como nueva referencia sin mover la pose.
            if math.isfinite(yaw_deg):
                self._yaw0 = yaw_deg - math.degrees(self.th)
            self._t = t
            return
        ds = (dl + dr) / 2
        if math.isfinite(yaw_deg):
            if self._yaw0 is None:
                self._yaw0 = yaw_deg
            th_new = math.radians(yaw_deg - self._yaw0)
            dth = math.atan2(math.sin(th_new - self.th), math.cos(th_new - self.th))
        else:
            tr = self.geom.track_odo if self.geom.track_odo > 0 else self.geom.track
            dth = (dr - dl) / tr
        mid = self.th + dth / 2
        self.x += ds * math.cos(mid)
        self.y += ds * math.sin(mid)
        self.th += dth
        self.dist += abs(ds)
        dt = t - (self._t or t)
        if dt > 1e-4:
            self.v = 0.7 * self.v + 0.3 * ds / dt
            self.w = 0.7 * self.w + 0.3 * dth / dt
        self._t = t
