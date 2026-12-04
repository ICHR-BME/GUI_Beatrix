/* Imprime la entrada de una prueba de identificación (una línea "izq der" por tick) o codifica.
 * uso: ident_main gen type u0 x lo hi pre hold post bit order periods binary seed
 *                     base d1 d2 ramp dwell amp period gap dir
 *      ident_main enc   (codifica una serie fija de 5 canales) */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ident.h"

int main(int argc, char **argv)
{
    if (argc >= 2 && !strcmp(argv[1], "enc")) {
        int32_t v[25][IDENT_CH];
        for (int k = 0; k < 25; k++) {
            v[k][0] = (k % 7) * 100 - 300; v[k][1] = -v[k][0];
            v[k][2] = k * k - 3 * k; v[k][3] = -7 * k + (k % 5) * 40; v[k][4] = k * 123 - 900;
            v[k][5] = (k * 37) % 400 - 200;
        }
        const int32_t prev[IDENT_CH] = {0, 0, 0, 0, 0};
        char out[2 * IDENT_CH * 25 + 1];
        uint8_t cs = Ident_Encode((const int32_t (*)[IDENT_CH])v, 25, prev, out);
        printf("%s %02X\n", out, cs);
        return 0;
    }
    if (argc < 24) return 2;
    IdentCfg_t c = {0};
    c.type = (uint8_t)atoi(argv[2]); c.u0 = strtof(argv[3], 0); c.x = strtof(argv[4], 0);
    c.lo = strtof(argv[5], 0); c.hi = strtof(argv[6], 0);
    c.pre_ms = strtoul(argv[7], 0, 10); c.hold_ms = strtoul(argv[8], 0, 10);
    c.post_ms = strtoul(argv[9], 0, 10); c.bit_ms = strtoul(argv[10], 0, 10);
    c.order = (uint8_t)atoi(argv[11]); c.periods = (uint8_t)atoi(argv[12]);
    c.binary = (uint8_t)atoi(argv[13]); c.seed = strtoul(argv[14], 0, 10);
    c.base = strtof(argv[15], 0); c.d1 = strtof(argv[16], 0); c.d2 = strtof(argv[17], 0);
    c.ramp_ms = strtoul(argv[18], 0, 10); c.dwell_ms = strtoul(argv[19], 0, 10);
    c.amp = strtof(argv[20], 0); c.period_ms = strtoul(argv[21], 0, 10);
    c.gap_ms = strtoul(argv[22], 0, 10); c.dir = (int8_t)atoi(argv[23]);
    const char *err = Ident_Check(&c, 4000);
    if (err) { printf("ERR %s\n", err); return 0; }
    Ident_t s;
    Ident_Init(&s, &c);
    uint32_t n = Ident_TotalMs(&c) / IDENT_TICK_MS;
    for (uint32_t k = 0; k < n; k++) {
        float l, r;
        Ident_Next(&s, &l, &r);
        printf("%.6f %.6f\n", l, r);
    }
    return 0;
}
