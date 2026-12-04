/*
 * heading.h — rumbo del robot fusionando giroscopio (MPU6050) y brújula (QMC5883P).
 *
 * - El giroscopio da el giro rápido y suave; su bias se re-estima solo cada vez que
 *   el robot está quieto (encoders sin moverse y giro < 2 °/s), así casi no deriva.
 * - La brújula corrige lento (constante de tiempo 1/mag_k s) la deriva que quede.
 *   Solo se usa si está calibrada y si |B| se parece al de la calibración (si un
 *   motor o un fierro la deforma, se ignora).
 * - Calibración: Heading_CalStart(), girar el robot 1–2 vueltas completas despacio,
 *   Heading_CalFinish(). Detecta sola cuál eje queda vertical, el centro (hierro duro),
 *   la escala de cada eje (hierro suave simple) y el sentido de giro respecto al gyro.
 *
 * C puro (sin HAL): se prueba en la PC con tests/test_firmware.py.
 */
#ifndef HEADING_H
#define HEADING_H

#include <stdint.h>

#define HEADING_CAL_MAX 400u            /* muestras guardadas para calibrar (10 Hz → 40 s) */

typedef struct {
    float k;        /* 1/s: qué tan rápido corrige la brújula (0 = no usarla)          */
    float ox, oy;   /* centro (cuentas crudas) de los dos ejes horizontales            */
    float sx, sy;   /* 1 / radio de cada eje; 0 = sin calibrar                          */
    int   axes;     /* 0: ejes x,y   1: x,z   2: y,z                                    */
    int   dir;      /* +1 / −1: sentido de la brújula respecto al giroscopio            */
} HeadingMagCfg_t;

typedef struct {
    float   yaw;        /* grados, + = a la izquierda (según yaw_sign)                 */
    float   bias;       /* °/s del giroscopio (crudo)                                  */
    float   still_s;    /* segundos que lleva quieto                                   */
    float   mag_ref;    /* rumbo de brújula que corresponde a yaw = 0                  */
    uint8_t mag_ref_ok;
    float   mag_hdg;    /* último rumbo de brújula ya referido a yaw (NAN si no hay)   */
    float   mag_norm;   /* |B| normalizado: ~1 si está como en la calibración          */
    uint8_t mag_used;   /* 1 si la última muestra corrigió el yaw                      */
    uint8_t cal_on;
    uint16_t cal_n;
    float   cal_t;      /* para guardar una muestra cada 0.1 s                         */
} Heading_t;

typedef struct {
    uint8_t ok;         /* 1 = calibración válida                                      */
    HeadingMagCfg_t cfg;
    float   turns;      /* vueltas que se vieron durante la calibración                */
    uint16_t n;
    const char *why;    /* si ok = 0, por qué                                          */
} HeadingCal_t;

void  Heading_Init(Heading_t *h, float gyro_bias_dps);
void  Heading_Reset(Heading_t *h);                 /* yaw = 0 y vuelve a tomar la referencia */

/* Un paso. gz_dps: giro crudo del MPU (°/s). sgn: yaw_sign (±1). still_hint: 1 si los
 * encoders no se han movido últimamente. m: campo crudo x,y,z o NULL si no hay muestra
 * nueva. Devuelve el yaw en grados. */
float Heading_Update(Heading_t *h, float gz_dps, float sgn, uint8_t still_hint,
                     const float *m, const HeadingMagCfg_t *cfg, float dt);

/* Ir recto: lazo externo de rumbo (PI). Si se avanza sin girar (|w| < 0.02), fija el rumbo
 * cuando el robot deja de girar (|rate| < 15 °/s o 0.4 s) y devuelve
 * w + (kp·e + ki·∫e)/wg, limitado a ±0.35 (e en rad). La parte integral quita el error que
 * deja una deriva constante (terreno, una rueda más fuerte). Si el error pasa de 30° lo
 * suelta y pone *warn = 1 (casi siempre yaw_sign al revés). dt en s. */
typedef struct { float ref, integ; uint8_t latched, wait; } HeadingHold_t;
float HeadingHold_Step(HeadingHold_t *s, uint8_t on, float v, float w, float yaw_deg,
                       float rate_dps, float kp, float ki, float wg, float dt, uint8_t *warn);

void  Heading_CalStart(Heading_t *h);
HeadingCal_t Heading_CalFinish(Heading_t *h);

#endif
