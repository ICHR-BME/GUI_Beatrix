/*
 * ctrl_link.c — ver ctrl_link.h   (v2)
 * Sin printf de flotantes y sin bloquear: RX por interrupción byte a byte,
 * TX por interrupción; los mensajes cortos (OK, QS, QE…) esperan en una cola
 * y salen desde CtrlLink_Poll() cuando el UART está libre.
 */
#include "ctrl_link.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>

CtrlLink_t ctrl;

static UART_HandleTypeDef *s_huart;
static UART_HandleTypeDef *s_huart2;            /* espejo opcional (p. ej. USB del ST-Link) */
static uint8_t  s_rx_byte, s_rx_byte2;
static uint8_t  s_rx_ring[256];
static volatile uint8_t s_rx_head, s_rx_tail;   /* uint8_t: da la vuelta solo */
static char     s_line[64];
static uint8_t  s_line_len;
static char     s_tx[112];
static char     s_tx2[112];

/* cola de mensajes cortos */
#define MSGQ_N   6u
#define MSGQ_LEN 96u
static char    s_msgq[MSGQ_N][MSGQ_LEN];
static uint8_t s_msgq_head, s_msgq_count;

/* parámetros */
typedef struct { char name[12]; float value; } Param_t;
static Param_t s_params[CTRL_LINK_MAX_PARAMS];
static uint8_t s_nparams;

/* pines */
typedef struct { char name[12]; char pin[6]; } Pin_t;
static Pin_t   s_pins[CTRL_LINK_MAX_PINS];
static uint8_t s_npins;

/* rutina */
typedef struct { float v, w; uint32_t ms; } Seg_t;
static Seg_t    s_segs[CTRL_LINK_MAX_SEGMENTS];
static uint16_t s_nsegs;
static float    s_wp[CTRL_LINK_MAX_WAYPOINTS][2];
static uint16_t s_nwp;
static int32_t  s_wsum;                       /* Σ x_mm + 3·y_mm de lo recibido (para W,R) */
static volatile uint8_t s_w_run, s_w_start, s_w_abort;
static float    s_w_v;
static volatile uint8_t  s_r_run;
static uint16_t s_r_idx;
static uint32_t s_r_t;
static uint16_t s_r_loops;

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

/* float con 1 decimal (distancias, yaw) */
static char *put_float1(char *p, float x)
{
    if (x != x) { memcpy(p, "nan", 3); return p + 3; }
    int32_t s = (int32_t)(x * 10.0f + (x >= 0 ? 0.5f : -0.5f));
    if (s < 0) { *p++ = '-'; s = -s; }
    p = put_int(p, s / 10);
    *p++ = '.';
    *p++ = (char)('0' + s % 10);
    return p;
}

static float clamp1(float x) { return x > 1.f ? 1.f : (x < -1.f ? -1.f : x); }

static void copy_name(char *dst, const char *src, size_t n)
{
    size_t i = 0;
    while (i < n - 1 && src[i] && src[i] != ',' && src[i] != '\r' && src[i] != '\n') { dst[i] = src[i]; i++; }
    dst[i] = '\0';
}

static void queue_msg(const char *a, const char *b)
{
    if (s_msgq_count >= MSGQ_N) return;                 /* cola llena: se pierde */
    char *d = s_msgq[(s_msgq_head + s_msgq_count) % MSGQ_N];
    size_t n = 0;
    while (*a && n < MSGQ_LEN - 2) d[n++] = *a++;
    while (b && *b && n < MSGQ_LEN - 2) d[n++] = *b++;
    d[n++] = '\n';
    d[n] = '\0';
    s_msgq_count++;
}

static void queue_msg_int(const char *prefix, int32_t v)
{
    char num[12];
    char *e = put_int(num, v);
    *e = '\0';
    queue_msg(prefix, num);
}

static uint8_t uart_ready(void) { return s_huart->gState == HAL_UART_STATE_READY; }

/* Manda s_tx[0..n) por el UART principal y, si está libre, una copia por el espejo */
static uint8_t tx_start(uint16_t n)
{
    if (s_huart2 && s_huart2->gState == HAL_UART_STATE_READY) {
        memcpy(s_tx2, s_tx, n);
        HAL_UART_Transmit_IT(s_huart2, (uint8_t *)s_tx2, n);
    }
    return HAL_UART_Transmit_IT(s_huart, (uint8_t *)s_tx, n) == HAL_OK;
}

static void flush_queue(void)
{
    if (!s_msgq_count || !uart_ready()) return;
    char *m = s_msgq[s_msgq_head];
    size_t n = strlen(m);
    memcpy(s_tx, m, n);
    s_msgq_head = (uint8_t)((s_msgq_head + 1) % MSGQ_N);
    s_msgq_count--;
    tx_start((uint16_t)n);
}

/* ------------------------------------------------------------ API */
void CtrlLink_Init(UART_HandleTypeDef *huart, float initial_ref)
{
    s_huart = huart;
    memset((void *)&ctrl, 0, sizeof(ctrl));
    ctrl.ref = initial_ref;
    s_rx_head = s_rx_tail = 0;
    s_line_len = 0;
    s_msgq_head = s_msgq_count = 0;
    s_nsegs = 0;
    s_r_run = 0;
    HAL_UART_Receive_IT(s_huart, &s_rx_byte, 1);
}

void CtrlLink_AddMirror(UART_HandleTypeDef *huart)
{
    s_huart2 = huart;
    if (huart) HAL_UART_Receive_IT(huart, &s_rx_byte2, 1);
}

static void set_param(const char *name, float v)
{
    for (uint8_t i = 0; i < s_nparams; i++)
        if (strcmp(s_params[i].name, name) == 0) { s_params[i].value = v; return; }
    if (s_nparams < CTRL_LINK_MAX_PARAMS) {
        copy_name(s_params[s_nparams].name, name, sizeof(s_params[0].name));
        s_params[s_nparams].value = v;
        s_nparams++;
    }
}

__attribute__((weak)) void CtrlLink_OnInfo(void) {}
__attribute__((weak)) void CtrlLink_OnCommand(const char *line) { (void)line; queue_msg("ERR comando no soportado", NULL); }

static void routine_stop(uint8_t notify);

void CtrlLink_RoutineAbort(void)
{
    routine_stop(1);
}

uint8_t CtrlLink_QueueFree(void)
{
    return (uint8_t)(MSGQ_N - s_msgq_count);
}

void CtrlLink_SetParam(const char *name, float value)
{
    set_param(name, value);
}

float CtrlLink_Param(const char *name, float default_value)
{
    for (uint8_t i = 0; i < s_nparams; i++)
        if (strcmp(s_params[i].name, name) == 0) return s_params[i].value;
    return default_value;
}

static void set_pin(const char *name, const char *pin)
{
    for (uint8_t i = 0; i < s_npins; i++)
        if (strcmp(s_pins[i].name, name) == 0) { copy_name(s_pins[i].pin, pin, sizeof(s_pins[0].pin)); return; }
    if (s_npins < CTRL_LINK_MAX_PINS) {
        copy_name(s_pins[s_npins].name, name, sizeof(s_pins[0].name));
        copy_name(s_pins[s_npins].pin, pin, sizeof(s_pins[0].pin));
        s_npins++;
    }
}

uint8_t CtrlLink_ParsePin(const char *t, GPIO_TypeDef **port, uint16_t *pin)
{
    if (!t || (t[0] != 'P' && t[0] != 'p')) return 0;
    GPIO_TypeDef *p;
    switch (t[1] | 0x20) {
    case 'a': p = GPIOA; break;
    case 'b': p = GPIOB; break;
    case 'c': p = GPIOC; break;
    case 'd': p = GPIOD; break;
#ifdef GPIOH
    case 'h': p = GPIOH; break;
#endif
    default: return 0;
    }
    char *end;
    long n = strtol(t + 2, &end, 10);
    if (end == t + 2 || n < 0 || n > 15) return 0;
    *port = p;
    *pin = (uint16_t)(1u << n);
    return 1;
}

uint8_t CtrlLink_GetPin(const char *signal, GPIO_TypeDef **port, uint16_t *pin)
{
    for (uint8_t i = 0; i < s_npins; i++)
        if (strcmp(s_pins[i].name, signal) == 0) return CtrlLink_ParsePin(s_pins[i].pin, port, pin);
    return 0;
}

static void routine_stop(uint8_t notify)
{
    if (s_r_run && notify) queue_msg("QE", NULL);
    s_r_run = 0;
}

static void path_stop(void)
{
    if (s_w_run || s_w_start) {
        queue_msg("WE,0", NULL);
        s_w_abort = 1;
    }
    s_w_run = s_w_start = 0;
}

static void handle_line(char *l)
{
    char *a = strchr(l, ',');
    char *arg1 = a ? a + 1 : NULL;
    char *b = arg1 ? strchr(arg1, ',') : NULL;
    char *arg2 = b ? b + 1 : NULL;
    switch (l[0]) {
    case 'R': case 'r':
        if (arg1) { ctrl.ref = strtof(arg1, NULL); ctrl.rx_count++; }
        break;
    case 'M': case 'm':
        if (arg1) {
            int m = atoi(arg1);
            m = m < 0 ? 0 : (m > 2 ? 2 : m);
            /* el mismo modo otra vez (la GUI lo manda al reconectar el Bluetooth) no corta
             * la ruta ni la rutina que la STM32 está corriendo sola */
            const uint8_t same = (uint8_t)m == ctrl.mode;
            ctrl.mode = (uint8_t)m;
            ctrl.manual = (uint8_t)(ctrl.mode == CTRL_MODE_MANUAL);
            ctrl.v = ctrl.w = 0;
            if (!same) {
                routine_stop(1);
                path_stop();
            }
            ctrl.rx_count++;
            queue_msg_int("OK modo ", ctrl.mode);
        }
        break;
    case 'D': case 'd':
        if (arg1) {
            ctrl.v = clamp1(strtof(arg1, NULL));
            ctrl.w = arg2 ? clamp1(strtof(arg2, NULL)) : 0.f;
            ctrl.last_drive_ms = HAL_GetTick();
            ctrl.rx_count++;
        }
        break;
    case 'S': case 's':
        ctrl.v = ctrl.w = 0;
        ctrl.stop = 1;
        routine_stop(1);
        path_stop();
        ctrl.rx_count++;
        break;
    case 'K': case 'k':
        if (arg1 && arg2) {
            char name[12];
            copy_name(name, arg1, sizeof(name));
            set_param(name, strtof(arg2, NULL));
            ctrl.rx_count++;
            queue_msg("OK ", name);
        }
        break;
    case 'P': case 'p':
        if (arg1 && arg2) {
            char name[12];
            GPIO_TypeDef *port; uint16_t pin;
            copy_name(name, arg1, sizeof(name));
            if (CtrlLink_ParsePin(arg2, &port, &pin)) { set_pin(name, arg2); queue_msg("OK pin ", name); }
            else queue_msg("ERR pin ", name);
            ctrl.rx_count++;
        }
        break;
    case 'Z': case 'z':
        ctrl.zero = 1;
        ctrl.rx_count++;
        queue_msg("OK zero", NULL);
        break;
    case '?':
        {
            char num[8];
            char *e = put_int(num, CTRL_LINK_MAX_SEGMENTS);
            *e = '\0';
            queue_msg("INFO,beatrix fw=" CTRL_LINK_FW_VERSION " segs_max=", num);
            CtrlLink_OnInfo();
        }
        break;
    case 'W': case 'w':
        if (!arg1) break;
        switch (arg1[0] | 0x20) {
        case 'c':
            path_stop();
            s_nwp = 0;
            s_wsum = 0;
            queue_msg("OK ruta borrada", NULL);
            break;
        case 'a':
            if (arg2 && s_nwp < CTRL_LINK_MAX_WAYPOINTS) {
                char *c2 = strchr(arg2, ',');
                if (c2) {
                    const long xm = strtol(arg2, NULL, 10), ym = strtol(c2 + 1, NULL, 10);
                    s_wp[s_nwp][0] = (float)xm / 1000.f;
                    s_wp[s_nwp][1] = (float)ym / 1000.f;
                    s_wsum += (int32_t)(xm + 3 * ym);
                    s_nwp++;
                }
            } else if (s_nwp >= CTRL_LINK_MAX_WAYPOINTS) {
                queue_msg("ERR ruta llena", NULL);
            }
            break;
        case 'r':
            if (arg2) {                           /* W,R,v,n,suma: ¿llegaron todos? */
                char *e1 = strchr(arg2, ',');
                char *e2 = e1 ? strchr(e1 + 1, ',') : NULL;
                if (e1 && e2) {
                    const long n = strtol(e1 + 1, NULL, 10), sum = strtol(e2 + 1, NULL, 10);
                    if (n != (long)s_nwp || sum != (long)s_wsum) {
                        char num[24];
                        char *q = put_int(num, s_nwp);
                        *q++ = '/';
                        q = put_int(q, (int32_t)n);
                        *q = '\0';
                        queue_msg("ERR ruta incompleta ", num);
                        break;
                    }
                }
            }
            if (s_nwp >= 2) {
                s_w_v = arg2 ? strtof(arg2, NULL) : 0.5f;
                if (!(s_w_v > 0.f)) s_w_v = 0.5f;
                if (s_w_v > 1.f) s_w_v = 1.f;
                routine_stop(1);
                s_w_start = 1;
                s_w_abort = 0;
                s_w_run = 1;
                queue_msg_int("OK ruta ", s_nwp);
            } else {
                queue_msg("ERR ruta vacia", NULL);
            }
            break;
        case 'x':
            path_stop();
            break;
        default:
            break;
        }
        ctrl.rx_count++;
        break;
    case 'Q': case 'q':
        if (!arg1) break;
        switch (arg1[0] | 0x20) {
        case 'c':
            routine_stop(1);
            s_nsegs = 0;
            queue_msg("OK rutina borrada", NULL);
            break;
        case 'a':
            if (arg2 && s_nsegs < CTRL_LINK_MAX_SEGMENTS) {
                char *c2 = strchr(arg2, ',');
                char *c3 = c2 ? strchr(c2 + 1, ',') : NULL;
                if (c2 && c3) {
                    s_segs[s_nsegs].v = clamp1(strtof(arg2, NULL));
                    s_segs[s_nsegs].w = clamp1(strtof(c2 + 1, NULL));
                    s_segs[s_nsegs].ms = (uint32_t)strtoul(c3 + 1, NULL, 10);
                    s_nsegs++;
                }
            } else if (s_nsegs >= CTRL_LINK_MAX_SEGMENTS) {
                queue_msg("ERR rutina llena", NULL);
            }
            break;
        case 'r':
            if (s_nsegs) {
                s_r_loops = (uint16_t)(arg2 ? atoi(arg2) : 1);
                if (s_r_loops == 0) s_r_loops = 1;
                path_stop();
                s_r_idx = 0;
                s_r_t = 0;
                s_r_run = 1;
                queue_msg("QS,0", NULL);
            } else {
                queue_msg("ERR rutina vacia", NULL);
            }
            break;
        case 'x':
            routine_stop(1);
            break;
        default:
            break;
        }
        ctrl.rx_count++;
        break;
    case 'I': case 'i':
        CtrlLink_OnCommand(l);                             /* identificación: lo atiende main.c */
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
    flush_queue();
}

uint8_t CtrlLink_Send(float r, float y, float u)
{
    if (!uart_ready() || s_msgq_count) return 0;  /* ocupado o hay mensajes pendientes */
    char *p = s_tx;
    p = put_int(p, (int32_t)HAL_GetTick());
    *p++ = ',';
    p = put_float(p, r); *p++ = ',';
    p = put_float(p, y); *p++ = ',';
    p = put_float(p, u); *p++ = '\n';
    return tx_start((uint16_t)(p - s_tx));
}

uint8_t CtrlLink_SendLoop(const int16_t *v, uint8_t n)
{
    if (!uart_ready() || s_msgq_count) return 0;
    char *p = s_tx;
    *p++ = 'C'; *p++ = ',';
    p = put_int(p, (int32_t)HAL_GetTick());
    for (uint8_t i = 0; i < n && i < 12u; i++) { *p++ = ','; p = put_int(p, v[i]); }
    *p++ = '\n';
    return tx_start((uint16_t)(p - s_tx));
}

uint8_t CtrlLink_SendTelemetry(int32_t enc_l, int32_t enc_r, float yaw_deg,
                               float d1, float d2, float d3, float d4)
{
    if (!uart_ready() || s_msgq_count) return 0;
    char *p = s_tx;
    memcpy(p, "TEL,", 4); p += 4;
    p = put_int(p, (int32_t)HAL_GetTick()); *p++ = ',';
    p = put_int(p, enc_l); *p++ = ',';
    p = put_int(p, enc_r); *p++ = ',';
    p = put_float1(p, yaw_deg); *p++ = ',';
    p = put_float1(p, d1); *p++ = ',';
    p = put_float1(p, d2); *p++ = ',';
    p = put_float1(p, d3); *p++ = ',';
    p = put_float1(p, d4); *p++ = '\n';
    return tx_start((uint16_t)(p - s_tx));
}

void CtrlLink_Print(const char *msg)
{
    queue_msg(msg, NULL);
    flush_queue();
}

float CtrlLink_ManualV(void)
{
    return (HAL_GetTick() - ctrl.last_drive_ms > CTRL_LINK_DRIVE_TIMEOUT_MS) ? 0.f : ctrl.v;
}

float CtrlLink_ManualW(void)
{
    return (HAL_GetTick() - ctrl.last_drive_ms > CTRL_LINK_DRIVE_TIMEOUT_MS) ? 0.f : ctrl.w;
}

uint8_t CtrlLink_RoutineUpdate(uint32_t dt_ms, float *v, float *w)
{
    if (!s_r_run || !s_nsegs) return 0;
    s_r_t += dt_ms;
    while (s_r_t >= s_segs[s_r_idx].ms) {
        s_r_t -= s_segs[s_r_idx].ms;
        s_r_idx++;
        if (s_r_idx >= s_nsegs) {
            s_r_idx = 0;
            if (--s_r_loops == 0) {
                routine_stop(1);
                *v = 0.f; *w = 0.f;
                return 1;   /* este periodo todavía manda v = w = 0 */
            }
        }
        queue_msg_int("QS,", s_r_idx);
    }
    *v = s_segs[s_r_idx].v;
    *w = s_segs[s_r_idx].w;
    return 1;
}

uint8_t CtrlLink_RoutineRunning(void) { return s_r_run; }

uint8_t CtrlLink_PathTakeStart(float *v)
{
    if (!s_w_start) return 0;
    s_w_start = 0;
    if (v) *v = s_w_v;
    return 1;
}

uint8_t CtrlLink_PathTakeAbort(void)
{
    if (!s_w_abort) return 0;
    s_w_abort = 0;
    return 1;
}

const float (*CtrlLink_Path(uint16_t *n))[2]
{
    if (n) *n = s_nwp;
    return (const float (*)[2])s_wp;
}

void CtrlLink_PathStatus(uint16_t idx, uint8_t code)
{
    char buf[16], *e = put_int(buf, idx);
    *e++ = ',';
    e = put_int(e, code);
    *e = '\0';
    queue_msg("WS,", buf);
}

void CtrlLink_PathEnd(uint8_t arrived)
{
    if (s_w_run) queue_msg(arrived ? "WE,1" : "WE,0", NULL);
    s_w_run = s_w_start = 0;
}

uint8_t CtrlLink_PathRunning(void) { return s_w_run; }
uint16_t CtrlLink_RoutineLength(void) { return s_nsegs; }

/* ------------------------------------------------------------ callbacks */
void CtrlLink_OnRxCplt(UART_HandleTypeDef *huart)
{
    uint8_t *b;
    if (huart == s_huart) b = &s_rx_byte;
    else if (huart && huart == s_huart2) b = &s_rx_byte2;
    else return;
    uint8_t next = (uint8_t)(s_rx_head + 1);
    if (next != s_rx_tail) { s_rx_ring[s_rx_head] = *b; s_rx_head = next; }
    HAL_UART_Receive_IT(huart, b, 1);
}

void CtrlLink_OnTxCplt(UART_HandleTypeDef *huart) { (void)huart; }

void CtrlLink_OnError(UART_HandleTypeDef *huart)
{
    if (huart != s_huart && (!huart || huart != s_huart2)) return;
    /* overrun/ruido típico del Bluetooth: limpiar y seguir escuchando */
    __HAL_UART_CLEAR_OREFLAG(huart);
    HAL_UART_Receive_IT(huart, huart == s_huart ? &s_rx_byte : &s_rx_byte2, 1);
}

#if CTRL_LINK_DEFINE_HAL_CALLBACKS
void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart) { CtrlLink_OnRxCplt(huart); }
void HAL_UART_TxCpltCallback(UART_HandleTypeDef *huart) { CtrlLink_OnTxCplt(huart); }
void HAL_UART_ErrorCallback(UART_HandleTypeDef *huart)  { CtrlLink_OnError(huart); }
#endif
