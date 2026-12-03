/*
 * sensors.h — MPU6050 (0x68) y QMC5883P (0x2C) en I2C1 (PB8 SCL / PB9 SDA).
 */
#ifndef SENSORS_H
#define SENSORS_H

#include "stm32f4xx_hal.h"
#include <stdint.h>

typedef struct {
    float ax, ay, az;   /* g        */
    float gx, gy, gz;   /* °/s      */
    float temp_c;
} Mpu_t;

uint8_t Mpu_Init(I2C_HandleTypeDef *hi2c);                 /* 1 = ok                    */
uint8_t Mpu_Read(Mpu_t *out);                              /* 1 = ok, lectura en ráfaga  */

uint8_t Qmc_Init(I2C_HandleTypeDef *hi2c);                 /* 1 = QMC5883P encontrado    */
/* 1 = muestra nueva en m[0..2] (cuentas, ±8 G → 3750 por gauss), 0 = sin dato nuevo,
 * -1 = error de I2C o saturado */
int     Qmc_Read(float m[3]);

#endif
