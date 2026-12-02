/* beatrix_pins.h — generado por GUI Beatrix 2026-12-02 14:36
 * NO lo edites a mano: cambia los pines en la pestaña "Pines" y vuelve a generarlo.
 * Las señales de timer/USART/I2C también hay que configurarlas en CubeMX (.ioc);
 * abajo está la lista de lo que tiene que decir CubeMX. */
#ifndef BEATRIX_PINS_H
#define BEATRIX_PINS_H

#include "stm32f4xx_hal.h"

/* Ultrasónico 1 · TRIG — D3 · PB3 */
#define US1_TRIG_PORT  GPIOB
#define US1_TRIG_PIN   GPIO_PIN_3
/* Ultrasónico 1 · ECHO — D10 · PB6  [TIM4_CH1 input capture] */
#define US1_ECHO_PORT  GPIOB
#define US1_ECHO_PIN   GPIO_PIN_6
/* US2_TRIG   pendiente — Ultrasónico 2 · TRIG */
/* US2_ECHO   pendiente — Ultrasónico 2 · ECHO */
/* US3_TRIG   pendiente — Ultrasónico 3 · TRIG */
/* US3_ECHO   pendiente — Ultrasónico 3 · ECHO */
/* US4_TRIG   pendiente — Ultrasónico 4 · TRIG */
/* US4_ECHO   pendiente — Ultrasónico 4 · ECHO */
/* Encoder der. · A (verde) — D7 · PA8  [TIM1 encoder] */
#define ENC_R_A_PORT  GPIOA
#define ENC_R_A_PIN   GPIO_PIN_8
/* Encoder der. · B (amarillo) — D8 · PA9  [TIM1 encoder] */
#define ENC_R_B_PORT  GPIOA
#define ENC_R_B_PIN   GPIO_PIN_9
/* Encoder izq. · A (verde) — D11 · PA7  [TIM3 encoder] */
#define ENC_L_A_PORT  GPIOA
#define ENC_L_A_PIN   GPIO_PIN_7
/* Encoder izq. · B (amarillo) — D12 · PA6  [TIM3 encoder] */
#define ENC_L_B_PORT  GPIOA
#define ENC_L_B_PIN   GPIO_PIN_6
/* IMU (giroscopio + magnetómetro) · SDA — D14 · PB9  [I2C1] */
#define IMU_SDA_PORT  GPIOB
#define IMU_SDA_PIN   GPIO_PIN_9
/* IMU · SCL — D15 · PB8  [I2C1] */
#define IMU_SCL_PORT  GPIOB
#define IMU_SCL_PIN   GPIO_PIN_8
/* Bluetooth · TX de la STM32 → RXD del HC-05 — PC6 (morpho)  [USART6] */
#define BT_TX_PORT  GPIOC
#define BT_TX_PIN   GPIO_PIN_6
/* Bluetooth · RX de la STM32 ← TXD del HC-05 — D9 · PC7  [USART6] */
#define BT_RX_PORT  GPIOC
#define BT_RX_PIN   GPIO_PIN_7
/* MOT_L_PWM  pendiente — Motor izq. · PWM */
/* MOT_L_IN1  pendiente — Motor izq. · IN1 / DIR */
/* MOT_L_IN2  pendiente — Motor izq. · IN2 */
/* MOT_R_PWM  pendiente — Motor der. · PWM */
/* MOT_R_IN1  pendiente — Motor der. · IN1 / DIR */
/* MOT_R_IN2  pendiente — Motor der. · IN2 */

/* Posición física de cada ultrasónico (orden de d1..d4 en la telemetría) */
#define US1_POSITION  "FL"
#define US2_POSITION  "FR"
#define US3_POSITION  "L"
#define US4_POSITION  "R"

/* Tabla para reasignar en caliente (comando P,<señal>,<pin>) — solo GPIO simples */
#define BEATRIX_RUNTIME_PINS(X) \
    X(US1_TRIG, "PB3") \
    X(US1_ECHO, "PB6") \
    X(US2_TRIG, "NONE") \
    X(US2_ECHO, "NONE") \
    X(US3_TRIG, "NONE") \
    X(US3_ECHO, "NONE") \
    X(US4_TRIG, "NONE") \
    X(US4_ECHO, "NONE") \
    X(MOT_L_IN1, "NONE") \
    X(MOT_L_IN2, "NONE") \
    X(MOT_R_IN1, "NONE") \
    X(MOT_R_IN2, "NONE")

/* Lista para CubeMX:
 *   US1_ECHO: PB6 → TIM4_CH1 input capture
 *   ENC_R: TIM1 encoder (pines PA8/PA9)
 *   ENC_L: TIM3 encoder (pines PA7/PA6)
 *   IMU: I2C1 (I2C, 100/400 kHz)
 *   BT: USART6 Asynchronous 8N1 + NVIC global interrupt
 */

#endif /* BEATRIX_PINS_H */
