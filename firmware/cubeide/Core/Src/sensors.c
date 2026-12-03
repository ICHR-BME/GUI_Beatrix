/* sensors.c — drivers de MPU6050 y QMC5883P. Ver sensors.h */
#include "sensors.h"

#define MPU_ADDR   (0x68u << 1)
#define QMC_ADDR   (0x2Cu << 1)

/* QMC5883P (registros según la hoja de datos de QST) */
#define QMC_CHIP_ID   0x00   /* debe leer 0x80 */
#define QMC_DATA      0x01   /* X LSB, X MSB, Y LSB, Y MSB, Z LSB, Z MSB */
#define QMC_STATUS    0x09   /* bit0 DRDY, bit1 OVFL */
#define QMC_CTRL1     0x0A   /* OSR2[7:6] OSR1[5:4] ODR[3:2] MODE[1:0] */
#define QMC_CTRL2     0x0B   /* SOFT_RST[7] SELF_TEST[6] RNG[3:2] SET_RESET[1:0] */
#define QMC_AXIS_DEF  0x29   /* 0x06 = signos de los ejes (ejemplo de la hoja de datos) */

static I2C_HandleTypeDef *s_i2c;
static I2C_HandleTypeDef *s_qi2c;

static uint8_t wr(uint16_t addr, uint8_t reg, uint8_t v)
{
    return HAL_I2C_Mem_Write(s_i2c ? s_i2c : s_qi2c, addr, reg, 1, &v, 1, 5) == HAL_OK;
}

/* ------------------------------------------------------------ MPU6050 */
uint8_t Mpu_Init(I2C_HandleTypeDef *hi2c)
{
    uint8_t id = 0;
    s_i2c = hi2c;
    if (HAL_I2C_IsDeviceReady(hi2c, MPU_ADDR, 2, 5) != HAL_OK) return 0;
    if (HAL_I2C_Mem_Read(hi2c, MPU_ADDR, 0x75, 1, &id, 1, 5) != HAL_OK) return 0;
    /* WHO_AM_I = 0x68 en el original; algunos clones dicen 0x70/0x72/0x98: se aceptan */
    if (!wr(MPU_ADDR, 0x6B, 0x80)) return 0;            /* reset */
    HAL_Delay(100);
    if (!wr(MPU_ADDR, 0x6B, 0x01)) return 0;            /* despierta, reloj = PLL del gyro X */
    wr(MPU_ADDR, 0x19, 0x09);                           /* SMPLRT: 1 kHz / 10 = 100 Hz */
    wr(MPU_ADDR, 0x1A, 0x03);                           /* DLPF 44 Hz */
    wr(MPU_ADDR, 0x1B, 0x08);                           /* gyro ±500 °/s (65.5 LSB por °/s) */
    wr(MPU_ADDR, 0x1C, 0x00);                           /* acel ±2 g (16384 LSB por g) */
    HAL_Delay(50);
    return 1;
}

uint8_t Mpu_Read(Mpu_t *o)
{
    uint8_t b[14];
    if (HAL_I2C_Mem_Read(s_i2c, MPU_ADDR, 0x3B, 1, b, 14, 3) != HAL_OK) return 0;
#define S16(i) ((float)(int16_t)((b[i] << 8) | b[(i) + 1]))
    o->ax = S16(0) / 16384.f;
    o->ay = S16(2) / 16384.f;
    o->az = S16(4) / 16384.f;
    o->temp_c = S16(6) / 340.f + 36.53f;
    o->gx = S16(8) / 65.5f;
    o->gy = S16(10) / 65.5f;
    o->gz = S16(12) / 65.5f;
#undef S16
    return 1;
}

/* ------------------------------------------------------------ QMC5883P */
uint8_t Qmc_Init(I2C_HandleTypeDef *hi2c)
{
    uint8_t id = 0;
    s_qi2c = hi2c;
    if (HAL_I2C_IsDeviceReady(hi2c, QMC_ADDR, 2, 5) != HAL_OK) return 0;
    if (HAL_I2C_Mem_Read(hi2c, QMC_ADDR, QMC_CHIP_ID, 1, &id, 1, 5) != HAL_OK || id != 0x80) return 0;
    uint8_t v;
    v = 0x80; HAL_I2C_Mem_Write(hi2c, QMC_ADDR, QMC_CTRL2, 1, &v, 1, 5);      /* soft reset */
    HAL_Delay(10);
    v = 0x06; HAL_I2C_Mem_Write(hi2c, QMC_ADDR, QMC_AXIS_DEF, 1, &v, 1, 5);
    /* OSR2 = 4 (10), OSR1 = 8 (00), ODR = 50 Hz (01), modo continuo (11) */
    v = 0x87; HAL_I2C_Mem_Write(hi2c, QMC_ADDR, QMC_CTRL1, 1, &v, 1, 5);
    HAL_Delay(50);
    /* rango ±8 G (10), set/reset encendido (00): aguanta el campo de los motores */
    v = 0x08; HAL_I2C_Mem_Write(hi2c, QMC_ADDR, QMC_CTRL2, 1, &v, 1, 5);
    HAL_Delay(20);
    return 1;
}

int Qmc_Read(float m[3])
{
    uint8_t st = 0, b[6];
    if (HAL_I2C_Mem_Read(s_qi2c, QMC_ADDR, QMC_STATUS, 1, &st, 1, 3) != HAL_OK) return -1;
    if (!(st & 0x01)) return 0;
    if (HAL_I2C_Mem_Read(s_qi2c, QMC_ADDR, QMC_DATA, 1, b, 6, 3) != HAL_OK) return -1;
    if (st & 0x02) return -1;                           /* saturado: campo > 8 G */
    m[0] = (float)(int16_t)(b[0] | (b[1] << 8));
    m[1] = (float)(int16_t)(b[2] | (b[3] << 8));
    m[2] = (float)(int16_t)(b[4] | (b[5] << 8));
    return 1;
}
