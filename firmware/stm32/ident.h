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
#define IDENT_BLOCK     20u          /* muestras por línea IDB */

enum { IDENT_STEP = 1, IDENT_PRBS = 2 };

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
float       Ident_Next(Ident_t *s);                 /* % de PWM para este tick; avanza 10 ms */

/* Codifica las diferencias de encoder de `n` muestras (desde prev_l/prev_r) en 4 letras
 * por muestra. Devuelve el checksum (suma de los caracteres & 0xFF). out lleva 4n+1 bytes. */
uint8_t     Ident_Encode(const int32_t *enc_l, const int32_t *enc_r, uint32_t n,
                         int32_t prev_l, int32_t prev_r, char *out);

#endif
