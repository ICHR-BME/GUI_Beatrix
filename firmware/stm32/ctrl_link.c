/*
 * ctrl_link.c — ver ctrl_link.h
 * Sin printf de flotantes (no hace falta -u _printf_float) y sin bloquear:
 * RX por interrupción byte a byte, TX por interrupción con buffer propio.
 */
#include "ctrl_link.h"
#include <stdlib.h>
#include <string.h>

CtrlLink_t ctrl;

static UART_HandleTypeDef *s_huart;
static uint8_t  s_rx_byte;
static uint8_t  s_rx_ring[256];
static volatile uint8_t s_rx_head, s_rx_tail;   /* uint8_t: da la vuelta solo */
static char     s_line[64];
static uint8_t  s_line_len;
static char     s_tx[96];

/* ------------------------------------------------------------ utilidades */
static char *put_int(char *p, int32_t v)
{
    char tmp[12];
    int n = 0;
    uint32_t a;
    if (v < 0) { *p++ = '-'; a = (uint32_t)(-(v + 1)) + 1u; } else { a = (uint32_t)v; }
    do { tmp[n++] = (char)('0' + a % 10u); a /= 10u; } while (a);
    while (n) *p++ = tmp[--n];
    return p;
}

/* float con 4 decimales; NaN -> "nan" */
static char *put_float(char *p, float x)
{
    if (x != x) { memcpy(p, "nan", 3); return p + 3; }
    if (x > 2.0e5f) x = 2.0e5f;
    if (x < -2.0e5f) x = -2.0e5f;
    int32_t s = (int32_t)(x * 10000.0f + (x >= 0 ? 0.5f : -0.5f));
    if (s < 0) { *p++ = '-'; s = -s; }
    p = put_int(p, s / 10000);
    *p++ = '.';
    int32_t frac = s % 10000;
    *p++ = (char)('0' + frac / 1000);
    *p++ = (char)('0' + (frac / 100) % 10);
    *p++ = (char)('0' + (frac / 10) % 10);
    *p++ = (char)('0' + frac % 10);
    return p;
}

static float clamp1(float x) { return x > 1.f ? 1.f : (x < -1.f ? -1.f : x); }

/* ------------------------------------------------------------ API */
void CtrlLink_Init(UART_HandleTypeDef *huart, float initial_ref)
{
    s_huart = huart;
    memset((void *)&ctrl, 0, sizeof(ctrl));
    ctrl.ref = initial_ref;
    s_rx_head = s_rx_tail = 0;
    s_line_len = 0;
    HAL_UART_Receive_IT(s_huart, &s_rx_byte, 1);
}

static void handle_line(char *l)
{
    char *a = strchr(l, ',');
    char *arg1 = a ? a + 1 : NULL;
    switch (l[0]) {
    case 'R': case 'r':
        if (arg1) { ctrl.ref = strtof(arg1, NULL); ctrl.rx_count++; }
        break;
    case 'M': case 'm':
        if (arg1) { ctrl.manual = (uint8_t)(atoi(arg1) != 0); ctrl.v = ctrl.w = 0; ctrl.rx_count++; }
        break;
    case 'D': case 'd':
        if (arg1) {
            char *b = strchr(arg1, ',');
            ctrl.v = clamp1(strtof(arg1, NULL));
            ctrl.w = b ? clamp1(strtof(b + 1, NULL)) : 0.f;
            ctrl.last_drive_ms = HAL_GetTick();
            ctrl.rx_count++;
        }
        break;
    case 'S': case 's':
        ctrl.v = ctrl.w = 0;
        ctrl.stop = 1;
        ctrl.rx_count++;
        break;
    default:
        break;
    }
}

void CtrlLink_Poll(void)
{
    while (s_rx_tail != s_rx_head) {
        char c = (char)s_rx_ring[s_rx_tail++];
        if (c == '\r') continue;
        if (c == '\n') {
            s_line[s_line_len] = '\0';
            if (s_line_len) handle_line(s_line);
            s_line_len = 0;
        } else if (s_line_len < sizeof(s_line) - 1) {
            s_line[s_line_len++] = c;
        } else {
            s_line_len = 0; /* línea demasiado larga: descartar */
        }
    }
}

uint8_t CtrlLink_Send(float r, float y, float u)
{
    if (s_huart->gState != HAL_UART_STATE_READY) return 0; /* sigue mandando la anterior */
    char *p = s_tx;
    p = put_int(p, (int32_t)HAL_GetTick());
    *p++ = ',';
    p = put_float(p, r); *p++ = ',';
    p = put_float(p, y); *p++ = ',';
    p = put_float(p, u); *p++ = '\n';
    return HAL_UART_Transmit_IT(s_huart, (uint8_t *)s_tx, (uint16_t)(p - s_tx)) == HAL_OK;
}

void CtrlLink_Print(const char *msg)
{
    uint32_t t0 = HAL_GetTick();
    while (s_huart->gState != HAL_UART_STATE_READY && HAL_GetTick() - t0 < 50) {}
    size_t n = strlen(msg);
    if (n > sizeof(s_tx) - 2) n = sizeof(s_tx) - 2;
    memcpy(s_tx, msg, n);
    s_tx[n++] = '\n';
    HAL_UART_Transmit_IT(s_huart, (uint8_t *)s_tx, (uint16_t)n);
}

float CtrlLink_ManualV(void)
{
    return (HAL_GetTick() - ctrl.last_drive_ms > CTRL_LINK_DRIVE_TIMEOUT_MS) ? 0.f : ctrl.v;
}

float CtrlLink_ManualW(void)
{
    return (HAL_GetTick() - ctrl.last_drive_ms > CTRL_LINK_DRIVE_TIMEOUT_MS) ? 0.f : ctrl.w;
}

/* ------------------------------------------------------------ callbacks */
void CtrlLink_OnRxCplt(UART_HandleTypeDef *huart)
{
    if (huart != s_huart) return;
    uint8_t next = (uint8_t)(s_rx_head + 1);
    if (next != s_rx_tail) { s_rx_ring[s_rx_head] = s_rx_byte; s_rx_head = next; }
    HAL_UART_Receive_IT(s_huart, &s_rx_byte, 1);
}

void CtrlLink_OnTxCplt(UART_HandleTypeDef *huart) { (void)huart; }

void CtrlLink_OnError(UART_HandleTypeDef *huart)
{
    if (huart != s_huart) return;
    /* overrun/ruido típico del Bluetooth: limpiar y seguir escuchando */
    __HAL_UART_CLEAR_OREFLAG(huart);
    HAL_UART_Receive_IT(s_huart, &s_rx_byte, 1);
}

#if CTRL_LINK_DEFINE_HAL_CALLBACKS
void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart) { CtrlLink_OnRxCplt(huart); }
void HAL_UART_TxCpltCallback(UART_HandleTypeDef *huart) { CtrlLink_OnTxCplt(huart); }
void HAL_UART_ErrorCallback(UART_HandleTypeDef *huart)  { CtrlLink_OnError(huart); }
#endif
