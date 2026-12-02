/*
 * ctrl_link.h — Enlace STM32 <-> Beatrix Control Link (GUI) por UART / Bluetooth.
 *
 * Probado para STM32F446RE (Nucleo) con HAL. Sirve con cualquier UART:
 *   - HC-05/HC-06 en USART6 (PC6 = TX -> RXD del módulo, PC7/D9 = RX <- TXD del módulo)
 *     En Beatrix USART1 (PA9/PA10) no sirve: PA9 = D8 es del encoder derecho.
 *   - o el cable USB del Nucleo (USART2, Virtual COM del ST-Link) para pruebas.
 *
 * Requisitos en CubeMX: UART en modo Asynchronous, 8N1, mismo baud que la GUI,
 * y "USARTx global interrupt" habilitado en NVIC.
 *
 * Protocolo (texto, una línea por mensaje, termina en '\n'):
 *   STM32 -> PC:  t_ms,r,y,u
 *   PC -> STM32:  R,<ref>   M,<0|1>   D,<v>,<w>   S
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

/* Si no llega un "D" en este tiempo, los comandos manuales regresan a 0. */
#ifndef CTRL_LINK_DRIVE_TIMEOUT_MS
#define CTRL_LINK_DRIVE_TIMEOUT_MS 500u
#endif

typedef struct {
    volatile float   ref;        /* referencia pedida por la GUI (modo auto)      */
    volatile uint8_t manual;     /* 0 = automático, 1 = manual                    */
    volatile float   v;          /* manual: avance  [-1, 1]                        */
    volatile float   w;          /* manual: giro    [-1, 1]                        */
    volatile uint8_t stop;       /* 1 cuando llegó "S"; bórralo tú tras atenderlo */
    volatile uint32_t last_drive_ms;
    volatile uint32_t rx_count;  /* comandos válidos recibidos (debug)            */
} CtrlLink_t;

extern CtrlLink_t ctrl;

void    CtrlLink_Init(UART_HandleTypeDef *huart, float initial_ref);
void    CtrlLink_Poll(void);                       /* llamar seguido en el while(1) */
uint8_t CtrlLink_Send(float r, float y, float u);  /* 1 = enviado, 0 = UART ocupado */
void    CtrlLink_Print(const char *msg);           /* texto libre -> consola GUI    */
float   CtrlLink_ManualV(void);                    /* v con watchdog                */
float   CtrlLink_ManualW(void);                    /* w con watchdog                */

void CtrlLink_OnRxCplt(UART_HandleTypeDef *huart);
void CtrlLink_OnTxCplt(UART_HandleTypeDef *huart);
void CtrlLink_OnError(UART_HandleTypeDef *huart);

#endif /* CTRL_LINK_H */
