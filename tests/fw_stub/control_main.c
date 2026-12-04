/* Pruebas de control.c (las leyes de control, sin HAL). Imprime "ok" o el primer fallo. */
#include <math.h>
#include <stdio.h>
#include "control.h"

#define CHECK(c, msg) do { if (!(c)) { printf("FALLA: %s\n", msg); return 1; } } while (0)

int main(void)
{
    /* [1] PI: integra, satura y no se enrolla */
    PI_t pi = {0.3f, 1.5f, 0.f, 999.f};
    float u = PI_Step(&pi, 100.f, 0.05f);
    CHECK(fabsf(u - (30.f + 7.5f)) < 1e-3f, "PI kp*e + ki*e*dt");
    for (int i = 0; i < 2000; i++) u = PI_Step(&pi, 5000.f, 0.05f);
    CHECK(u == 999.f, "PI satura en out_max");
    const float wound = pi.integral;
    CHECK(wound < 999.f, "PI anti-windup: la integral no pasa del límite");
    u = PI_Step(&pi, -100.f, 0.05f);
    CHECK(u < 999.f, "PI sale de saturación en cuanto el error cambia de signo");
    PI_Reset(&pi);
    CHECK(pi.integral == 0.f, "PI_Reset");

    /* [2] mezcla: conserva la proporción al saturar */
    float l, r;
    Control_MixVW(0.8f, 0.4f, &l, &r);
    CHECK(fabsf(r - 1.f) < 1e-6f && fabsf(l - 0.4f / 1.2f) < 1e-6f, "mezcla normaliza manteniendo l/r");
    Control_MixVW(0.3f, -0.1f, &l, &r);
    CHECK(fabsf(l - 0.4f) < 1e-6f && fabsf(r - 0.2f) < 1e-6f, "mezcla sin saturar");

    /* [3] zona muerta: 0 sigue siendo 0, cualquier giro arranca en dz */
    CHECK(Control_TurnDeadzone(0.f, 0.25f) == 0.f, "dz: sin giro");
    CHECK(fabsf(Control_TurnDeadzone(0.1f, 0.25f) - 0.325f) < 1e-6f, "dz: 0.25 + 0.75*0.1");
    CHECK(fabsf(Control_TurnDeadzone(-0.1f, 0.25f) + 0.325f) < 1e-6f, "dz: signo");
    CHECK(Control_TurnDeadzone(1.f, 0.25f) == 1.f, "dz: tope 1");
    CHECK(Control_TurnDeadzone(0.1f, 0.f) == 0.1f, "dz = 0 la apaga");

    /* [5] pure pursuit: ω = 2 v sin(α)/L, recto dentro de la banda */
    CHECK(Control_PurePursuit(0.5f, 0.02f, 0.7f, 0.0524f) == 0.f, "pure pursuit: banda muerta");
    CHECK(fabsf(Control_PurePursuit(0.5f, 0.5f, 0.7f, 0.0524f) - 0.5f * 2.f * sinf(0.5f) / 0.7f) < 1e-6f,
          "pure pursuit: curvatura");

    /* [6] rampa */
    CHECK(Control_Ramp(0.f, 500.f, 40.f) == 40.f && Control_Ramp(100.f, 90.f, 40.f) == 90.f, "rampa");
    printf("ok\n");
    return 0;
}
