/*
 * nav.h — Seguir una ruta con evasión de obstáculos (modo "Seguir ruta + evasión").
 *
 * Es el mismo algoritmo que control_gui/nav.py (PathFollower), portado a C sin HAL,
 * para que la STM32 recorra sola una ruta subida con W,A… y esquive lo que aparezca:
 *
 *   FOLLOW  pure pursuit sobre la ruta.
 *   TURN    algo enfrente (< d_stop): gira en sitio hacia el lado con más espacio.
 *   SHIFT   avanza derecho hasta quedar a `offset` m a un lado de la ruta.
 *   BESIDE  sigue la ruta desplazada mientras el sensor lateral ve el obstáculo;
 *           cuando lo deja atrás regresa a FOLLOW.
 *
 * Convenciones: x adelante, y a la izquierda, θ en rad (positivo = izquierda),
 * distancias en cm en el orden FL, FR, L, R (NAN o <= 0 = sin dato), v y w en [-1, 1].
 */
#ifndef NAV_H
#define NAV_H

#include <stdint.h>

#ifndef NAV_MAX_POINTS
#define NAV_MAX_POINTS 200u
#endif

typedef enum {
    NAV_FOLLOW = 0, NAV_TURN, NAV_SHIFT, NAV_BESIDE, NAV_DONE, NAV_BLOCKED
} NavState_t;

typedef struct {
    float v_cruise;       /* 0–1, fracción de v_max                              */
    float d_stop;         /* cm                                                  */
    float d_slow;         /* cm                                                  */
    float lookahead;      /* m                                                   */
    float goal_tol;       /* m                                                   */
    float goal_tol_avoid; /* m: si hay algo junto a la meta, basta con esto      */
    float offset;         /* m: separación del rodeo                             */
    float offset_step;    /* m extra cada vez que se vuelve a topar              */
    float turn_w;         /* 0–1, giro en sitio                                  */
    float turn_extra;     /* grados extra después de ver libre                   */
    float max_avoid_s;    /* s esquivando sin avanzar -> bloqueado               */
    float shift_cap;      /* m máximos al separarse de la ruta                   */
    uint8_t reuse_side;   /* se topa con lo mismo al volver: mismo lado          */
    float side_min;       /* cm: laterales más cerca que esto = el propio robot  */
} NavParams_t;

typedef struct {
    const float (*wp)[2];
    uint16_t n;
    float v_max, w_max;   /* m/s y rad/s del robot (para pure pursuit)           */
    NavParams_t p;
    NavState_t state;
    uint16_t idx, best_idx;
    int16_t last_hit_idx;
    float side, cur_offset, last_offset;
    float turn_t, th_turn0, clear_at;   /* clear_at < 0 = todavía no ve libre    */
    uint8_t seen_obstacle, has_clear_from;
    float clear_from[2], beside_from[2], shift_from[2];
    float avoid_t;
    uint16_t avoids;
} Nav_t;

/* Odometría de encoders (+ yaw del IMU si hay). */
typedef struct {
    float x, y, th;
    int32_t last_l, last_r;
    float yaw0;
    uint8_t started, has_yaw0;
} Odom_t;

void       Nav_DefaultParams(NavParams_t *p);
/* wp: puntos (x, y) en m en el marco de la pose al empezar (no se copian). */
void       Nav_Init(Nav_t *nav, const float (*wp)[2], uint16_t n, float v_max, float w_max,
                    const NavParams_t *p);
NavState_t Nav_Step(Nav_t *nav, float x, float y, float th, const float dist_cm[4], float dt,
                    float *v, float *w);
/* Código para el evento WS: 0 sigue, 1 gira, 2 rodea, 3 llegó, 4 bloqueado. */
uint8_t    Nav_StateCode(NavState_t s);
float      Nav_Progress(const Nav_t *nav);

void Odom_Reset(Odom_t *o);
/* m_per_tick y track_m del robot; yaw_deg = NAN si no hay IMU. */
void Odom_Update(Odom_t *o, int32_t enc_l, int32_t enc_r, float yaw_deg,
                 float m_per_tick_l, float m_per_tick_r, float track_m);

#endif /* NAV_H */
