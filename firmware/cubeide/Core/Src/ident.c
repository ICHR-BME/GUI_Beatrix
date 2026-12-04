/* ident.c — ver ident.h */
#include "ident.h"
#include <math.h>
#include <stddef.h>

static const char B64[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

/* LFSR de Fibonacci, corrimiento a la derecha: desplazamientos = orden − tap (máxima longitud) */
static uint32_t lfsr_step(uint32_t s, uint8_t order, uint8_t *out)
{
    uint32_t b;
    *out = (uint8_t)(s & 1u);
    switch (order) {
    case 5:  b = (s ^ (s >> 2)) & 1u; break;                          /* x^5 + x^3 + 1  */
    case 6:  b = (s ^ (s >> 1)) & 1u; break;                          /* x^6 + x^5 + 1  */
    case 7:  b = (s ^ (s >> 1)) & 1u; break;                          /* x^7 + x^6 + 1  */
    case 8:  b = (s ^ (s >> 2) ^ (s >> 3) ^ (s >> 4)) & 1u; break;    /* x^8+x^6+x^5+x^4+1 */
    case 9:  b = (s ^ (s >> 4)) & 1u; break;                          /* x^9 + x^5 + 1  */
    default: b = (s ^ (s >> 3)) & 1u; break;                          /* 10: x^10 + x^7 + 1 */
    }
    return (s >> 1) | (b << (order - 1u));
}

static uint32_t xorshift(uint32_t *x)
{
    uint32_t v = *x;
    v ^= v << 13;
    v ^= v >> 17;
    v ^= v << 5;
    *x = v;
    return v;
}

static uint32_t prbs_bits(const IdentCfg_t *c)
{
    return ((1u << c->order) - 1u) * c->periods;
}

void Ident_FishhookTimes(const IdentCfg_t *c, uint32_t t[5])
{
    const float d1 = c->d1 > 0.f ? c->d1 : 1.f;
    t[0] = c->ramp_ms;
    t[1] = c->dwell_ms;
    t[2] = (uint32_t)lroundf((float)c->ramp_ms * (c->d1 + c->d2) / d1);
    t[3] = c->hold_ms;
    t[4] = (uint32_t)lroundf((float)c->ramp_ms * c->d2 / d1);
}

uint32_t Ident_TotalMs(const IdentCfg_t *c)
{
    if (c->type == IDENT_STEP) return c->pre_ms + c->hold_ms + c->post_ms;
    if (c->type == IDENT_FISHHOOK) {
        uint32_t t[5];
        Ident_FishhookTimes(c, t);
        return c->pre_ms + t[0] + t[1] + t[2] + t[3] + t[4] + c->post_ms;
    }
    if (c->type == IDENT_DLC) return c->pre_ms + 2u * c->period_ms + c->gap_ms + c->post_ms;
    return c->pre_ms + prbs_bits(c) * c->bit_ms + c->post_ms;
}

static int bad_pct(float v) { return !(v >= -100.f && v <= 100.f); }

const char *Ident_Check(const IdentCfg_t *c, uint32_t max_samples)
{
    if (bad_pct(c->u0)) return "u0 fuera de -100..100";
    if (c->type == IDENT_STEP) {
        if (bad_pct(c->x)) return "escalon fuera de -100..100";
        if (c->hold_ms < IDENT_TICK_MS) return "duracion del escalon muy corta";
    } else if (c->type == IDENT_PRBS) {
        if (bad_pct(c->lo) || bad_pct(c->hi)) return "niveles fuera de -100..100";
        if (c->order < 5 || c->order > 10) return "orden de la PRBS: 5 a 10";
        if (c->periods < 1) return "periodos >= 1";
        if (c->bit_ms < IDENT_TICK_MS || c->bit_ms % IDENT_TICK_MS) return "bit_ms: multiplo de 10";
    } else if (c->type == IDENT_FISHHOOK || c->type == IDENT_DLC) {
        if (bad_pct(c->base)) return "PWM de avance fuera de -100..100";
        if (c->type == IDENT_FISHHOOK) {
            if (!(c->d1 > 0.f && c->d1 <= 100.f) || !(c->d2 > 0.f && c->d2 <= 100.f))
                return "giros del fishhook entre 0 y 100";
            if (c->ramp_ms < IDENT_TICK_MS) return "rampa del fishhook muy corta";
        } else {
            if (!(c->amp > 0.f && c->amp <= 100.f)) return "amplitud entre 0 y 100";
            if (c->period_ms < 100u) return "periodo del cambio de carril muy corto";
        }
    } else {
        return "tipo: 1 escalon, 2 PRBS, 3 fishhook, 4 doble carril";
    }
    if (Ident_TotalMs(c) / IDENT_TICK_MS > max_samples) return "prueba muy larga para la RAM";
    return NULL;
}

void Ident_Init(Ident_t *s, const IdentCfg_t *c)
{
    s->c = *c;
    s->t_ms = 0;
    const uint32_t mod = (1u << (c->order >= 5 && c->order <= 10 ? c->order : 7)) - 1u;
    s->lfsr = (c->seed % mod) + 1u;                          /* nunca 0 */
    s->rng = c->seed ^ 0x9E3779B9u;
    if (!s->rng) s->rng = 1u;
    s->bit_idx = 0;
    s->last_bit = -1;
    s->level = c->u0;
}

static float clamp100(float v) { return v > 100.f ? 100.f : (v < -100.f ? -100.f : v); }

/* giro de la maniobra en el instante tt (ms desde que termina pre) */
static float maneuver_delta(const IdentCfg_t *c, uint32_t tt)
{
    if (c->type == IDENT_FISHHOOK) {
        uint32_t t[5];
        Ident_FishhookTimes(c, t);
        if (tt < t[0]) return c->d1 * (float)tt / (float)t[0];
        tt -= t[0];
        if (tt < t[1]) return c->d1;
        tt -= t[1];
        if (tt < t[2]) return c->d1 - (c->d1 + c->d2) * (float)tt / (float)t[2];
        tt -= t[2];
        if (tt < t[3]) return -c->d2;
        tt -= t[3];
        if (tt < t[4]) return -c->d2 * (1.f - (float)tt / (float)t[4]);
        return 0.f;
    }
    /* doble carril */
    const float w = 6.28318531f / (float)c->period_ms;
    if (tt < c->period_ms) return c->amp * sinf(w * (float)tt);
    tt -= c->period_ms;
    if (tt < c->gap_ms) return 0.f;
    tt -= c->gap_ms;
    if (tt < c->period_ms) return -c->amp * sinf(w * (float)tt);
    return 0.f;
}

static float single_input(Ident_t *s, uint32_t t)
{
    const IdentCfg_t *c = &s->c;
    float u = c->u0;
    if (t < c->pre_ms) return u;
    const uint32_t tt = t - c->pre_ms;
    if (c->type == IDENT_STEP) {
        return tt < c->hold_ms ? c->x : c->u0;
    }
    const uint32_t nbits = prbs_bits(c);
    const uint32_t i = tt / c->bit_ms;
    if (i >= nbits) return c->u0;
    while (s->bit_idx <= i) {                              /* genera los bits que falten */
        uint8_t bit;
        s->lfsr = lfsr_step(s->lfsr, c->order, &bit);
        if (c->binary) {
            s->level = bit ? c->hi : c->lo;
        } else if ((int8_t)bit != s->last_bit) {
            const float frac = (float)(xorshift(&s->rng) % 1001u) / 1000.f;
            s->level = c->lo + (c->hi - c->lo) * frac;
        }
        s->last_bit = (int8_t)bit;
        s->bit_idx++;
    }
    return s->level;
}

void Ident_Next(Ident_t *s, float *ul, float *ur)
{
    const IdentCfg_t *c = &s->c;
    const uint32_t t = s->t_ms;
    s->t_ms += IDENT_TICK_MS;
    if (c->type == IDENT_FISHHOOK || c->type == IDENT_DLC) {
        const float d = t < c->pre_ms ? 0.f : (float)(c->dir < 0 ? -1 : 1) * maneuver_delta(c, t - c->pre_ms);
        *ul = clamp100(c->base - d);
        *ur = clamp100(c->base + d);
        return;
    }
    *ul = *ur = single_input(s, t);
}

uint8_t Ident_Encode(const int32_t (*v)[IDENT_CH], uint32_t n, const int32_t *prev, char *out)
{
    uint32_t sum = 0;
    int32_t p[IDENT_CH];
    char *o = out;
    for (uint32_t j = 0; j < IDENT_CH; j++) p[j] = prev[j];
    for (uint32_t k = 0; k < n; k++) {
        for (uint32_t j = 0; j < IDENT_CH; j++) {
            int32_t d = j == IDENT_ABS_CH ? v[k][j] : v[k][j] - p[j];
            p[j] = v[k][j];
            if (d > 2047) d = 2047;
            if (d < -2048) d = -2048;
            const uint32_t u = (uint32_t)(d + 2048);
            *o++ = B64[(u >> 6) & 63u];
            *o++ = B64[u & 63u];
        }
    }
    *o = '\0';
    for (char *q = out; q < o; q++) sum += (uint8_t)*q;
    return (uint8_t)(sum & 0xFFu);
}
