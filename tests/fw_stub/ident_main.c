/* Imprime la entrada de una prueba de identificación (una línea por tick) o codifica.
 * uso: ident_main gen type u0 x lo hi pre hold post bit order periods binary seed
 *      ident_main enc   (codifica una serie fija) */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "ident.h"

int main(int argc, char **argv)
{
    if (argc >= 2 && !strcmp(argv[1], "enc")) {
        int32_t l[25], r[25];
        for (int k = 0; k < 25; k++) { l[k] = k * k - 3 * k; r[k] = -7 * k + (k % 5) * 40; }
        char out[4 * 25 + 1];
        uint8_t cs = Ident_Encode(l, r, 25, 0, 0, out);
        printf("%s %02X\n", out, cs);
        return 0;
    }
    if (argc < 15) return 2;
    IdentCfg_t c = {0};
    c.type = (uint8_t)atoi(argv[2]); c.u0 = strtof(argv[3], 0); c.x = strtof(argv[4], 0);
    c.lo = strtof(argv[5], 0); c.hi = strtof(argv[6], 0);
    c.pre_ms = strtoul(argv[7], 0, 10); c.hold_ms = strtoul(argv[8], 0, 10);
    c.post_ms = strtoul(argv[9], 0, 10); c.bit_ms = strtoul(argv[10], 0, 10);
    c.order = (uint8_t)atoi(argv[11]); c.periods = (uint8_t)atoi(argv[12]);
    c.binary = (uint8_t)atoi(argv[13]); c.seed = strtoul(argv[14], 0, 10);
    const char *err = Ident_Check(&c, 4000);
    if (err) { printf("ERR %s\n", err); return 0; }
    Ident_t s;
    Ident_Init(&s, &c);
    uint32_t n = Ident_TotalMs(&c) / IDENT_TICK_MS;
    for (uint32_t k = 0; k < n; k++) printf("%.6f\n", Ident_Next(&s));
    return 0;
}
