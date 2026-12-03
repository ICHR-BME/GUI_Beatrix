/* beatrix_pins.h — generado por GUI Beatrix 2026-12-03 11:16
 * NO lo edites a mano: cambia los pines en la pestaña "Pines" y vuelve a generarlo.
 * Las señales de timer/USART/I2C también hay que configurarlas en CubeMX (.ioc);
 * abajo está la lista de lo que tiene que decir CubeMX. */
#ifndef BEATRIX_PINS_H
#define BEATRIX_PINS_H

#include "stm32f4xx_hal.h"

/* Ultrasónico 1 (frontal der.) · TRIG — D4 · PB5  [GPIO_Output] */
#define US1_TRIG_PORT  GPIOB
#define US1_TRIG_PIN   GPIO_PIN_5
/* Ultrasónico 1 (frontal der.) · ECHO — D10 · PB6  [TIM4_CH1 input capture disponible; firmware: EXTI6] */
#define US1_ECHO_PORT  GPIOB
#define US1_ECHO_PIN   GPIO_PIN_6
/* Ultrasónico 2 (costado der.) · TRIG — D9 · PC7  [GPIO_Output] */
#define US2_TRIG_PORT  GPIOC
#define US2_TRIG_PIN   GPIO_PIN_7
/* Ultrasónico 2 (costado der.) · ECHO — D13 · PA5  [EXTI5] */
#define US2_ECHO_PORT  GPIOA
#define US2_ECHO_PIN   GPIO_PIN_5
/* Ultrasónico 3 (frontal izq.) · TRIG — D5 · PB4  [GPIO_Output] */
#define US3_TRIG_PORT  GPIOB
#define US3_TRIG_PIN   GPIO_PIN_4
/* Ultrasónico 3 (frontal izq.) · ECHO — D6 · PB10  [EXTI10] */
#define US3_ECHO_PORT  GPIOB
#define US3_ECHO_PIN   GPIO_PIN_10
/* Ultrasónico 4 (costado izq.) · TRIG — D2 · PA10  [GPIO_Output] */
#define US4_TRIG_PORT  GPIOA
#define US4_TRIG_PIN   GPIO_PIN_10
/* Ultrasónico 4 (costado izq.) · ECHO — D3 · PB3  [EXTI3] */
#define US4_ECHO_PORT  GPIOB
#define US4_ECHO_PIN   GPIO_PIN_3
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
/* I2C1 · SDA (MPU6050, HMC5883L, OLED) — D14 · PB9  [I2C1] */
#define IMU_SDA_PORT  GPIOB
#define IMU_SDA_PIN   GPIO_PIN_9
/* I2C1 · SCL (MPU6050, HMC5883L, OLED) — D15 · PB8  [I2C1] */
#define IMU_SCL_PORT  GPIOB
#define IMU_SCL_PIN   GPIO_PIN_8
/* Bluetooth · TX de la STM32 → RXD del HC-05 — PC10 (morpho)  [USART3] */
#define BT_TX_PORT  GPIOC
#define BT_TX_PIN   GPIO_PIN_10
/* Bluetooth · RX de la STM32 ← TXD del HC-05 — PC11 (morpho)  [USART3] */
#define BT_RX_PORT  GPIOC
#define BT_RX_PIN   GPIO_PIN_11
/* Motor izq. · ENA (PWM) — A0 · PA0  [TIM2_CH1 PWM] */
#define MOT_L_PWM_PORT  GPIOA
#define MOT_L_PWM_PIN   GPIO_PIN_0
/* Motor izq. · IN1 — A3 · PB0  [GPIO_Output] */
#define MOT_L_IN1_PORT  GPIOB
#define MOT_L_IN1_PIN   GPIO_PIN_0
/* Motor izq. · IN2 — A4 · PC1  [GPIO_Output] */
#define MOT_L_IN2_PORT  GPIOC
#define MOT_L_IN2_PIN   GPIO_PIN_1
/* Motor der. · ENB (PWM) — A1 · PA1  [TIM2_CH2 PWM] */
#define MOT_R_PWM_PORT  GPIOA
#define MOT_R_PWM_PIN   GPIO_PIN_1
/* Motor der. · IN3 — A5 · PC0  [GPIO_Output] */
#define MOT_R_IN1_PORT  GPIOC
#define MOT_R_IN1_PIN   GPIO_PIN_0
/* Motor der. · IN4 — A2 · PA4  [GPIO_Output] */
#define MOT_R_IN2_PORT  GPIOA
#define MOT_R_IN2_PIN   GPIO_PIN_4

/* Posición física de cada ultrasónico (orden de d1..d4 en la telemetría) */
#define US1_POSITION  "FR"
#define US2_POSITION  "R"
#define US3_POSITION  "FL"
#define US4_POSITION  "L"

/* Tabla para reasignar en caliente (comando P,<señal>,<pin>) — solo GPIO simples */
#define BEATRIX_RUNTIME_PINS(X) \
    X(US1_TRIG, "PB5") \
    X(US1_ECHO, "PB6") \
    X(US2_TRIG, "PC7") \
    X(US2_ECHO, "PA5") \
    X(US3_TRIG, "PB4") \
    X(US3_ECHO, "PB10") \
    X(US4_TRIG, "PA10") \
    X(US4_ECHO, "PB3") \
    X(MOT_L_IN1, "PB0") \
    X(MOT_L_IN2, "PC1") \
    X(MOT_R_IN1, "PC0") \
    X(MOT_R_IN2, "PA4")

/* Lista para CubeMX:
 *   US1_TRIG: PB5 → GPIO_Output
 *   US1_ECHO: PB6 → EXTI6 (Rising/Falling)
 *   US2_TRIG: PC7 → GPIO_Output
 *   US2_ECHO: PA5 → EXTI5 (Rising/Falling)
 *   US3_TRIG: PB4 → GPIO_Output
 *   US3_ECHO: PB10 → EXTI10 (Rising/Falling)
 *   US4_TRIG: PA10 → GPIO_Output
 *   US4_ECHO: PB3 → EXTI3 (Rising/Falling)
 *   ENC_R: TIM1 encoder (pines PA8/PA9)
 *   ENC_L: TIM3 encoder (pines PA7/PA6)
 *   IMU: I2C1 (I2C, 100/400 kHz)
 *   BT: USART3 Asynchronous 8N1 + NVIC global interrupt
 *   MOT_L_PWM: PA0 → TIM2_CH1 PWM
 *   MOT_L_IN1: PB0 → GPIO_Output
 *   MOT_L_IN2: PC1 → GPIO_Output
 *   MOT_R_PWM: PA1 → TIM2_CH2 PWM
 *   MOT_R_IN1: PC0 → GPIO_Output
 *   MOT_R_IN2: PA4 → GPIO_Output
 */

#endif /* BEATRIX_PINS_H */
