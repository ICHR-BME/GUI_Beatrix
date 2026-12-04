/*
 * control.c — control laws of Beatrix (see control.h for the block diagram).
 * Pure C, no HAL. Units: PWM in counts (±999), speeds in mm/s, angles in degrees unless
 * the name says rad.
 */
#include "control.h"
#include <math.h>

static float clampf(float x, float lo, float hi) { return x < lo ? lo : (x > hi ? hi : x); }

/* ============================================================ [1] wheel speed PI */
float PI_Step(PI_t *pi, float error, float dt)
{
    const float p = pi->kp * error;                    /* proportional              */
    const float next = pi->integral + pi->ki * error * dt;   /* candidate integral  */
    const float u = p + next;
    /* anti-windup: integrate only if not saturated, or if the error unwinds it */
    if ((u <= pi->out_max && u >= -pi->out_max) ||
        (u >  pi->out_max && error < 0.f) ||
        (u < -pi->out_max && error > 0.f))
        pi->integral = next;
    return clampf(p + pi->integral, -pi->out_max, pi->out_max);
}

void PI_Reset(PI_t *pi) { pi->integral = 0.f; }

/* ============================================================ [2] v/w mixer */
void Control_MixVW(float v, float w, float *left, float *right)
{
    float l = v - w, r = v + w;
    const float m = fmaxf(1.f, fmaxf(fabsf(l), fabsf(r)));   /* keep the l:r ratio */
    *left = l / m;
    *right = r / m;
}

/* ============================================================ [3] turn dead-zone */
float Control_TurnDeadzone(float w, float dz)
{
    const float a = fabsf(w);
    if (dz <= 0.f || a <= 0.02f) return w;            /* "no turn" stays exactly that  */
    return copysignf(fminf(1.f, dz + (1.f - dz) * a), w);
}

/* ============================================================ [4] heading hold */
float HeadingHold_Step(HeadingHold_t *s, uint8_t on, float v, float w, float yaw_deg,
                       float rate_dps, float kp, float ki, float wg, float dt, uint8_t *warn)
{
    if (warn) *warn = 0;
    /* only active when moving straight: a requested turn belongs to the driver */
    if (!on || isnan(yaw_deg) || fabsf(v) < 0.02f || fabsf(w) > 0.02f) {
        s->latched = 0;
        s->wait = 0;
        s->integ = 0.f;
        return w;
    }
    if (!s->latched) {
        /* wait until the car stops turning (or 0.4 s), then lock the reference */
        if (fabsf(rate_dps) > 15.f && s->wait < 40u) { s->wait++; return w; }
        s->ref = yaw_deg;
        s->latched = 1;
        s->integ = 0.f;
    }
    const float e_deg = s->ref - yaw_deg;
    if (fabsf(e_deg) > 30.f) {                        /* something is wrong (yaw_sign?) */
        s->latched = 0;
        s->wait = 0;
        s->integ = 0.f;
        if (warn) *warn = 1;
        return w;
    }
    const float e = e_deg * 0.01745329f;              /* rad                            */
    const float g = 1.f / (wg > 0.1f ? wg : 0.1f);    /* divide by the plant gain       */
    const float p = kp * e * g;
    s->integ = clampf(s->integ + ki * e * g * dt, -0.35f, 0.35f);   /* anti-windup      */
    return w + clampf(p + s->integ, -0.35f, 0.35f);
}

/* ============================================================ [5] pure pursuit */
float Control_PurePursuit(float v, float alpha, float lookahead, float dead_band)
{
    if (fabsf(alpha) < dead_band) return 0.f;         /* aligned: go straight           */
    return v * 2.f * sinf(alpha) / fmaxf(1e-3f, lookahead);
}

/* ============================================================ [6] slew-rate limit */
float Control_Ramp(float cur, float want, float max_step)
{
    return clampf(want, cur - max_step, cur + max_step);
}
