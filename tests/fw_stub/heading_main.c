/* Escenarios sintéticos para heading.c. Imprime "nombre valor" por línea. */
#include <math.h>
#include <stdio.h>
#include "heading.h"
#include "control.h"

#define DT 0.01f
#define D2R 0.01745329252f

/* brújula falsa: eje vertical = vert, centro y radios distintos por eje, sentido dir */
static void fake_mag(float true_deg, int vert, float dir, float out[3])
{
    const float c[3] = {300.f, -200.f, 120.f}, r[3] = {1800.f, 1500.f, 1650.f};
    const float th = dir * true_deg * D2R;
    int a = vert == 0 ? 1 : 0, b = vert == 2 ? 1 : 2;
    out[a] = c[a] + r[a] * cosf(th);
    out[b] = c[b] + r[b] * sinf(th);
    out[vert] = c[vert] + 40.f;
}

int main(void)
{
    Heading_t h;
    HeadingMagCfg_t none = {0};

    /* 1) quieto 60 s con bias real 1.0 °/s y bias inicial 0 */
    Heading_Init(&h, 0.f);
    for (int i = 0; i < 6000; i++) Heading_Update(&h, 1.0f, 1.f, 1, NULL, &none, DT);
    printf("still_drift %.3f\n", h.yaw);
    printf("still_bias %.3f\n", h.bias);

    /* 2) gira 360° a 90 °/s con giro 3 % alto y bias 0.5 °/s mal estimado, luego avanza
     *    recto 60 s. Sin brújula y con brújula calibrada. */
    for (int use_mag = 0; use_mag < 2; use_mag++) {
        HeadingMagCfg_t cfg = {0.1f, 300.f, 120.f, 1.f / 1800.f, 1.f / 1650.f, 1, -1};
        Heading_Init(&h, 0.f);
        float truth = 0.f, m[3];
        for (int i = 0; i < 9000; i++) {
            const float w = i < 400 ? 90.f : 0.f;
            truth += w * DT;
            const float gz = 1.03f * w + 0.5f;
            const int new_m = (i % 2) == 0;
            if (new_m) fake_mag(truth, 1, -1.f, m);
            Heading_Update(&h, gz, 1.f, 0, (use_mag && new_m) ? m : NULL, &cfg, DT);
        }
        float err = h.yaw - truth;
        while (err > 180.f) err -= 360.f;
        while (err < -180.f) err += 360.f;
        printf("%s %.3f\n", use_mag ? "err_mag" : "err_gyro", err);
    }

    /* 3) imán cerca: |B| deformado, la brújula no debe usarse */
    {
        HeadingMagCfg_t cfg = {0.1f, 300.f, 120.f, 1.f / 1800.f, 1.f / 1650.f, 1, -1};
        Heading_Init(&h, 0.f);
        float m[3];
        fake_mag(90.f, 1, -1.f, m);
        m[0] = 300.f + 1.8f * (m[0] - 300.f);
        m[2] = 120.f + 1.8f * (m[2] - 120.f);
        Heading_Update(&h, 0.f, 1.f, 0, m, &cfg, DT);
        printf("disturbed_used %d\n", h.mag_used);
        printf("disturbed_yaw %.3f\n", h.yaw);
    }

    /* 4) calibración: eje y vertical, sentido −1, 2 vueltas a mano en 20 s */
    {
        Heading_Init(&h, 0.f);
        Heading_CalStart(&h);
        float truth = 0.f, m[3];
        for (int i = 0; i < 2000; i++) {
            truth += 36.f * DT;
            fake_mag(truth, 1, -1.f, m);
            Heading_Update(&h, 36.f, 1.f, 1, (i % 2) == 0 ? m : NULL, &none, DT);
        }
        HeadingCal_t r = Heading_CalFinish(&h);
        printf("cal_ok %d\n", r.ok);
        printf("cal_axes %d\n", r.cfg.axes);
        printf("cal_ox %.1f\n", r.cfg.ox);
        printf("cal_oy %.1f\n", r.cfg.oy);
        printf("cal_rx %.1f\n", 1.f / r.cfg.sx);
        printf("cal_ry %.1f\n", 1.f / r.cfg.sy);
        printf("cal_dir %d\n", r.cfg.dir);
        printf("cal_turns %.2f\n", r.turns);
    }

    /* 5) calibración con media vuelta: debe rechazarla */
    {
        Heading_Init(&h, 0.f);
        Heading_CalStart(&h);
        float truth = 0.f, m[3];
        for (int i = 0; i < 1000; i++) {
            truth += 18.f * DT;
            fake_mag(truth, 2, 1.f, m);
            Heading_Update(&h, 18.f, 1.f, 1, (i % 2) == 0 ? m : NULL, &none, DT);
        }
        HeadingCal_t r = Heading_CalFinish(&h);
        printf("half_ok %d\n", r.ok);
    }
    /* 6) ir recto: planta del fishhook (giro = 3.8 rad/s por unidad de w, tau 0.25 s) más una
     *    deriva constante de 8 °/s por el terreno. 10 s avanzando a v = 0.5 sin girar. */
    for (int wrong = 0; wrong < 2; wrong++) {
        HeadingHold_t hh = {0};
        float yaw = 0.f, rate = 0.f, max_err = 0.f, w_cmd;
        int warned = 0;
        for (int i = 0; i < 1000; i++) {
            uint8_t warn;
            const float meas = wrong ? -yaw : yaw;               /* yaw_sign al revés */
            w_cmd = HeadingHold_Step(&hh, 1, 0.5f, 0.f, meas, wrong ? -rate : rate, 2.f, 1.f, 3.8f, DT, &warn);
            warned |= warn;
            const float target = 3.8f * w_cmd * 57.2958f - 8.f;  /* °/s */
            rate += DT * (target - rate) / 0.25f;
            yaw += rate * DT;
            if (i > 300) { float e = fabsf(yaw); if (e > max_err) max_err = e; }
        }
        printf("%s %.3f\n", wrong ? "hold_wrong_yaw" : "hold_yaw", yaw);
        printf("%s %.3f\n", wrong ? "hold_wrong_maxerr" : "hold_maxerr", max_err);
        printf("%s %.3f\n", wrong ? "hold_wrong_final" : "hold_final", fabsf(yaw));
        printf("%s %d\n", wrong ? "hold_wrong_warn" : "hold_warn", warned);
    }
    /* 7) sin ir recto, la misma deriva: el robot se va */
    {
        float yaw = 0.f;
        for (int i = 0; i < 1000; i++) yaw += -8.f * DT;
        printf("nohold_yaw %.3f\n", yaw);
    }
    /* 8) al soltar el giro, espera a que deje de girar antes de fijar el rumbo */
    {
        HeadingHold_t hh = {0};
        uint8_t warn;
        float w1 = HeadingHold_Step(&hh, 1, 0.5f, 0.3f, 10.f, 60.f, 2.f, 1.f, 3.8f, DT, &warn);   /* girando */
        float w2 = HeadingHold_Step(&hh, 1, 0.5f, 0.f, 20.f, 60.f, 2.f, 1.f, 3.8f, DT, &warn);    /* soltó, aún gira */
        printf("turn_passthrough %d\n", w1 == 0.3f && w2 == 0.f && !hh.latched);
        for (int i = 0; i < 5; i++) HeadingHold_Step(&hh, 1, 0.5f, 0.f, 25.f, 5.f, 2.f, 1.f, 3.8f, DT, &warn);
        printf("latched_ref %.1f\n", hh.ref);
    }
    return 0;
}
