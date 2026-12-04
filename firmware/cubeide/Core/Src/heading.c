/* heading.c — ver heading.h */
#include "heading.h"
#include <math.h>
#include <string.h>

#define RAD2DEG 57.29577951f

#define STILL_RATE_DPS  2.0f    /* más que esto ya no es "quieto" aunque los encoders no se muevan */
#define STILL_MIN_S     0.3f    /* quieto este tiempo antes de aprender el bias           */
#define BIAS_TAU_S      2.0f    /* qué tan rápido sigue el bias cuando está quieto        */
#define NORM_LO         0.7f    /* |B| aceptable respecto a la calibración                */
#define NORM_HI         1.3f

static float s_cal_m[HEADING_CAL_MAX][3];
static float s_cal_yaw[HEADING_CAL_MAX];

static float wrap180(float a)
{
    while (a > 180.f) a -= 360.f;
    while (a < -180.f) a += 360.f;
    return a;
}

static void pick_axes(int axes, int *a, int *b)
{
    if (axes == 1)      { *a = 0; *b = 2; }
    else if (axes == 2) { *a = 1; *b = 2; }
    else                { *a = 0; *b = 1; }
}

void Heading_Init(Heading_t *h, float gyro_bias_dps)
{
    memset(h, 0, sizeof *h);
    h->bias = gyro_bias_dps;
    h->mag_hdg = NAN;
    h->mag_norm = NAN;
}

void Heading_Reset(Heading_t *h)
{
    h->yaw = 0.f;
    h->mag_ref_ok = 0;
}

float Heading_Update(Heading_t *h, float gz_dps, float sgn, uint8_t still_hint,
                     const float *m, const HeadingMagCfg_t *cfg, float dt)
{
    if (dt <= 0.f) return h->yaw;
    sgn = sgn < 0.f ? -1.f : 1.f;

    /* --- giroscopio, con bias aprendido en los ratos quieto --- */
    const float rate = gz_dps - h->bias;
    if (still_hint && fabsf(rate) < STILL_RATE_DPS) {
        h->still_s += dt;
        if (h->still_s > STILL_MIN_S) {
            float a = dt / BIAS_TAU_S;
            if (a > 1.f) a = 1.f;
            h->bias += a * rate;
        }
    } else {
        h->still_s = 0.f;
    }
    if (h->still_s <= STILL_MIN_S)            /* quieto: el yaw no se mueve (sin deriva) */
        h->yaw += sgn * rate * dt;

    /* --- brújula --- */
    h->mag_used = 0;
    if (m) {
        if (h->cal_on) {
            h->cal_t += dt;
            if (h->cal_t >= 0.1f && h->cal_n < HEADING_CAL_MAX) {
                h->cal_t = 0.f;
                memcpy(s_cal_m[h->cal_n], m, sizeof s_cal_m[0]);
                s_cal_yaw[h->cal_n] = h->yaw;
                h->cal_n++;
            }
        }
        if (cfg && cfg->sx > 0.f && cfg->sy > 0.f && !h->cal_on) {
            int a, b;
            pick_axes(cfg->axes, &a, &b);
            const float u = (m[a] - cfg->ox) * cfg->sx;
            const float v = (m[b] - cfg->oy) * cfg->sy;
            h->mag_norm = sqrtf(u * u + v * v);
            const float raw = (cfg->dir < 0 ? -1.f : 1.f) * atan2f(v, u) * RAD2DEG;
            if (h->mag_norm > NORM_LO && h->mag_norm < NORM_HI) {
                if (!h->mag_ref_ok) { h->mag_ref = wrap180(raw - h->yaw); h->mag_ref_ok = 1; }
                h->mag_hdg = wrap180(raw - h->mag_ref);
                if (cfg->k > 0.f) {
                    float g = cfg->k * dt;
                    if (g > 0.5f) g = 0.5f;
                    /* el yaw se acumula sin envolver: corrige hacia la vuelta más cercana */
                    const float err = wrap180(h->mag_hdg - wrap180(h->yaw));
                    h->yaw += g * err;
                    /* parte integral (tipo Mahony): la brújula también afina el bias del
                     * giroscopio mientras el robot se mueve. ki = k²/4 → amortiguamiento crítico */
                    float db = 0.25f * cfg->k * cfg->k * err * dt;
                    if (db > 0.01f) db = 0.01f;
                    if (db < -0.01f) db = -0.01f;
                    h->bias -= sgn * db;
                    h->mag_used = 1;
                }
            } else {
                h->mag_hdg = NAN;          /* deformado: no se usa */
            }
        } else if (!h->cal_on) {
            h->mag_hdg = NAN;
            h->mag_norm = NAN;
        }
    }
    return h->yaw;
}

float HeadingHold_Step(HeadingHold_t *s, uint8_t on, float v, float w, float yaw_deg,
                       float rate_dps, float kp, float ki, float wg, float dt, uint8_t *warn)
{
    if (warn) *warn = 0;
    if (!on || isnan(yaw_deg) || fabsf(v) < 0.02f || fabsf(w) > 0.02f) {
        s->latched = 0;
        s->wait = 0;
        s->integ = 0.f;
        return w;
    }
    if (!s->latched) {
        /* espera a que deje de girar (o 0.4 s) para no regresarlo al rumbo de antes */
        if (fabsf(rate_dps) > 15.f && s->wait < 40u) { s->wait++; return w; }
        s->ref = yaw_deg;
        s->latched = 1;
        s->integ = 0.f;
    }
    const float e_deg = s->ref - yaw_deg;
    if (fabsf(e_deg) > 30.f) {
        s->latched = 0;
        s->wait = 0;
        s->integ = 0.f;
        if (warn) *warn = 1;
        return w;
    }
    const float e = e_deg * 0.01745329f;
    const float g = 1.f / (wg > 0.1f ? wg : 0.1f);
    const float p = kp * e * g;
    float in = s->integ + ki * e * g * dt;
    /* anti-windup: la integral sola no pasa del límite */
    if (in > 0.35f) in = 0.35f;
    if (in < -0.35f) in = -0.35f;
    s->integ = in;
    float c = p + in;
    if (c > 0.35f) c = 0.35f;
    if (c < -0.35f) c = -0.35f;
    return w + c;
}

void Heading_CalStart(Heading_t *h)
{
    h->cal_on = 1;
    h->cal_n = 0;
    h->cal_t = 1.f;               /* guarda la primera muestra de inmediato */
}

HeadingCal_t Heading_CalFinish(Heading_t *h)
{
    HeadingCal_t r;
    memset(&r, 0, sizeof r);
    h->cal_on = 0;
    h->mag_ref_ok = 0;
    r.n = h->cal_n;
    if (h->cal_n < 30) { r.why = "muy pocas muestras (gira al menos 10 s)"; return r; }

    float mn[3], mx[3];
    for (int k = 0; k < 3; k++) { mn[k] = mx[k] = s_cal_m[0][k]; }
    for (uint16_t i = 1; i < h->cal_n; i++)
        for (int k = 0; k < 3; k++) {
            if (s_cal_m[i][k] < mn[k]) mn[k] = s_cal_m[i][k];
            if (s_cal_m[i][k] > mx[k]) mx[k] = s_cal_m[i][k];
        }
    /* el eje que menos cambia al girar es el vertical */
    int vert = 0;
    for (int k = 1; k < 3; k++) if (mx[k] - mn[k] < mx[vert] - mn[vert]) vert = k;
    const int axes = vert == 2 ? 0 : (vert == 1 ? 1 : 2);
    int a, b;
    pick_axes(axes, &a, &b);
    const float ra = 0.5f * (mx[a] - mn[a]), rb = 0.5f * (mx[b] - mn[b]);
    if (ra < 1.f || rb < 1.f) { r.why = "la brújula no cambió (¿está conectada?)"; return r; }
    r.cfg.ox = 0.5f * (mx[a] + mn[a]);
    r.cfg.oy = 0.5f * (mx[b] + mn[b]);
    r.cfg.sx = 1.f / ra;
    r.cfg.sy = 1.f / rb;
    r.cfg.axes = axes;

    /* sentido: compara cuánto giró la brújula contra cuánto giró el giroscopio */
    float sum_mag = 0.f, sum_gyro = 0.f, prev = 0.f;
    for (uint16_t i = 0; i < h->cal_n; i++) {
        const float u = (s_cal_m[i][a] - r.cfg.ox) * r.cfg.sx;
        const float v = (s_cal_m[i][b] - r.cfg.oy) * r.cfg.sy;
        const float hd = atan2f(v, u) * RAD2DEG;
        if (i > 0) {
            sum_mag += wrap180(hd - prev);
            sum_gyro += s_cal_yaw[i] - s_cal_yaw[i - 1];
        }
        prev = hd;
    }
    r.turns = fabsf(sum_mag) / 360.f;
    if (r.turns < 0.9f) { r.why = "falta girar: da al menos una vuelta completa"; return r; }
    if (fabsf(sum_gyro) > 90.f)
        r.cfg.dir = (sum_mag * sum_gyro >= 0.f) ? 1 : -1;
    else
        r.cfg.dir = 1;               /* sin giroscopio no se puede saber: se asume igual */
    r.cfg.k = 0.f;                   /* lo pone quien llama (parámetro mag_k) */
    r.ok = 1;
    r.why = "ok";
    return r;
}
