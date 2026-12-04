/*
 * control.h — every control law of Beatrix, in one place.
 *
 * Pure C, no HAL: the same file builds on the STM32 and on the PC (tests/test_firmware.py).
 * main.c only *wires* these blocks (reads sensors and parameters, calls them in order,
 * writes the PWM). Read this file top to bottom to follow the control chain:
 *
 *   route (x, y)                                                   wheel PWM
 *      │                                                               ▲
 *   [5] pure pursuit ──w──▶ [4] heading hold ──w──▶ [3] turn dead-zone │
 *                                                        │             │
 *                            v ─────────────────────────▶ [2] v/w mixer│
 *                                                        │ l, r        │
 *                                            ┌───────────┴───────────┐ │
 *                                            │ open loop: PWM = l, r │─┤
 *                                            │ closed:  [1] wheel PI │─┤
 *                                            └───────────────────────┘ │
 *                                                 [6] PWM slew-rate limit
 *
 *   [1] Inner loop  — PI on each wheel speed (mm/s → PWM), anti-windup.
 *   [2] Mixer       — (v, w) → (left, right), keeps the ratio when one saturates.
 *   [3] Dead-zone   — the rear wheels grip: a small wheel difference does not turn the car.
 *   [4] Outer loop  — heading hold: PI on the yaw angle (gyro), keeps the car straight.
 *   [5] Path        — pure pursuit: steer toward a point `lookahead` metres ahead on the route.
 *   [6] Actuator    — PWM ramp so a start does not drop the 5 V rail.
 *
 * Plant numbers used below come from the identification (MATLAB ARX, 100 Hz):
 *   longitudinal  PWM % → v      : K ≈ 6.6 mm/s per %,  τ ≈ 0.3 s   (step R² 0.99, PRBS 0.98)
 *   lateral       δ PWM % → yaw rate: K ≈ 2.2 °/s per %, τ ≈ 0.25 s (fishhook R² 0.90)
 *   → 1 unit of w turns the car ≈ 3.8 rad/s (wheels slip: kinematics alone predict 7.6).
 */
#ifndef CONTROL_H
#define CONTROL_H

#include <stdint.h>

/* ---------------------------------------------------------------- [1] wheel speed PI */
typedef struct {
    float kp, ki;       /* PWM counts per mm/s, and per mm (main.c converts from % PWM)   */
    float integral;     /* integral term, already multiplied by ki                        */
    float out_max;      /* actuator limit (PWM counts, 999 = 100 %)                       */
} PI_t;

/* u = kp·e + ki·∫e dt, clamped to ±out_max. Anti-windup by conditional integration: the
 * integral only grows while the output is not saturated, or when the error pulls it back. */
float PI_Step(PI_t *pi, float error, float dt);
void  PI_Reset(PI_t *pi);

/* ---------------------------------------------------------------- [2] v/w mixer */
/* v: forward, w: turn (+ = left), both in [−1, 1]. Left = v − w, right = v + w; if either
 * exceeds 1, both are divided by the same factor so the turn radius is preserved. */
void  Control_MixVW(float v, float w, float *left, float *right);

/* ---------------------------------------------------------------- [3] turn dead-zone */
/* Any requested turn (|w| > 0.02) starts at `dz` and grows linearly to 1:
 *   w_out = sign(w) · (dz + (1 − dz)·|w|).   dz = 0 disables it. */
float Control_TurnDeadzone(float w, float dz);

/* ---------------------------------------------------------------- [4] heading hold */
/* Outer loop on the yaw angle. While driving with no turn requested (|w| < 0.02) it locks
 * the heading as soon as the car stops turning (|rate| < 15 °/s, or after 0.4 s) and adds
 *     c = (kp·e + ki·∫e) / wg,   e = ref − yaw  [rad],   |c| ≤ 0.35
 * wg is the plant gain (rad/s of real turn per unit w, from the fishhook test), so kp is
 * directly the loop bandwidth in rad/s. Releases (and sets *warn) if |e| > 30°. */
typedef struct { float ref, integ; uint8_t latched, wait; } HeadingHold_t;
float HeadingHold_Step(HeadingHold_t *s, uint8_t on, float v, float w, float yaw_deg,
                       float rate_dps, float kp, float ki, float wg, float dt, uint8_t *warn);

/* ---------------------------------------------------------------- [5] pure pursuit */
/* Curvature that reaches the look-ahead point: κ = 2·sin(α)/L, so the turn rate is
 *     ω = v · 2·sin(α) / L      [rad/s, v in m/s, L in m]
 * α = angle from the heading to the look-ahead point. Inside ±dead_band the car goes
 * straight (the heading hold keeps it there) so the dead-zone [3] does not make it zigzag. */
float Control_PurePursuit(float v, float alpha, float lookahead, float dead_band);

/* ---------------------------------------------------------------- [6] slew-rate limit */
/* Moves `cur` toward `want` by at most `max_step` (one control period). */
float Control_Ramp(float cur, float want, float max_step);

#endif
