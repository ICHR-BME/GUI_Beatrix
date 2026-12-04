/*
 * ctrl_link.h — Enlace STM32 <-> GUI Beatrix por UART / Bluetooth.   (v2)
 *
 * Probado para STM32F446RE (Nucleo) con HAL. Sirve con cualquier UART:
 *   - HC-05/HC-06 en USART3 (PC10 = TX -> RXD del módulo, PC11 = RX <- TXD del módulo;
 *     CN7 pines 1 y 2). Así está cableado Beatrix.
 *   - o el cable USB del Nucleo (USART2, Virtual COM del ST-Link) para pruebas.
 *
 * Requisitos en CubeMX: UART en modo Asynchronous, 8N1, mismo baud que la GUI,
 * y "USARTx global interrupt" habilitado en NVIC.
 *
 * Protocolo (texto, una línea por mensaje, termina en '\n'):
 *   STM32 -> PC
 *     t_ms,r,y,u                          muestra del lazo de control (formato viejo)
 *     C,t_ms,rL,rR,yL,yR,uL,uR,g,gr       lazo de cada rueda: setpoint rL/rR y velocidad
 *                                         medida yL/yR (mm/s), PWM uL/uR (%), giro medido g y
 *                                         pedido gr (°/s, + = izquierda)  (CtrlLink_SendLoop)
 *     TEL,t_ms,encL,encR,yaw,d1,d2,d3,d4  telemetría del robot (CtrlLink_SendTelemetry)
 *     QS,<i> / QE                         la rutina guardada empezó el segmento i / terminó
 *     WS,<i>,<e> / WE,<r>                 ruta: va en el punto i, estado e / terminó (1 llegó)
 *     INFO,...  OK ...  ERR ...           respuestas
 *   PC -> STM32
 *     R,<ref>          referencia                 M,<0|1|2>   modo (auto/manual/evasión)
 *     D,<v>,<w>        manual, v y w en [-1,1]    S           paro (aborta rutina)
 *     K,<nombre>,<v>   parámetro (kp, d_stop…)    P,<señal>,<pin>  reasignar GPIO (ej. P,US1_TRIG,PB3)
 *     Q,C | Q,A,v,w,ms | Q,R,<veces> | Q,X        rutina guardada en la STM32
 *     W,C | W,A,x_mm,y_mm | W,R,<v>[,n,suma] | W,X   ruta para seguir con evasión (nav.c);
 *                      con n y suma (Σ x_mm + 3·y_mm) no arranca si faltó algún punto
 *     Z                encoders/odometría a cero  ?           pide INFO
 */
#ifndef CTRL_LINK_H
#define CTRL_LINK_H

#include "stm32f4xx_hal.h"
#include <stdint.h>

/* Pon 0 si tu proyecto ya define HAL_UART_RxCpltCallback / TxCplt / Error;
 * en ese caso llama tú a CtrlLink_OnRxCplt / OnTxCplt / OnError desde ellos. */
#ifndef CTRL_LINK_DEFINE_HAL_CALLBACKS
#define CTRL_LINK_DEFINE_HAL_CALLBACKS 1
#endif

#ifndef CTRL_LINK_DRIVE_TIMEOUT_MS
#define CTRL_LINK_DRIVE_TIMEOUT_MS 500u   /* sin "D" en este tiempo -> v = w = 0 */
#endif
#ifndef CTRL_LINK_MAX_SEGMENTS
#define CTRL_LINK_MAX_SEGMENTS 128u       /* 128 x 12 B = 1.5 KB de RAM */
#endif
#ifndef CTRL_LINK_MAX_PARAMS
#define CTRL_LINK_MAX_PARAMS     56u
#endif
#ifndef CTRL_LINK_MAX_PINS
#define CTRL_LINK_MAX_PINS 16u
#endif
#ifndef CTRL_LINK_MAX_WAYPOINTS
#define CTRL_LINK_MAX_WAYPOINTS 800u      /* 800 x 8 B = 6.4 KB de RAM: una vuelta de ~150 m cada 20 cm */
#endif
#define CTRL_LINK_FW_VERSION "2.2"

enum { CTRL_MODE_AUTO = 0, CTRL_MODE_MANUAL = 1, CTRL_MODE_AVOID = 2 };

typedef struct {
    volatile float    ref;          /* referencia (modo automático)                 */
    volatile uint8_t  mode;         /* CTRL_MODE_AUTO / MANUAL / AVOID              */
    volatile uint8_t  manual;       /* = (mode == CTRL_MODE_MANUAL), por compatibilidad */
    volatile float    v, w;         /* manual: avance y giro en [-1, 1]             */
    volatile uint8_t  stop;         /* 1 al llegar "S"; bórralo tú tras atenderlo    */
    volatile uint8_t  zero;         /* 1 al llegar "Z"; pon encoders en 0 y bórralo  */
    volatile uint32_t last_drive_ms;
    volatile uint32_t rx_count;     /* comandos válidos recibidos (debug)           */
} CtrlLink_t;

extern CtrlLink_t ctrl;

/* --- básico --- */
void    CtrlLink_Init(UART_HandleTypeDef *huart, float initial_ref);
/* Segundo UART que recibe lo mismo y puede mandar comandos (p. ej. USB del ST-Link). */
void    CtrlLink_AddMirror(UART_HandleTypeDef *huart);
void    CtrlLink_Poll(void);                       /* llamar seguido en el while(1)   */
uint8_t CtrlLink_Send(float r, float y, float u);  /* 1 = enviado, 0 = UART ocupado   */
uint8_t CtrlLink_SendLoop(const int16_t *v, uint8_t n);   /* "C,t,v0,v1,…" (enteros)   */
uint8_t CtrlLink_SendTelemetry(int32_t enc_l, int32_t enc_r, float yaw_deg,
                               float d1, float d2, float d3, float d4);  /* NAN = sin dato */
void    CtrlLink_Print(const char *msg);           /* texto libre -> consola de la GUI */
float   CtrlLink_ManualV(void);                    /* v con watchdog                  */
float   CtrlLink_ManualW(void);                    /* w con watchdog                  */

/* --- parámetros (K,nombre,valor) --- */
/* La STM32 también puede cambiar un parámetro (p. ej. al terminar de calibrar). */
void    CtrlLink_SetParam(const char *name, float value);
/* Lo llama ctrl_link después de contestar «?». El firmware puede definirla para agregar
 * su propio INFO (tiempo encendido, causa del último reinicio…). Por defecto no hace nada. */
void    CtrlLink_OnInfo(void);
/* Comandos que ctrl_link no conoce y deja al firmware (hoy: «I,…» de identificación). */
void    CtrlLink_OnCommand(const char *line);
/* Lugares libres en la cola de mensajes (para mandar datos en ráfaga sin perder líneas). */
uint8_t CtrlLink_QueueFree(void);
float   CtrlLink_Param(const char *name, float default_value);

/* --- pines reasignables (P,señal,pin) --- */
/* Regresa 1 y llena port/pin si la GUI mandó un pin para esa señal. */
uint8_t CtrlLink_GetPin(const char *signal, GPIO_TypeDef **port, uint16_t *pin);
/* Convierte "PB6" -> GPIOB / GPIO_PIN_6. Regresa 0 si el texto no es un pin. */
uint8_t CtrlLink_ParsePin(const char *text, GPIO_TypeDef **port, uint16_t *pin);

/* --- rutina guardada en la STM32 (Q,...) --- */
/* Llamar en cada periodo de control con dt en ms. Si hay rutina corriendo, regresa 1
 * y escribe v, w (en [-1,1]); si no, regresa 0 y no toca v, w. */
uint8_t CtrlLink_RoutineUpdate(uint32_t dt_ms, float *v, float *w);
uint8_t CtrlLink_RoutineRunning(void);
void    CtrlLink_RoutineAbort(void);
uint16_t CtrlLink_RoutineLength(void);

/* --- ruta con evasión (W,...) — ver nav.h y main_example.c --- */
/* Regresa 1 una sola vez cuando llega W,R (con >= 2 puntos); v = velocidad 0–1. */
uint8_t  CtrlLink_PathTakeStart(float *v);
/* Regresa 1 una sola vez si la GUI abortó la ruta (W,X, W,C, S o M). */
uint8_t  CtrlLink_PathTakeAbort(void);
const float (*CtrlLink_Path(uint16_t *n))[2];             /* puntos (x, y) en m        */
void     CtrlLink_PathStatus(uint16_t idx, uint8_t code);  /* manda WS,idx,code          */
void     CtrlLink_PathEnd(uint8_t arrived);                /* manda WE,1|0 y la da por terminada */
uint8_t  CtrlLink_PathRunning(void);

/* --- callbacks HAL --- */
void CtrlLink_OnRxCplt(UART_HandleTypeDef *huart);
void CtrlLink_OnTxCplt(UART_HandleTypeDef *huart);
void CtrlLink_OnError(UART_HandleTypeDef *huart);

#endif /* CTRL_LINK_H */
