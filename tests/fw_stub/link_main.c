/* Alimenta líneas por stdin a ctrl_link.c y escribe lo que responde la "STM32". */
#include "../../firmware/stm32/ctrl_link.c"
static UART_HandleTypeDef h = {HAL_UART_STATE_READY};
int main(void)
{
    char buf[128];
    CtrlLink_Init(&h, 1.0f);
    while (fgets(buf, sizeof buf, stdin)) {
        if (buf[0] == '#') {                       /* consultas del test */
            float v = -1; uint16_t n;
            const float (*wp)[2] = CtrlLink_Path(&n);
            if (!strncmp(buf, "#start", 6)) { int s = CtrlLink_PathTakeStart(&v); printf("start=%d v=%g\n", s, v); }
            if (!strncmp(buf, "#abort", 6)) printf("abort=%d\n", CtrlLink_PathTakeAbort());
            if (!strncmp(buf, "#path", 5)) printf("n=%u last=%g,%g run=%d\n", n, n ? wp[n-1][0] : 0, n ? wp[n-1][1] : 0, CtrlLink_PathRunning());
            if (!strncmp(buf, "#status", 7)) CtrlLink_PathStatus(12, 2);
            if (!strncmp(buf, "#end", 4)) CtrlLink_PathEnd(1);
        } else {
            for (char *c = buf; *c; c++) { s_rx_byte = (uint8_t)*c; CtrlLink_OnRxCplt(&h); }
        }
        do { CtrlLink_Poll(); CtrlLink_OnTxCplt(&h); } while (s_msgq_count);
        fflush(stdout);
    }
    return 0;
}
