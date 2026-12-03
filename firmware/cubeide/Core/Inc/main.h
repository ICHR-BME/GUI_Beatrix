/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.h
  * @brief          : Header for main.c file.
  *                   This file contains the common defines of the application.
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2026 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */

/* Define to prevent recursive inclusion -------------------------------------*/
#ifndef __MAIN_H
#define __MAIN_H

#ifdef __cplusplus
extern "C" {
#endif

/* Includes ------------------------------------------------------------------*/
#include "stm32f4xx_hal.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */

/* USER CODE END Includes */

/* Exported types ------------------------------------------------------------*/
/* USER CODE BEGIN ET */

/* USER CODE END ET */

/* Exported constants --------------------------------------------------------*/
/* USER CODE BEGIN EC */

/* USER CODE END EC */

/* Exported macro ------------------------------------------------------------*/
/* USER CODE BEGIN EM */

/* USER CODE END EM */

void HAL_TIM_MspPostInit(TIM_HandleTypeDef *htim);

/* Exported functions prototypes ---------------------------------------------*/
void Error_Handler(void);

/* USER CODE BEGIN EFP */

/* USER CODE END EFP */

/* Private defines -----------------------------------------------------------*/
#define B1_Pin GPIO_PIN_13
#define B1_GPIO_Port GPIOC
#define B1_EXTI_IRQn EXTI15_10_IRQn
#define IN3_Pin GPIO_PIN_0
#define IN3_GPIO_Port GPIOC
#define IN2_Pin GPIO_PIN_1
#define IN2_GPIO_Port GPIOC
#define EN_A_izq_Pin GPIO_PIN_0
#define EN_A_izq_GPIO_Port GPIOA
#define EN_B_der_Pin GPIO_PIN_1
#define EN_B_der_GPIO_Port GPIOA
#define USART_TX_Pin GPIO_PIN_2
#define USART_TX_GPIO_Port GPIOA
#define USART_RX_Pin GPIO_PIN_3
#define USART_RX_GPIO_Port GPIOA
#define IN4_Pin GPIO_PIN_4
#define IN4_GPIO_Port GPIOA
#define US2_ECHO_OLD_Pin GPIO_PIN_5
#define US2_ECHO_OLD_GPIO_Port GPIOA
#define ENC_L_A_Pin GPIO_PIN_6
#define ENC_L_A_GPIO_Port GPIOA
#define ENC_L_B_Pin GPIO_PIN_7
#define ENC_L_B_GPIO_Port GPIOA
#define IN1_Pin GPIO_PIN_0
#define IN1_GPIO_Port GPIOB
#define US3_ECHO_Pin GPIO_PIN_10
#define US3_ECHO_GPIO_Port GPIOB
#define US3_ECHO_EXTI_IRQn EXTI15_10_IRQn
#define US2_TRIG_Pin GPIO_PIN_7
#define US2_TRIG_GPIO_Port GPIOC
#define US2_ECHO_Pin GPIO_PIN_8
#define US2_ECHO_GPIO_Port GPIOC
#define US2_ECHO_EXTI_IRQn EXTI9_5_IRQn
#define ENC_R_B_Pin GPIO_PIN_8
#define ENC_R_B_GPIO_Port GPIOA
#define ENC_R_A_Pin GPIO_PIN_9
#define ENC_R_A_GPIO_Port GPIOA
#define US4_TRIG_Pin GPIO_PIN_10
#define US4_TRIG_GPIO_Port GPIOA
#define TMS_Pin GPIO_PIN_13
#define TMS_GPIO_Port GPIOA
#define TCK_Pin GPIO_PIN_14
#define TCK_GPIO_Port GPIOA
#define Bluetooth_TX_Pin GPIO_PIN_10
#define Bluetooth_TX_GPIO_Port GPIOC
#define Bluetooth_RX_Pin GPIO_PIN_11
#define Bluetooth_RX_GPIO_Port GPIOC
#define US4_ECHO_Pin GPIO_PIN_3
#define US4_ECHO_GPIO_Port GPIOB
#define US4_ECHO_EXTI_IRQn EXTI3_IRQn
#define US3_TRIG_Pin GPIO_PIN_4
#define US3_TRIG_GPIO_Port GPIOB
#define US1_ECHO_Pin GPIO_PIN_6
#define US1_ECHO_GPIO_Port GPIOB
#define US1_ECHO_EXTI_IRQn EXTI9_5_IRQn
#define US1_TRIG_Pin GPIO_PIN_5
#define US1_TRIG_GPIO_Port GPIOB

/* USER CODE BEGIN Private defines */

/* USER CODE END Private defines */

#ifdef __cplusplus
}
#endif

#endif /* __MAIN_H */
