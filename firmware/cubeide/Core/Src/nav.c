/*
 * nav.c — Ver nav.h. Port 1:1 de control_gui/nav.py (PathFollower); si cambias uno,
 * cambia el otro (tests/test_firmware.py compara ambos paso a paso).
 */
#include "nav.h"
#include <math.h>
#include <stddef.h>

#ifndef M_PI
#define M_PI 3.14159265358979f
#endif
#define DEG2RAD(d) ((d) * (float)M_PI / 180.f)
#define REAR_MARGIN 0.25f   /* m: del sensor lateral a la cola + holgura */

static float wrapf(float a) { return atan2f(sinf(a), cosf(a)); }
static float clampf(float x, float lo, float hi) { return x < lo ? lo : (x > hi ? hi : x); }
static float hyp(float dx, float dy) { return sqrtf(dx * dx + dy * dy); }

void Nav_DefaultParams(NavParams_t *p)
{
    p->v_cruise = 0.5f;
    p->d_stop = 25.f;
    p->d_slow = 50.f;
    p->lookahead = 0.25f;
    p->goal_tol = 0.08f;
    p->goal_tol_avoid = 0.35f;
    p->offset = 0.35f;
    p->offset_step = 0.2f;
    p->turn_w = 0.6f;
    p->turn_extra = 20.f;
    p->max_avoid_s = 15.f;
    p->shift_cap = 0.8f;
    p->reuse_side = 1;
    p->side_min = 15.f;
}

void Nav_Init(Nav_t *nav, const float (*wp)[2], uint16_t n, float v_max, float w_max,
              const NavParams_t *p)
{
    nav->wp = wp;
    nav->n = n;
    nav->v_max = v_max > 1e-3f ? v_max : 1e-3f;
    nav->w_max = w_max > 1e-3f ? w_max : 1e-3f;
    if (p) nav->p = *p; else Nav_DefaultParams(&nav->p);
    nav->state = n >= 2 ? NAV_FOLLOW : NAV_DONE;
    nav->idx = nav->best_idx = 0;
    nav->last_hit_idx = -999;
    nav->side = 1.f;
    nav->cur_offset = nav->last_offset = 0.f;
    nav->turn_t = nav->th_turn0 = 0.f;
    nav->clear_at = -1.f;
    nav->seen_obstacle = nav->has_clear_from = 0;
    nav->avoid_t = 0.f;
    nav->avoids = 0;
}

uint8_t Nav_StateCode(NavState_t s)
{
    switch (s) {
    case NAV_FOLLOW: return 0;
    case NAV_TURN:   return 1;
    case NAV_SHIFT:
    case NAV_BESIDE: return 2;
    case NAV_DONE:   return 3;
    default:         return 4;
    }
}

float Nav_Progress(const Nav_t *nav)
{
    return (float)nav->idx / (float)(nav->n > 1 ? nav->n - 1 : 1);
}

/* ------------------------------------------------------------------ utilidades */
static uint16_t nearest_ahead(const Nav_t *nav, float x, float y, uint16_t window)
{
    float best = 1e9f;
    uint16_t bi = nav->idx;
    uint32_t end = (uint32_t)nav->idx + window;
    if (end > nav->n) end = nav->n;
    for (uint16_t i = nav->idx; i < end; i++) {
        float dx = nav->wp[i][0] - x, dy = nav->wp[i][1] - y;
        float d = dx * dx + dy * dy;
        if (d < best) { best = d; bi = i; }
    }
    return bi;
}

static void normal_at(const Nav_t *nav, uint16_t i, float *nx, float *ny)
{
    uint16_t a = i > 0 ? i - 1 : 0;
    uint16_t b = (i + 1 < nav->n) ? i + 1 : nav->n - 1;
    float dx = nav->wp[b][0] - nav->wp[a][0], dy = nav->wp[b][1] - nav->wp[a][1];
    float n = hyp(dx, dy);
    if (n <= 0.f) n = 1.f;
    *nx = -dy / n;
    *ny = dx / n;
}

static void point_at(const Nav_t *nav, uint16_t i, float offset, float *px, float *py)
{
    float nx, ny;
    normal_at(nav, i, &nx, &ny);
    *px = nav->wp[i][0] + nx * offset;
    *py = nav->wp[i][1] + ny * offset;
}

/* Pure pursuit sobre la ruta desplazada `offset` m a la izquierda. */
static void pursue(Nav_t *nav, float x, float y, float th, float offset, float l, float r,
                   float front, float slow, float *vn, float *wn)
{
    const NavParams_t *p = &nav->p;
    uint16_t ti = nav->idx;
    float tx, ty;
    while (ti < nav->n - 1) {
        point_at(nav, ti, offset, &tx, &ty);
        if (hyp(tx - x, ty - y) >= p->lookahead) break;
        ti++;
    }
    point_at(nav, ti, offset, &tx, &ty);
    float alpha = wrapf(atan2f(ty - y, tx - x) - th);
    if (fabsf(alpha) > DEG2RAD(60.f)) {                 /* muy desviado */
        float w = clampf(1.5f * alpha / (float)M_PI, -1.f, 1.f);
        if (fminf(l, r) < p->d_slow) {                  /* algo al costado: no girar en sitio */
            *vn = 0.3f * p->v_cruise;
            *wn = copysignf(0.35f, w);
            return;
        }
        *vn = 0.f;
        *wn = w;
        return;
    }
    float v = p->v_cruise * nav->v_max * slow;
    if (front < p->d_slow) {
        float k = (front - p->d_stop) / fmaxf(1.f, p->d_slow - p->d_stop);
        v *= fmaxf(0.35f, k);
    }
    float ld = fmaxf(1e-3f, hyp(tx - x, ty - y));
    float w = v * 2.f * sinf(alpha) / ld;
    /* casi alineado: derecho. Con la zona muerta del giro compensada en la STM32, un w
     * diminuto se volvería un volantazo y el carro zigzaguearía sobre la línea */
    if (fabsf(alpha) < DEG2RAD(3.f)) w = 0.f;
    float a = v / nav->v_max, b = w / nav->w_max;
    if (fabsf(b) > 1.f) { a /= fabsf(b); b = copysignf(1.f, b); }
    *vn = a;
    *wn = b;
}

static void start_turn(Nav_t *nav, float th, float fl, float fr, float l, float r,
                       float *vn, float *wn)
{
    const NavParams_t *p = &nav->p;
    if (nav->state == NAV_FOLLOW) {
        nav->best_idx = nav->idx;
        if (p->reuse_side && nav->avoids && (int)nav->idx - nav->last_hit_idx < 25) {
            nav->cur_offset = nav->last_offset + p->offset_step;   /* lo mismo otra vez */
        } else {
            nav->side = (l + fl) >= (r + fr) - 1.f ? 1.f : -1.f;  /* empate (±1 cm): izquierda */
            nav->cur_offset = p->offset;
        }
        nav->last_hit_idx = (int16_t)nav->idx;
        nav->avoids++;
    } else {
        nav->cur_offset += p->offset_step;
    }
    nav->last_offset = nav->cur_offset;
    nav->state = NAV_TURN;
    nav->turn_t = 0.f;
    nav->th_turn0 = th;
    nav->clear_at = -1.f;
    *vn = 0.f;
    *wn = p->turn_w * nav->side;
}

static float dist_or_far(float d) { return (isnan(d) || isinf(d) || d <= 0.f) ? 400.f : d; }

/* ------------------------------------------------------------------ paso */
NavState_t Nav_Step(Nav_t *nav, float x, float y, float th, const float dist_cm[4], float dt,
                    float *vn, float *wn)
{
    *vn = *wn = 0.f;
    if (nav->state == NAV_DONE || nav->state == NAV_BLOCKED) return nav->state;
    const NavParams_t *p = &nav->p;
    float fl = dist_or_far(dist_cm[0]), fr = dist_or_far(dist_cm[1]);
    float l = dist_or_far(dist_cm[2]), r = dist_or_far(dist_cm[3]);
    if (l < p->side_min) l = 400.f;        /* el propio robot (rueda, chasis), no un obstáculo */
    if (r < p->side_min) r = 400.f;
    float front = fminf(fl, fr);
    float gx = nav->wp[nav->n - 1][0], gy = nav->wp[nav->n - 1][1];

    if (nav->state == NAV_FOLLOW) {
        nav->idx = nearest_ahead(nav, x, y, 60);
        if (nav->idx + 6 >= nav->n && hyp(gx - x, gy - y) < p->goal_tol) {
            nav->state = NAV_DONE;
            return nav->state;
        }
        if (front < p->d_stop) { start_turn(nav, th, fl, fr, l, r, vn, wn); return nav->state; }
        nav->avoid_t = 0.f;
        pursue(nav, x, y, th, 0.f, l, r, front, 1.f, vn, wn);
        if (fminf(l, r) < 0.8f * p->d_stop) *wn = 0.f;  /* costado pegado: derecho */
        return nav->state;
    }

    /* -------- rodeo */
    nav->avoid_t += dt;
    if (nav->avoid_t > p->max_avoid_s) { nav->state = NAV_BLOCKED; return nav->state; }
    float obst_side = nav->side > 0 ? r : l;

    if (nav->state == NAV_TURN) {
        float swing = nav->side < 0 ? l : r;    /* girar en sitio barre la cola al lado contrario */
        float other = nav->side < 0 ? r : l;
        if (swing < 0.6f * p->d_stop && other > swing + 10.f) {
            nav->side = -nav->side;
            nav->turn_t = 0.f;
            nav->clear_at = -1.f;
            nav->th_turn0 = th;
        }
        nav->turn_t += dt;
        float turned = fabsf(wrapf(th - nav->th_turn0));
        if (front > p->d_slow && nav->clear_at < 0.f) nav->clear_at = turned;
        if (nav->clear_at >= 0.f && turned >= nav->clear_at + DEG2RAD(p->turn_extra)) {
            nav->state = NAV_SHIFT;
            nav->seen_obstacle = 0;
            nav->shift_from[0] = x; nav->shift_from[1] = y;
            return nav->state;
        }
        if (nav->turn_t > 3.5f) {               /* no se libera hacia ese lado */
            nav->side = -nav->side;
            nav->turn_t = 0.f;
            nav->clear_at = -1.f;
            nav->th_turn0 = th;
        }
        *wn = p->turn_w * nav->side;
        return nav->state;
    }

    if (front < p->d_stop) { start_turn(nav, th, fl, fr, l, r, vn, wn); return nav->state; }

    nav->idx = nearest_ahead(nav, x, y, 120);
    if (nav->idx + 3 >= nav->n && hyp(gx - x, gy - y) < p->goal_tol_avoid) {
        nav->state = NAV_DONE;                  /* la meta está tapada: llegar cerca cuenta */
        return nav->state;
    }
    if (nav->idx > nav->best_idx + 2) { nav->best_idx = nav->idx; nav->avoid_t = 0.f; }
    float nx, ny;
    normal_at(nav, nav->idx, &nx, &ny);
    float lateral = ((x - nav->wp[nav->idx][0]) * nx + (y - nav->wp[nav->idx][1]) * ny) * nav->side;

    if (nav->state == NAV_SHIFT) {
        float moved = hyp(x - nav->shift_from[0], y - nav->shift_from[1]);
        if (lateral >= nav->cur_offset - 0.05f || moved > p->shift_cap) {
            nav->state = NAV_BESIDE;
            nav->beside_from[0] = x; nav->beside_from[1] = y;
            nav->has_clear_from = 0;
        }
        *vn = 0.6f * p->v_cruise;
        return nav->state;
    }

    /* BESIDE */
    if (obst_side < 1.6f * p->d_slow) {
        nav->seen_obstacle = 1;
        nav->has_clear_from = 0;
    } else if (!nav->has_clear_from) {
        nav->has_clear_from = 1;
        nav->clear_from[0] = x; nav->clear_from[1] = y;
    }
    uint8_t gone = nav->has_clear_from &&
                   hyp(x - nav->clear_from[0], y - nav->clear_from[1]) >= REAR_MARGIN;
    float traveled = hyp(x - nav->beside_from[0], y - nav->beside_from[1]);
    if ((nav->seen_obstacle && gone) || (!nav->seen_obstacle && traveled > 0.6f)) {
        nav->state = NAV_FOLLOW;
        pursue(nav, x, y, th, 0.f, l, r, front, 1.f, vn, wn);
        return nav->state;
    }
    pursue(nav, x, y, th, nav->side * nav->cur_offset, l, r, front, 0.7f, vn, wn);
    if (obst_side < 0.5f * p->d_stop) *wn = 0.f;
    return nav->state;
}

/* ------------------------------------------------------------------ odometría */
void Odom_Reset(Odom_t *o)
{
    o->x = o->y = o->th = 0.f;
    o->started = 0;
    o->has_yaw0 = 0;
}

void Odom_Update(Odom_t *o, int32_t enc_l, int32_t enc_r, float yaw_deg,
                 float m_per_tick_l, float m_per_tick_r, float track_m)
{
    uint8_t has_yaw = !(isnan(yaw_deg) || isinf(yaw_deg));
    if (!o->started) {
        o->last_l = enc_l; o->last_r = enc_r;
        o->started = 1;
        if (has_yaw) { o->yaw0 = yaw_deg; o->has_yaw0 = 1; }
        return;
    }
    float dl = (float)(enc_l - o->last_l) * m_per_tick_l;
    float dr = (float)(enc_r - o->last_r) * m_per_tick_r;
    o->last_l = enc_l; o->last_r = enc_r;
    float ds = 0.5f * (dl + dr), dth;
    if (has_yaw) {
        if (!o->has_yaw0) { o->yaw0 = yaw_deg; o->has_yaw0 = 1; }
        float th_new = DEG2RAD(yaw_deg - o->yaw0);
        dth = wrapf(th_new - o->th);
    } else {
        dth = (dr - dl) / (track_m > 1e-3f ? track_m : 1e-3f);
    }
    float mid = o->th + 0.5f * dth;
    o->x += ds * cosf(mid);
    o->y += ds * sinf(mid);
    o->th += dth;
}
