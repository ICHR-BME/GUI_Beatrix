/* Reproduce en C las entradas que vio nav.py y escribe v, w, estado e índice (tests/test_firmware.py).
 * stdin: n v_cruise d_stop d_slow v_max w_max / n líneas "x y" / líneas "x y th fl fr l r dt" */
#include <stdio.h>
#include "../../firmware/stm32/nav.h"
static float wp[NAV_MAX_POINTS][2];
int main(void)
{
    unsigned n; NavParams_t p; Nav_t nav; float vm, wm;
    Nav_DefaultParams(&p);
    if (scanf("%u %f %f %f %f %f", &n, &p.v_cruise, &p.d_stop, &p.d_slow, &vm, &wm) != 6) return 1;
    for (unsigned i = 0; i < n; i++) if (scanf("%f %f", &wp[i][0], &wp[i][1]) != 2) return 1;
    Nav_Init(&nav, (const float (*)[2])wp, (uint16_t)n, vm, wm, &p);
    float x, y, th, d[4], dt, v, w;
    while (scanf("%f %f %f %f %f %f %f %f", &x, &y, &th, &d[0], &d[1], &d[2], &d[3], &dt) == 8) {
        NavState_t s = Nav_Step(&nav, x, y, th, d, dt, &v, &w);
        printf("%.4f %.4f %d %u\n", v, w, (int)s, nav.idx);
    }
    return 0;
}
