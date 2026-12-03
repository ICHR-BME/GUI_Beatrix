/* ident.c — ver ident.h */
#include "ident.h"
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

uint32_t Ident_TotalMs(const IdentCfg_t *c)
{
    if (c->type == IDENT_STEP) return c->pre_ms + c->hold_ms + c->post_ms;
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
    } else {
        return "tipo: 1 escalon, 2 PRBS";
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

float Ident_Next(Ident_t *s)
{
    const IdentCfg_t *c = &s->c;
    const uint32_t t = s->t_ms;
    float u = c->u0;
    s->t_ms += IDENT_TICK_MS;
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

uint8_t Ident_Encode(const int32_t *enc_l, const int32_t *enc_r, uint32_t n,
                     int32_t prev_l, int32_t prev_r, char *out)
{
    uint32_t sum = 0;
    char *o = out;
    for (uint32_t k = 0; k < n; k++) {
        int32_t d[2] = { enc_l[k] - prev_l, enc_r[k] - prev_r };
        prev_l = enc_l[k];
        prev_r = enc_r[k];
        for (int j = 0; j < 2; j++) {
            int32_t v = d[j];
            if (v > 2047) v = 2047;
            if (v < -2048) v = -2048;
            const uint32_t u = (uint32_t)(v + 2048);
            *o++ = B64[(u >> 6) & 63u];
            *o++ = B64[u & 63u];
        }
    }
    *o = '\0';
    for (char *p = out; p < o; p++) sum += (uint8_t)*p;
    return (uint8_t)(sum & 0xFFu);
}
