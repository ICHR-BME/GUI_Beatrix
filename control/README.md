# Beatrix — control

Everything about *how the robot is controlled*, separated from the rest of the code (serial link, GUI, sensors, pin setup). Start here.

## Where each part lives

| Part | File | What it does |
|---|---|---|
| **Control laws** | [`firmware/stm32/control.h`](../firmware/stm32/control.h), [`control.c`](../firmware/stm32/control.c) | The six blocks below, in plain C with no hardware calls, tested on the PC |
| **Control loop wiring** | [`firmware/cubeide/Core/Src/main.c`](../firmware/cubeide/Core/Src/main.c), section `LAZO DE CONTROL` | Every 10 ms, picks where (v, w) comes from and calls the blocks in order |
| **Heading estimation** | [`firmware/stm32/heading.c`](../firmware/stm32/heading.c) | Gyro integration + bias learning + compass correction → yaw used by the outer loop |
| **Route following** | [`firmware/stm32/nav.c`](../firmware/stm32/nav.c) (STM32) · [`control_gui/nav.py`](../control_gui/nav.py) (PC) | State machine around pure pursuit: follow, avoid, rejoin. Both versions are tested to give the same output |
| **Plant identification** | [`control/matlab/`](matlab/) | ARX least squares on the logs the GUI records |
| **Tests** | [`tests/test_firmware.py`](../tests/test_firmware.py) | Builds `control.c`, `heading.c` and `nav.c` with gcc and checks them |

## The control chain

```
route (x, y)                                                      PWM to the L298N
   │                                                                     ▲
[5] pure pursuit ──w──▶ [4] heading hold ──w──▶ [3] turn dead-zone       │
                                                     │                   │
                        v ─────────────────────────▶ [2] v/w mixer       │
                                                     │ left, right       │
                                     open loop: PWM = left, right ───────┤
                                     closed:    [1] PI on each wheel ────┤
                                                            [6] PWM ramp ┘
```

| # | Block | Law | Main parameters |
|---|---|---|---|
| 1 | Wheel speed PI | `u = kp·e + ki·∫e`, anti-windup by conditional integration, 20 Hz | `kp_l ki_l kp_r ki_r` = 0.5806, 1.7822, 0.5309, 1.6930 (% PWM per mm/s, SIMC) |
| 2 | v/w mixer | `left = v − w`, `right = v + w`, scaled together if one passes 1 | — |
| 3 | Turn dead-zone | `w' = sign(w)·(dz + (1−dz)·|w|)` | `w_dz` (0.25) |
| 4 | Heading hold | `w' = w + (kp·e + ki·∫e)/wg`, `e = ref − yaw`, `|·| ≤ 0.35` | `hh_kp hh_ki hh_wg` (2, 1, 3.8) |
| 5 | Pure pursuit | `ω = 2·v·sin(α)/L`, straight if `|α| < 3°` | `nav_ld` (0.7 m) |
| 6 | PWM ramp | at most `pwm_ramp × 100 %` change per second | `pwm_ramp` (4) |

## Plant (from `control/matlab`)

ARX(3,3), delay 1 sample, T = 10 ms, three repetitions of each test recorded by the GUI ("Planta" tab).

| Test | Input → output | DC gain | Dominant pole → τ | R² |
|---|---|---|---|---|
| Step | PWM % → v (mm/s) | 6.75 mm/s per % | 0.967 → 0.29 s | 0.991 |
| PRBS | PWM % → v (mm/s) | 6.34 mm/s per % | 0.971 → 0.34 s | 0.976 |
| Fishhook | differential PWM % → yaw rate (°/s) | 2.15 °/s per % | 0.960 → 0.25 s | 0.898 |
| Double lane | differential PWM % → yaw rate (°/s) | 1.18 °/s per % | 0.907 → 0.10 s | 0.601 |

What the lateral model changed in the controller:

- 100 % differential PWM turns the car **2.15 × 100 °/s ≈ 3.8 rad/s**. Ideal wheel kinematics predict 7.6 rad/s: the rear wheels slip about half. That 3.8 is `hh_wg` (heading hold) and `w_max` (route following).
- Small differentials barely turn the car at all → block [3], the turn dead-zone.
- Without the IMU the heading must come from the encoders, which count the slipping turn too: the odometry uses an **effective track** of 347 mm (= 197 mm × 3.8 / 2.15) instead of the real 197 mm (`odo_track`, measured with *Calibrar giro…*).

## Wheel PI gains

Tuned with SIMC on the identified per-wheel models (slide 02.1): left Kp 0.5806, Ki 1.7822; right Kp 0.5309, Ki 1.6930, in % of PWM per mm/s, the same units as the MATLAB model. `main.c` multiplies them by 9.99 (`PI_PCT_TO_COUNTS`) because the timer counts 0–999. The GUI converts older saved values, which were in counts, on its own.

Check on the identified models (`control/python/bode_wheel_pi.py`, PI at 20 Hz): crossover 12–14 rad/s, phase margin 81–84°. Simulated 200 mm/s step: no overshoot, tr ≈ 0.25 s, ts (2 %) ≈ 0.8 s. Not yet measured on the robot: `drive_pi` is 0 in normal driving.

![](figures/bode_wheel_pi.png)

## How to change a gain

All gains are parameters: GUI → *Parámetros* → change the value → *Enviar*. Nothing needs to be re-flashed. The defaults are in `control_gui/storage.py` (`DEFAULT_PARAMS`) and, as a fallback, in each `CtrlLink_Param("name", default)` call in `main.c`.

## Figures

MATLAB output of the identification (experimental data in blue, ARX model in red):

| Step | PRBS | Fishhook | Double lane |
|---|---|---|---|
| ![](figures/ident_step.png) | ![](figures/ident_prbs.png) | ![](figures/ident_fishhook.png) | ![](figures/ident_doublelane.png) |
