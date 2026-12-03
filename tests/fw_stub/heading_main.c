/* Escenarios sintéticos para heading.c. Imprime "nombre valor" por línea. */
#include <math.h>
#include <stdio.h>
#include "heading.h"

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
    return 0;
}
