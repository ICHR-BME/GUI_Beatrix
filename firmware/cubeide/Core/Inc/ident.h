/*
 * ident.h — pruebas de identificación de la planta (PWM → velocidad de rueda).
 *
 * La STM32 genera la entrada ella misma, la aplica a las dos ruedas en lazo abierto y
 * guarda cada tick (10 ms) el PWM aplicado y los encoders en RAM. Después la GUI descarga
 * los datos. Con los mismos parámetros (y la misma semilla) la entrada es idéntica en
 * cada repetición. La GUI tiene una copia exacta del generador (control_gui/ident.py).
 *
 * Pruebas:
 *   ESCALÓN: u0 durante pre_ms, x durante hold_ms, u0 durante post_ms.
 *   FISHHOOK: avanza recto a `base` pre_ms, gira a +d1 (rampa de ramp_ms), espera dwell_ms,
 *            gira al lado contrario hasta −d2 con la misma rapidez, lo sostiene hold_ms,
 *            regresa a 0 y sigue recto post_ms.
 *   DOBLE CARRIL: recto pre_ms, un periodo de seno de amplitud amp (cambio de carril),
 *            recto gap_ms, el seno al revés (regresa al carril) y recto post_ms.
 *   En las maniobras, giro δ: rueda izq = base − dir·δ, der = base + dir·δ
 *   (dir = +1: primero a la izquierda).
 *   PRBS:    u0 durante pre_ms, luego `periods` periodos de una PRBS de orden `order`
 *            (2^order − 1 bits de bit_ms cada uno), luego u0 durante post_ms.
 *            binary = 1: niveles lo / hi.  binary = 0 (APRBS): en cada cambio de la PRBS
 *            se sortea un nivel nuevo entre lo y hi.
 *
 * Todo en % de PWM (−100…100). C puro: se prueba en la PC.
 */
#ifndef IDENT_H
#define IDENT_H

#include <stdint.h>

#define IDENT_TICK_MS   10u
#define IDENT_BLOCK     6u           /* muestras por línea IDB */
#define IDENT_CH        6u           /* canales: pwm_l, pwm_r, enc_l, enc_r, yaw (0.01°), gz (0.25 °/s) */
#define IDENT_ABS_CH    5u           /* este canal va como valor absoluto (no diferencia) */

enum { IDENT_STEP = 1, IDENT_PRBS = 2, IDENT_FISHHOOK = 3, IDENT_DLC = 4 };

typedef struct {
    uint8_t  type;
    float    u0;                     /* nivel antes y después                         */
    float    x;                      /* escalón: nivel del escalón                    */
    float    lo, hi;                 /* PRBS: niveles                                 */
    uint32_t pre_ms, hold_ms, post_ms;
    uint32_t bit_ms;
    uint8_t  order;                  /* 5…10 */
    uint8_t  periods;
    uint8_t  binary;
    uint32_t seed;
    /* maniobras */
    float    base;                   /* PWM de avance                                 */
    float    d1, d2;                 /* fishhook: giro inicial y el contrario (> 0)   */
    float    amp;                    /* doble carril: amplitud del giro               */
    uint32_t ramp_ms, dwell_ms;      /* fishhook                                      */
    uint32_t period_ms, gap_ms;      /* doble carril                                  */
    int8_t   dir;                    /* +1 izquierda primero, −1 derecha              */
} IdentCfg_t;

typedef struct {
    IdentCfg_t c;
    uint32_t t_ms;
    uint32_t lfsr, rng;
    uint32_t bit_idx;                /* bit de la PRBS que ya se generó */
    int8_t   last_bit;
    float    level;
} Ident_t;

/* 0 si la configuración es válida; si no, texto del error */
const char *Ident_Check(const IdentCfg_t *c, uint32_t max_samples);
uint32_t    Ident_TotalMs(const IdentCfg_t *c);
void        Ident_Init(Ident_t *s, const IdentCfg_t *c);
/* % de PWM de cada rueda para este tick; avanza 10 ms */
void        Ident_Next(Ident_t *s, float *ul, float *ur);
/* tiempos de los tramos del fishhook (ms): subida, dwell, cruce, sostener, regreso */
void        Ident_FishhookTimes(const IdentCfg_t *c, uint32_t t[5]);

/* Codifica las diferencias de los IDENT_CH canales de `n` muestras (respecto a prev) en
 * 2 letras por canal (el canal IDENT_ABS_CH va como valor absoluto, ±2047). Devuelve el checksum (suma de los caracteres & 0xFF).
 * out lleva 2·IDENT_CH·n + 1 bytes. */
uint8_t     Ident_Encode(const int32_t (*v)[IDENT_CH], uint32_t n, const int32_t *prev, char *out);

#endif
