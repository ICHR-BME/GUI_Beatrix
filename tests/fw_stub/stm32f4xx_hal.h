/* HAL mínimo para compilar ctrl_link.c en la PC (tests/test_firmware.py). */
#ifndef FW_STUB_HAL_H
#define FW_STUB_HAL_H
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <math.h>
typedef enum { HAL_OK } HAL_StatusTypeDef;
#define HAL_UART_STATE_READY 0x20
typedef struct { uint32_t gState; } UART_HandleTypeDef;
typedef struct { int id; } GPIO_TypeDef;
static GPIO_TypeDef ga = {'A'}, gb = {'B'}, gc = {'C'}, gd = {'D'}, gh = {'H'};
#define GPIOA (&ga)
#define GPIOB (&gb)
#define GPIOC (&gc)
#define GPIOD (&gd)
#define GPIOH (&gh)
static uint32_t fake_tick = 1000;
static inline uint32_t HAL_GetTick(void) { return fake_tick; }
static inline HAL_StatusTypeDef HAL_UART_Transmit_IT(UART_HandleTypeDef *h, uint8_t *d, uint16_t n)
{ (void)h; fwrite(d, 1, n, stdout); return HAL_OK; }
static inline HAL_StatusTypeDef HAL_UART_Receive_IT(UART_HandleTypeDef *h, uint8_t *d, uint16_t n)
{ (void)h; (void)d; (void)n; return HAL_OK; }
#define __HAL_UART_CLEAR_OREFLAG(h)
#endif
