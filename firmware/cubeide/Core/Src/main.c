/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.c
  * @brief          : Beatrix — firmware para la GUI (github.com/ICHR-BME/GUI_Beatrix)
  ******************************************************************************
  * Habla el protocolo de ctrl_link (D, M, R, S, K, Q, W, Z, ?; manda t,r,y,u y TEL).
  *
  *   Modo Automático (M,0): lazo de VELOCIDAD de rueda con un PI por lado (mm/s).
  *       r = referencia en mm/s (botón Enviar de la GUI), y = velocidad promedio medida,
  *       u = PWM promedio (−999…999). Es el lazo de PWM_challenge, ahora en ambos sentidos
  *       y con encoders por hardware (4× resolución).
  *   Modo Manual (M,1): D,v,w con watchdog de 500 ms (si se cae el Bluetooth, frena).
  *   Modo Evasión (M,2), rutinas (Q,...) y ruta con evasión (W,...) como en main_example.c.
  *
  * Seguridad: paro si el PWM se satura sin que la rueda se mueva (encoder al revés o rueda
  * trabada), y el modo Automático se detiene solo tras `auto_max_s` segundos.
  * Botón azul (B1): paro.
  *
  * Pines: firmware/stm32/PINOUT.md. Todo lo ajustable se cambia desde la GUI con K,<nombre>,<valor>.
  ******************************************************************************
  */
/* USER CODE END Header */
/* Includes ------------------------------------------------------------------*/
#include "main.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */
#include <math.h>
#include <stdio.h>
#include <string.h>
#include "ctrl_link.h"
#include "nav.h"
#include "heading.h"
#include "control.h"          /* todas las leyes de control: ver control.h */
#include "sensors.h"
#include "ident.h"
#include <stdlib.h>
#include "ssd1306.h"
#include "ssd1306_fonts.h"
/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */
/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */
#define TS_MS          10u      /* TIM6: lazo principal a 100 Hz                         */
#define SPEED_TICKS    5u       /* velocidad y PI cada 5 ticks = 50 ms                   */
#define TEL_EVERY      10u      /* TEL a 10 Hz                                           */
#define SEND_EVERY     5u       /* t,r,y,u a 10 Hz (en los ticks sin TEL)                */
#define US_EVERY       3u       /* un ultrasónico cada 30 ms                            */
#define PWM_MAX        999.0f   /* ARR de TIM2                                           */

/* Medido en PWM_challenge: 493.87 / 493.69 pulsos por vuelta contando un flanco de A.
 * Con el encoder por hardware (TI1 y TI2) son 4× más cuentas. Rueda de 102 mm.
 * Se cambian desde la GUI con los parámetros cpr_l, cpr_r (por flanco de A) y wheel_mm. */
#define WHEEL_D_MM     102.0f
#define PPR_L          493.87f
#define PPR_R          493.69f

#define MPU6050_ADDR   (0x68u << 1)
#define OLED_ADDR      (0x3Cu << 1)

/* Cableado: US1 frontal der., US2 costado der., US3 frontal izq., US4 costado izq. */
#define US_FL 2
#define US_FR 0
#define US_L  3
#define US_R  1
/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/
I2C_HandleTypeDef hi2c1;

TIM_HandleTypeDef htim1;
TIM_HandleTypeDef htim2;
TIM_HandleTypeDef htim3;
TIM_HandleTypeDef htim5;
TIM_HandleTypeDef htim6;

UART_HandleTypeDef huart2;
UART_HandleTypeDef huart3;

/* USER CODE BEGIN PV */
static volatile uint8_t tick_flag = 0;

/* encoders (cuentas x4, con signo: + = la rueda avanza) */
static int32_t enc_l = 0, enc_r = 0;
static float   speed_l = 0.f, speed_r = 0.f;      /* mm/s */

/* PI de velocidad de cada rueda (control.c [1]); se cambian con K,kp_l / ki_l / kp_r / ki_r.
 * Las ganancias se dan en % de PWM por mm/s (como el modelo identificado en MATLAB, SIMC) y
 * aquí se pasan a cuentas del timer (999 = 100 %). */
#define PI_PCT_TO_COUNTS  (PWM_MAX / 100.f)
static PI_t    pi_l = {0.5806f * PI_PCT_TO_COUNTS, 1.7822f * PI_PCT_TO_COUNTS, 0.f, PWM_MAX};
static PI_t    pi_r = {0.5309f * PI_PCT_TO_COUNTS, 1.6930f * PI_PCT_TO_COUNTS, 0.f, PWM_MAX};
static float   pwm_l = 0.f, pwm_r = 0.f;          /* −999…999 */
static float   tgt_l = 0.f, tgt_r = 0.f;          /* mm/s, lo que persigue el PI */
static uint8_t use_pi = 0;                        /* 1: este ciclo los motores van por PI */
static float   ol_l = 0.f, ol_r = 0.f;            /* lazo abierto: −1…1 */

/* señales para la GUI */
static float y_out = 0.f, u_out = 0.f;
static float w_cmd = 0.f;                           /* giro pedido este ciclo (−1…1), para la GUI */
static uint32_t auto_ms = 0;
static uint8_t  fault = 0;

/* ultrasónicos (d1..d4 = US1..US4) */
static float dist_cm[4] = { NAN, NAN, NAN, NAN };
static const struct { GPIO_TypeDef *tp; uint16_t tn; GPIO_TypeDef *ep; uint16_t en; } US[4] = {
    { US1_TRIG_GPIO_Port, US1_TRIG_Pin, US1_ECHO_GPIO_Port, US1_ECHO_Pin },
    { US2_TRIG_GPIO_Port, US2_TRIG_Pin, US2_ECHO_GPIO_Port, US2_ECHO_Pin },
    { US3_TRIG_GPIO_Port, US3_TRIG_Pin, US3_ECHO_GPIO_Port, US3_ECHO_Pin },
    { US4_TRIG_GPIO_Port, US4_TRIG_Pin, US4_ECHO_GPIO_Port, US4_ECHO_Pin },
};
static volatile uint8_t  us_cur = 3;
static volatile uint8_t  us_done = 1;
static volatile uint32_t us_rise = 0;

/* IMU + brújula */
static uint8_t   imu_ok = 0;
static uint16_t  imu_drops = 0, imu_recovers = 0;   /* para INFO: la pantalla solo dice cómo arrancó */
static uint8_t   mag_ok = 0;
static float     yaw_deg = NAN;
static Heading_t hdg;
static Mpu_t     mpu;
static float     mag_raw[3];
static uint8_t   mag_cal_running = 0;

/* ruta con evasión */
static Nav_t   nav;
static Odom_t  odom;
static uint8_t nav_on = 0;
/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
static void MX_GPIO_Init(void);
static void MX_USART2_UART_Init(void);
static void MX_TIM2_Init(void);
static void MX_TIM6_Init(void);
static void MX_I2C1_Init(void);
static void MX_USART3_UART_Init(void);
static void MX_TIM1_Init(void);
static void MX_TIM3_Init(void);
static void MX_TIM5_Init(void);
/* USER CODE BEGIN PFP */

/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */

/* ------------------------------------------------------------------ motores */
/* Rampa: el PWM no puede cambiar más de pwm_ramp × 100 % por segundo. Arrancar o invertir
 * de golpe pide un pico de corriente que baja el voltaje y puede reiniciar la Nucleo o el
 * HC-05. Frenar a 0 (motors_stop) sigue siendo inmediato. */
static uint8_t id_raw = 0;                            /* identificación: PWM sin rampa */

static void motor_out(float l, float r)               /* PWM en −999…999 */
{
    static uint32_t last_ms = 0;
    const uint32_t now = HAL_GetTick();
    float dt = (float)(now - last_ms) / 1000.f;
    last_ms = now;
    if (dt > 0.1f) dt = 0.1f;
    const float ramp = CtrlLink_Param("pwm_ramp", 4.f);           /* 4 → 0 a 100 % en 0.25 s */
    if (l >  PWM_MAX) l =  PWM_MAX;
    if (l < -PWM_MAX) l = -PWM_MAX;
    if (r >  PWM_MAX) r =  PWM_MAX;
    if (r < -PWM_MAX) r = -PWM_MAX;
    if (ramp > 0.f && !id_raw && !(l == 0.f && r == 0.f && pwm_l == 0.f && pwm_r == 0.f)) {
        const float step = ramp * PWM_MAX * dt;
        l = Control_Ramp(pwm_l, l, step);                 /* control.c [6] */
        r = Control_Ramp(pwm_r, r, step);
    }
    /* L298N: IN1=1/IN2=0 avanza el izquierdo, IN3=1/IN4=0 el derecho (como forward()) */
    HAL_GPIO_WritePin(IN1_GPIO_Port, IN1_Pin, l >= 0.f ? GPIO_PIN_SET : GPIO_PIN_RESET);
    HAL_GPIO_WritePin(IN2_GPIO_Port, IN2_Pin, l >= 0.f ? GPIO_PIN_RESET : GPIO_PIN_SET);
    HAL_GPIO_WritePin(IN3_GPIO_Port, IN3_Pin, r >= 0.f ? GPIO_PIN_SET : GPIO_PIN_RESET);
    HAL_GPIO_WritePin(IN4_GPIO_Port, IN4_Pin, r >= 0.f ? GPIO_PIN_RESET : GPIO_PIN_SET);
    __HAL_TIM_SET_COMPARE(&htim2, TIM_CHANNEL_1, (uint32_t)fabsf(l));
    __HAL_TIM_SET_COMPARE(&htim2, TIM_CHANNEL_2, (uint32_t)fabsf(r));
    pwm_l = l;
    pwm_r = r;
}

static void motors_stop(void)
{
    pwm_l = pwm_r = 0.f;                                  /* sin rampa: frena ya */
    motor_out(0.f, 0.f);
    PI_Reset(&pi_l);
    PI_Reset(&pi_r);
    tgt_l = tgt_r = 0.f;
    ol_l = ol_r = 0.f;
}

/* Mezcla diferencial: v avance, w giro (w > 0 = izquierda), ambos en [−1, 1]. */
/* ------------------------------------------------------------------ encoders */
static void read_encoders(void)
{
    static uint16_t last_l = 0, last_r = 0;
    uint16_t cl = (uint16_t)__HAL_TIM_GET_COUNTER(&htim3);
    uint16_t cr = (uint16_t)__HAL_TIM_GET_COUNTER(&htim1);
    /* Con el encoder por hardware la rueda que avanza cuenta hacia abajo en ambos lados
     * (deducido de cómo contaba PWM_challenge). Si al avanzar baja en la GUI: K,enc_l_sign,1 */
    const int32_t sl = CtrlLink_Param("enc_l_sign", -1.f) < 0.f ? -1 : 1;
    const int32_t sr = CtrlLink_Param("enc_r_sign", -1.f) < 0.f ? -1 : 1;
    enc_l += sl * (int16_t)(cl - last_l);
    enc_r += sr * (int16_t)(cr - last_r);
    last_l = cl;
    last_r = cr;
}

/* mm que avanza la rueda por cada cuenta del encoder (x4) */
static float mm_per_tick(uint8_t right)
{
    const float ppr = right ? CtrlLink_Param("cpr_r", PPR_R) : CtrlLink_Param("cpr_l", PPR_L);
    return 3.14159265f * CtrlLink_Param("wheel_mm", WHEEL_D_MM) / (4.f * (ppr > 1.f ? ppr : 1.f));
}

static void update_speeds(void)                          /* cada SPEED_TICKS */
{
    static int32_t pl = 0, pr = 0;
    const float dt = (float)(SPEED_TICKS * TS_MS) / 1000.f;
    speed_l = (float)(enc_l - pl) * mm_per_tick(0) / dt;
    speed_r = (float)(enc_r - pr) * mm_per_tick(1) / dt;
    pl = enc_l;
    pr = enc_r;
}

/* ------------------------------------------------------------------ ultrasónicos */
static void us_fire_next(void)
{
    if (!us_done) dist_cm[us_cur] = NAN;                 /* el anterior no regresó: fuera de rango */
    us_cur = (uint8_t)((us_cur + 1u) % 4u);
    us_done = 0;
    HAL_GPIO_WritePin(US[us_cur].tp, US[us_cur].tn, GPIO_PIN_SET);
    uint32_t t0 = __HAL_TIM_GET_COUNTER(&htim5);
    while (__HAL_TIM_GET_COUNTER(&htim5) - t0 < 12u) { }  /* ≥ 10 µs */
    HAL_GPIO_WritePin(US[us_cur].tp, US[us_cur].tn, GPIO_PIN_RESET);
}

static uint8_t front_blocked(void)
{
    const float d_stop = CtrlLink_Param("d_stop", 25.f);
    float fl = dist_cm[US_FL], fr = dist_cm[US_FR];
    return (!isnan(fl) && fl < d_stop) || (!isnan(fr) && fr < d_stop);
}

static void dist_flfrlr(float out[4])
{
    out[0] = dist_cm[US_FL]; out[1] = dist_cm[US_FR]; out[2] = dist_cm[US_L]; out[3] = dist_cm[US_R];
}

/* ------------------------------------------------------------------ IMU (MPU6050) */
static uint8_t i2c_present(uint16_t addr)
{
    return HAL_I2C_IsDeviceReady(&hi2c1, addr, 2, 5) == HAL_OK;
}


/* número con 1–3 decimales sin printf de float (newlib-nano no lo trae) */
static char *fmt_f(char *o, float x, int dec)
{
    if (isnan(x) || isinf(x)) { strcpy(o, "nan"); return o + 3; }
    int32_t sc = dec >= 3 ? 1000 : dec == 2 ? 100 : 10;
    int32_t v = (int32_t)lroundf(x * (float)sc);
    if (v < 0) { *o++ = '-'; v = -v; }
    o += sprintf(o, "%ld.", (long)(v / sc));
    o += sprintf(o, dec >= 3 ? "%03ld" : dec == 2 ? "%02ld" : "%01ld", (long)(v % sc));
    return o;
}

static void mag_cfg(HeadingMagCfg_t *c)
{
    const float rx = CtrlLink_Param("mag_rx", 0.f), ry = CtrlLink_Param("mag_ry", 0.f);
    c->k    = CtrlLink_Param("mag_k", 0.05f);
    c->ox   = CtrlLink_Param("mag_ox", 0.f);
    c->oy   = CtrlLink_Param("mag_oy", 0.f);
    c->sx   = rx > 1.f ? 1.f / rx : 0.f;
    c->sy   = ry > 1.f ? 1.f / ry : 0.f;
    c->axes = (int)CtrlLink_Param("mag_axes", 0.f);
    c->dir  = CtrlLink_Param("mag_dir", 1.f) < 0.f ? -1 : 1;
}

/* Libera el bus I2C si un esclavo quedó con SDA abajo (ruido de motores, reinicio a medias):
 * 9 pulsos de SCL y una condición de STOP, luego vuelve a iniciar el periférico. */
static uint8_t i2c_lines = 3;                         /* bit0 SCL, bit1 SDA antes de liberar el bus */

static void i2c_recover(void)
{
    HAL_I2C_DeInit(&hi2c1);
    GPIO_InitTypeDef g = {0};
    g.Pin = GPIO_PIN_8 | GPIO_PIN_9;                      /* PB8 SCL, PB9 SDA */
    g.Mode = GPIO_MODE_INPUT;                             /* primero solo mira quién jala las líneas */
    g.Pull = GPIO_NOPULL;
    HAL_GPIO_Init(GPIOB, &g);
    i2c_lines = (uint8_t)((HAL_GPIO_ReadPin(GPIOB, GPIO_PIN_8) == GPIO_PIN_SET ? 1u : 0u)
                        | (HAL_GPIO_ReadPin(GPIOB, GPIO_PIN_9) == GPIO_PIN_SET ? 2u : 0u));
    g.Mode = GPIO_MODE_OUTPUT_OD;
    g.Pull = GPIO_PULLUP;
    g.Speed = GPIO_SPEED_FREQ_LOW;
    HAL_GPIO_Init(GPIOB, &g);
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_9, GPIO_PIN_SET);
    for (int i = 0; i < 9; i++) {
        HAL_GPIO_WritePin(GPIOB, GPIO_PIN_8, GPIO_PIN_RESET);
        uint32_t t0 = __HAL_TIM_GET_COUNTER(&htim5);
        while (__HAL_TIM_GET_COUNTER(&htim5) - t0 < 6u) { }
        HAL_GPIO_WritePin(GPIOB, GPIO_PIN_8, GPIO_PIN_SET);
        t0 = __HAL_TIM_GET_COUNTER(&htim5);
        while (__HAL_TIM_GET_COUNTER(&htim5) - t0 < 6u) { }
    }
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_9, GPIO_PIN_RESET);     /* STOP: SDA sube con SCL arriba */
    uint32_t t0 = __HAL_TIM_GET_COUNTER(&htim5);
    while (__HAL_TIM_GET_COUNTER(&htim5) - t0 < 6u) { }
    HAL_GPIO_WritePin(GPIOB, GPIO_PIN_9, GPIO_PIN_SET);
    MX_I2C1_Init();                                       /* vuelve a poner PB8/PB9 en I2C */
}

static void imu_init(void)
{
    imu_ok = Mpu_Init(&hi2c1);
    if (!imu_ok) {                                        /* bus colgado tras un reinicio a medias */
        i2c_recover();
        imu_ok = Mpu_Init(&hi2c1);
    }
    mag_ok = Qmc_Init(&hi2c1);
    float bias = 0.f;
    if (imu_ok) {
        /* bias inicial: el robot debe estar quieto ~1 s al encender (después se re-aprende
         * solo cada vez que se queda quieto) */
        float sum = 0.f;
        int n = 0;
        for (int i = 0; i < 100; i++) {
            if (Mpu_Read(&mpu)) { sum += mpu.gz; n++; }
            HAL_Delay(10);
        }
        if (n > 70) bias = sum / (float)n; else imu_ok = 0;
    }
    Heading_Init(&hdg, bias);
    yaw_deg = imu_ok ? 0.f : NAN;
}

static void mag_cal_poll(void)
{
    const uint8_t want = CtrlLink_Param("mag_cal", 0.f) > 0.5f;
    if (want && !mag_cal_running) {
        if (!mag_ok) {
            CtrlLink_SetParam("mag_cal", 0.f);
            CtrlLink_Print("MAGCAL,0,no hay QMC5883P en 0x2C");
            return;
        }
        mag_cal_running = 1;
        motors_stop();
        Heading_CalStart(&hdg);
        CtrlLink_Print("INFO Calibrando brujula: gira el robot 2 vueltas despacio");
    } else if (mag_cal_running && (!want || hdg.cal_n >= HEADING_CAL_MAX)) {
        mag_cal_running = 0;
        CtrlLink_SetParam("mag_cal", 0.f);
        HeadingCal_t r = Heading_CalFinish(&hdg);
        char b[96], *o = b;
        if (!r.ok) {
            snprintf(b, sizeof b, "MAGCAL,0,%s", r.why);
        } else {
            const float rx = 1.f / r.cfg.sx, ry = 1.f / r.cfg.sy;
            CtrlLink_SetParam("mag_ox", r.cfg.ox);
            CtrlLink_SetParam("mag_oy", r.cfg.oy);
            CtrlLink_SetParam("mag_rx", rx);
            CtrlLink_SetParam("mag_ry", ry);
            CtrlLink_SetParam("mag_axes", (float)r.cfg.axes);
            CtrlLink_SetParam("mag_dir", (float)r.cfg.dir);
            o += sprintf(o, "MAGCAL,1,");
            o = fmt_f(o, r.cfg.ox, 1); *o++ = ',';
            o = fmt_f(o, r.cfg.oy, 1); *o++ = ',';
            o = fmt_f(o, rx, 1); *o++ = ',';
            o = fmt_f(o, ry, 1); *o++ = ',';
            o += sprintf(o, "%d,%d,", r.cfg.axes, r.cfg.dir);
            o = fmt_f(o, r.turns, 2);
            *o = '\0';
        }
        CtrlLink_Print(b);
    }
}

/* cada tick (10 ms): giroscopio siempre, brújula a 50 Hz */
/* Por qué no regresa la IMU (cada ~15 s mientras siga caída): quién contesta en el bus y
 * cómo estaban las líneas. Distingue bus agarrado / módulo sin energía o colgado / cables. */
static void imu_diag(uint32_t k)
{
    static uint32_t last = 0;
    if (last && k - last < 1500u) return;
    last = k;
    const uint8_t mag = i2c_present((uint16_t)(0x2Cu << 1));
    const uint8_t oled = i2c_present(OLED_ADDR);
    const char *why;
    if (!(i2c_lines & 2u))
        why = "SDA pegada a 0: un modulo agarro el bus. Apaga y prende todo";
    else if (!(i2c_lines & 1u))
        why = "SCL en 0: corto o falta pull-up en PB8";
    else if (mag || oled)
        why = "el bus sirve pero la MPU no contesta: VCC/GND flojo o se colgo (apaga y prende)";
    else
        why = "nadie contesta: revisa GND y VCC de los modulos I2C";
    char buf[90];
    snprintf(buf, sizeof buf, "ERR IMU sigue caida. Bus: SCL %u SDA %u, contestan brujula %s pantalla %s",
             i2c_lines & 1u, (i2c_lines >> 1) & 1u, mag ? "si" : "no", oled ? "si" : "no");
    CtrlLink_Print(buf);
    snprintf(buf, sizeof buf, "ERR IMU: %s", why);
    CtrlLink_Print(buf);
}

static void imu_update(uint32_t k)
{
    static uint8_t fails = 0, mfails = 0;
    static int32_t pl = 0, pr = 0;
    static uint16_t still_ticks = 0;
    static uint32_t retry_k = 0;
    if (!imu_ok) {
        /* reintenta cada 3 s: tras una caída de voltaje la IMU a veces no contesta al arrancar */
        if (k - retry_k >= 300u) {
            retry_k = k;
            i2c_recover();
            if (Mpu_Init(&hi2c1)) {
                imu_ok = 1;
                fails = 0;
                if (imu_recovers < 65535u) imu_recovers++;
                if (isnan(yaw_deg)) yaw_deg = hdg.yaw;
                if (!mag_ok) mag_ok = Qmc_Init(&hi2c1);
                CtrlLink_Print("INFO IMU recuperada: ir recto vuelve a usar el giroscopio");
            } else {
                imu_diag(k);
            }
        }
        return;
    }
    mag_cal_poll();
    if (enc_l == pl && enc_r == pr) { if (still_ticks < 1000) still_ticks++; }
    else still_ticks = 0;
    pl = enc_l; pr = enc_r;

    const float *m = NULL;
    if (mag_ok && (k & 1u) == 0u) {
        const int q = Qmc_Read(mag_raw);
        if (q > 0) { m = mag_raw; mfails = 0; }
        else if (q < 0 && ++mfails > 50) {
            mag_ok = 0;
            CtrlLink_Print("ERR brujula sin respuesta: sigo solo con el giroscopio");
        }
    }
    if (Mpu_Read(&mpu)) {
        fails = 0;
        HeadingMagCfg_t cfg;
        mag_cfg(&cfg);
        yaw_deg = Heading_Update(&hdg, mpu.gz, CtrlLink_Param("yaw_sign", 1.f), still_ticks >= 30u,
                                 m, &cfg, TS_MS / 1000.f);
    } else if (++fails > 20) {
        imu_ok = 0;                                        /* se desconectó: deja de mandar yaw */
        if (imu_drops < 65535u) imu_drops++;
        yaw_deg = NAN;
        CtrlLink_Print("ERR IMU sin respuesta: ir recto usa los encoders mientras reintento");
    }
}

/* MAG,rumbo_brujula,|B|,usada,bias_gyro,inclinacion  (2 Hz, para la GUI) */
static void send_mag(void)
{
    if (!imu_ok) return;
    char b[72], *o = b;
    o += sprintf(o, "MAG,");
    o = fmt_f(o, mag_cal_running ? NAN : hdg.mag_hdg, 1); *o++ = ',';
    o = fmt_f(o, mag_cal_running ? (float)hdg.cal_n : hdg.mag_norm, 2); *o++ = ',';
    o += sprintf(o, "%d,", mag_cal_running ? 2 : (mag_ok ? hdg.mag_used : -1));
    o = fmt_f(o, hdg.bias, 3); *o++ = ',';
    const float tilt = acosf(fminf(1.f, fabsf(mpu.az) /
                       fmaxf(1e-3f, sqrtf(mpu.ax * mpu.ax + mpu.ay * mpu.ay + mpu.az * mpu.az)))) * 57.29578f;
    o = fmt_f(o, tilt, 1);
    *o = '\0';
    CtrlLink_Print(b);
}

/* ------------------------------------------------------------------ identificación
 * La STM32 genera la entrada (ident.c), la aplica a las dos ruedas en lazo abierto y guarda
 * cada tick el PWM aplicado y los encoders. Luego la GUI la descarga con «I,D». */
#define IDENT_MAX 4000u                                  /* 40 s a 100 Hz, 80 KB de RAM */
typedef struct {
    int16_t pl, pr;                                       /* PWM aplicado (−999…999)       */
    int32_t el, er;                                       /* encoders desde el inicio      */
    int32_t yaw;                                          /* yaw del IMU, centésimas de °  */
    int16_t gz;                                           /* giro del gyro sin bias, 0.25 °/s */
} IdSample;
static IdSample  id_log[IDENT_MAX];
static Ident_t   id_gen;
static uint8_t   id_state = 0;                           /* 0 sin datos, 1 corriendo, 2 datos */
static uint8_t   id_reason = 0, id_obst = 1, id_closed = 0;
static uint32_t  id_n = 0, id_total = 0;
static int32_t   id_base_l = 0, id_base_r = 0, id_base_yaw = 0;
/* descarga */
static uint8_t   id_dump = 0, id_hdr = 0;
static uint32_t  id_blk = 0;
static int32_t   id_single = -1;

static void id_finish(uint8_t reason)
{
    id_raw = 0;
    motors_stop();
    id_state = 2;
    id_reason = reason;
    char b[40];
    snprintf(b, sizeof b, "IDF,%lu,%u", (unsigned long)id_n, reason);
    CtrlLink_Print(b);
}

static void id_step(void)                                /* cada tick mientras corre */
{
    if (id_obst && front_blocked()) { id_finish(2); return; }
    float ul, ur;
    Ident_Next(&id_gen, &ul, &ur);
    if (id_closed) {                                      /* entrada = velocidad de rueda (% de vmax) */
        const float vmax = CtrlLink_Param("vmax_mm", 600.f);
        use_pi = 1;
        tgt_l = ul * vmax / 100.f;
        tgt_r = ur * vmax / 100.f;
    } else {
        id_raw = 1;
        motor_out((float)lroundf(ul * PWM_MAX / 100.f), (float)lroundf(ur * PWM_MAX / 100.f));
    }
    IdSample *sm = &id_log[id_n];
    sm->pl = (int16_t)pwm_l;
    sm->pr = (int16_t)pwm_r;
    sm->el = enc_l - id_base_l;
    sm->er = enc_r - id_base_r;
    sm->yaw = isnan(yaw_deg) ? 0 : (int32_t)lroundf(yaw_deg * 100.f) - id_base_yaw;
    const float gz = imu_ok ? CtrlLink_Param("yaw_sign", 1.f) * (mpu.gz - hdg.bias) : 0.f;
    sm->gz = (int16_t)lroundf(fmaxf(-2047.f, fminf(2047.f, gz * 4.f)));   /* 0.25 °/s */
    if (++id_n >= id_total || id_n >= IDENT_MAX) id_finish(0);
}

static void id_start_dump(int32_t single)
{
    if (id_state != 2) { CtrlLink_Print("IDX,no hay datos de identificacion"); return; }
    id_dump = 1;
    id_hdr = single < 0 ? 0 : 1;
    id_single = single;
    id_blk = single < 0 ? 0u : (uint32_t)single;
}

/* manda la siguiente línea de la descarga; se llama en el lazo principal */
static void id_dump_poll(void)
{
    char b[100];
    while (id_dump && CtrlLink_QueueFree() > 1u) {
        if (!id_hdr) {
            snprintf(b, sizeof b, "IDH,%lu,%u,%u", (unsigned long)id_n, (unsigned)IDENT_TICK_MS, id_reason);
            CtrlLink_Print(b);
            id_hdr = 1;
            continue;
        }
        const uint32_t nb = (id_n + IDENT_BLOCK - 1u) / IDENT_BLOCK;
        if (id_blk >= nb || (id_single >= 0 && id_blk != (uint32_t)id_single)) {
            snprintf(b, sizeof b, "IDE,%lu", (unsigned long)nb);
            CtrlLink_Print(b);
            id_dump = 0;
            return;
        }
        const uint32_t k0 = id_blk * IDENT_BLOCK;
        uint32_t cnt = id_n - k0;
        if (cnt > IDENT_BLOCK) cnt = IDENT_BLOCK;
        int32_t rows[IDENT_BLOCK + 1][IDENT_CH];
        for (uint32_t j = 0; j <= cnt; j++) {             /* fila 0 = muestra anterior */
            int32_t *q = rows[j];
            if (j == 0 && k0 == 0) { for (uint32_t c = 0; c < IDENT_CH; c++) q[c] = 0; continue; }
            const IdSample *sm = &id_log[k0 + j - 1u];
            q[0] = sm->pl; q[1] = sm->pr; q[2] = sm->el; q[3] = sm->er; q[4] = sm->yaw; q[5] = sm->gz;
        }
        char enc[2 * IDENT_CH * IDENT_BLOCK + 1];
        const uint8_t cs = Ident_Encode((const int32_t (*)[IDENT_CH])rows[1], cnt, rows[0], enc);
        snprintf(b, sizeof b, "IDB,%lu,%s,%02X", (unsigned long)id_blk, enc, cs);
        CtrlLink_Print(b);
        id_blk++;
    }
}

/* «I,…» */
void CtrlLink_OnCommand(const char *line)
{
    char buf[128];
    float a[16] = {0};
    int na = 0;
    strncpy(buf, line, sizeof buf - 1);
    buf[sizeof buf - 1] = '\0';
    char *tok = strtok(buf, ",");                         /* "I" */
    char *cmd = strtok(NULL, ",");
    if (!cmd) { CtrlLink_Print("IDX,comando I incompleto"); return; }
    for (char *t = strtok(NULL, ","); t && na < 16; t = strtok(NULL, ",")) a[na++] = strtof(t, NULL);
    (void)tok;
    switch (cmd[0]) {
    case 'S': case 's': {
        if (id_state == 1) { CtrlLink_Print("IDX,ya hay una prueba corriendo"); return; }
        IdentCfg_t c;
        memset(&c, 0, sizeof c);
        c.type = (uint8_t)a[0];
        c.order = 7;
        c.periods = 1;
        if (c.type == IDENT_STEP && na >= 7) {
            c.u0 = a[1]; c.x = a[2];
            c.pre_ms = (uint32_t)a[3]; c.hold_ms = (uint32_t)a[4]; c.post_ms = (uint32_t)a[5];
            id_obst = a[6] > 0.5f;
            id_closed = na >= 8 && a[7] > 0.5f;
        } else if (c.type == IDENT_PRBS && na >= 12) {
            c.u0 = a[1]; c.lo = a[2]; c.hi = a[3];
            c.pre_ms = (uint32_t)a[4]; c.bit_ms = (uint32_t)a[5];
            c.order = (uint8_t)a[6]; c.periods = (uint8_t)a[7]; c.binary = a[8] > 0.5f;
            c.seed = (uint32_t)a[9]; c.post_ms = (uint32_t)a[10];
            id_obst = a[11] > 0.5f;
            id_closed = na >= 13 && a[12] > 0.5f;
        } else if (c.type == IDENT_FISHHOOK && na >= 11) {
            c.base = a[1]; c.d1 = a[2]; c.d2 = a[3];
            c.pre_ms = (uint32_t)a[4]; c.ramp_ms = (uint32_t)a[5]; c.dwell_ms = (uint32_t)a[6];
            c.hold_ms = (uint32_t)a[7]; c.post_ms = (uint32_t)a[8];
            c.dir = a[9] < 0.f ? -1 : 1;
            id_obst = a[10] > 0.5f;
            id_closed = na >= 12 && a[11] > 0.5f;
        } else if (c.type == IDENT_DLC && na >= 9) {
            c.base = a[1]; c.amp = a[2]; c.period_ms = (uint32_t)a[3]; c.gap_ms = (uint32_t)a[4];
            c.pre_ms = (uint32_t)a[5]; c.post_ms = (uint32_t)a[6];
            c.dir = a[7] < 0.f ? -1 : 1;
            id_obst = a[8] > 0.5f;
            id_closed = na >= 10 && a[9] > 0.5f;
        } else {
            CtrlLink_Print("IDX,I,S: faltan valores");
            return;
        }
        const char *err = Ident_Check(&c, IDENT_MAX);
        if (err) {
            snprintf(buf, sizeof buf, "IDX,%s", err);
            CtrlLink_Print(buf);
            return;
        }
        CtrlLink_PathTakeAbort();
        CtrlLink_RoutineAbort();
        motors_stop();
        fault = 0;
        Ident_Init(&id_gen, &c);
        PI_Reset(&pi_l);
        PI_Reset(&pi_r);
        id_total = Ident_TotalMs(&c) / IDENT_TICK_MS;
        id_n = 0;
        id_dump = 0;
        id_base_l = enc_l;
        id_base_r = enc_r;
        id_base_yaw = isnan(yaw_deg) ? 0 : (int32_t)lroundf(yaw_deg * 100.f);
        id_state = 1;
        snprintf(buf, sizeof buf, "IDS,%lu", (unsigned long)(id_total * IDENT_TICK_MS));
        CtrlLink_Print(buf);
        break;
    }
    case 'A': case 'a':
        if (id_state == 1) id_finish(1);
        break;
    case 'D': case 'd':
        id_start_dump(na >= 1 ? (int32_t)a[0] : -1);
        break;
    case 'Q': case 'q':
        snprintf(buf, sizeof buf, "IDQ,%u,%lu", id_state, (unsigned long)id_n);
        CtrlLink_Print(buf);
        break;
    default:
        CtrlLink_Print("IDX,usa I,S I,A I,D o I,Q");
    }
}

/* ------------------------------------------------------------------ modos */
static void avoid_step(float *v, float *w)
{
    static int32_t turn_ms = 0;
    static float dir = 1.f;
    const float d_stop = CtrlLink_Param("d_stop", 25.f);
    const float d_slow = CtrlLink_Param("d_slow", 50.f);
    const float vmax   = CtrlLink_Param("v_evasion", 0.5f);
    float fl = dist_cm[US_FL], fr = dist_cm[US_FR], l = dist_cm[US_L], r = dist_cm[US_R];
    const float side_min = CtrlLink_Param("us_side_min", 15.f);   /* más cerca = el propio robot */
    if (!isnan(l) && l < side_min) l = NAN;
    if (!isnan(r) && r < side_min) r = NAN;
    float front = fminf(isnan(fl) ? 400.f : fl, isnan(fr) ? 400.f : fr);
    if (turn_ms > 0) { turn_ms -= (int32_t)TS_MS; *v = 0.f; *w = 0.8f * dir; return; }
    if (front < d_stop) {
        dir = ((isnan(l) ? 0.f : l) + (isnan(fl) ? 400.f : fl) > (isnan(r) ? 0.f : r) + (isnan(fr) ? 400.f : fr)) ? 1.f : -1.f;
        turn_ms = 400;
        *v = 0.f; *w = 0.8f * dir;
        return;
    }
    *v = front > d_slow ? vmax : vmax * (front - d_stop) / (d_slow - d_stop);
    *w = (!isnan(l) && l < 0.8f * d_stop) ? -0.3f : ((!isnan(r) && r < 0.8f * d_stop) ? 0.3f : 0.f);
}

static uint8_t nav_step(float *v, float *w)
{
    float vc;
    if (CtrlLink_PathTakeAbort()) nav_on = 0;
    if (CtrlLink_PathTakeStart(&vc)) {
        NavParams_t p;
        uint16_t n;
        const float (*wp)[2] = CtrlLink_Path(&n);
        Nav_DefaultParams(&p);
        p.v_cruise = vc;
        p.d_stop = CtrlLink_Param("d_stop", 25.f);
        p.d_slow = CtrlLink_Param("d_slow", 50.f);
        p.side_min = CtrlLink_Param("us_side_min", 15.f);
        p.lookahead = CtrlLink_Param("nav_ld", 0.7f);   /* corto + retraso = zigzag */
        Nav_Init(&nav, wp, n, CtrlLink_Param("v_max", 0.75f), CtrlLink_Param("w_max", 3.8f), &p);
        Odom_Reset(&odom);
        nav_on = 1;
    }
    if (!nav_on) return 0;
    {   /* velocidad en vivo: la GUI manda nav_v al mover el slider de Velocidad (0..1 de v_max) */
        const float vl = CtrlLink_Param("nav_v", 0.f);
        if (vl >= 0.05f && vl <= 1.f) nav.p.v_cruise = vl;
    }
    /* sin IMU el rumbo sale de los encoders con la vía EFECTIVA (las ruedas patinan al girar) */
    Odom_Update(&odom, enc_l, enc_r, yaw_deg, mm_per_tick(0) / 1000.f, mm_per_tick(1) / 1000.f,
                CtrlLink_Param("odo_track", 347.f) / 1000.f);
    static NavState_t last = NAV_FOLLOW;
    static uint16_t last_idx = 0xFFFF, k = 0;
    float d[4];
    dist_flfrlr(d);
    if (CtrlLink_Param("nav_avoid", 0.f) < 0.5f) {
        /* sin evasión: solo la línea. Con r_safe, espera mientras algo siga enfrente
         * (150 ms seguidos, no una lectura suelta) */
        static uint8_t blk = 0;
        blk = front_blocked() ? (blk < 255u ? blk + 1u : blk) : 0u;
        if (CtrlLink_Param("r_safe", 1.f) > 0.5f && blk >= 15u) {
            *v = *w = 0.f;
            return 1;
        }
        d[0] = d[1] = d[2] = d[3] = 400.f;
    }
    NavState_t st = Nav_Step(&nav, odom.x, odom.y, odom.th, d, TS_MS / 1000.f, v, w);
    k++;
    if (st != last || (nav.idx != last_idx && k >= 20)) {
        CtrlLink_PathStatus(nav.idx, Nav_StateCode(st));
        last = st; last_idx = nav.idx; k = 0;
    }
    if (st == NAV_DONE || st == NAV_BLOCKED) {
        CtrlLink_PathEnd(st == NAV_DONE);
        nav_on = 0;
        *v = *w = 0.f;
    }
    return 1;
}

static void set_fault(const char *msg)
{
    fault = 1;
    motors_stop();
    ctrl.ref = 0.f;
    CtrlLink_Print(msg);
}

/* Paro si un PWM grande no mueve la rueda (encoder al revés, rueda trabada o motor suelto). */
static void runaway_check(void)
{
    static uint16_t bad_l = 0, bad_r = 0;
    const uint16_t lim = (uint16_t)(1000u / (SPEED_TICKS * TS_MS));     /* ~1 s */
    /* velocidad en el sentido en que empuja el PWM */
    const float fwd_l = pwm_l >= 0.f ? speed_l : -speed_l;
    const float fwd_r = pwm_r >= 0.f ? speed_r : -speed_r;
    bad_l = (fabsf(pwm_l) > 900.f && fwd_l < 30.f) ? (uint16_t)(bad_l + 1u) : 0u;
    bad_r = (fabsf(pwm_r) > 900.f && fwd_r < 30.f) ? (uint16_t)(bad_r + 1u) : 0u;
    /* la rueda va claramente al revés de lo que pide el PWM: signo del encoder mal (0.25 s) */
    static uint8_t rev_l = 0, rev_r = 0;
    rev_l = (fabsf(pwm_l) > 250.f && fwd_l < -80.f) ? (uint8_t)(rev_l + 1u) : 0u;
    rev_r = (fabsf(pwm_r) > 250.f && fwd_r < -80.f) ? (uint8_t)(rev_r + 1u) : 0u;
    if (rev_l >= 5u || rev_r >= 5u) {
        const uint8_t left = rev_l >= 5u;
        rev_l = rev_r = 0;
        bad_l = bad_r = 0;
        set_fault(left ? "ERR encoder izq. al reves (cuenta contra el PWM). Cambia K,enc_l_sign y manda S"
                       : "ERR encoder der. al reves (cuenta contra el PWM). Cambia K,enc_r_sign y manda S");
        return;
    }
    if (bad_l > lim) {
        bad_l = bad_r = 0;
        set_fault("ERR rueda izq.: PWM al tope y no avanza. Revisa enc_l_sign o la rueda. Manda S");
    } else if (bad_r > lim) {
        bad_l = bad_r = 0;
        set_fault("ERR rueda der.: PWM al tope y no avanza. Revisa enc_r_sign o la rueda. Manda S");
    }
}

/* ==================================================================================
 *  LAZO DE CONTROL  —  aquí solo se CONECTAN los controladores de control.c
 *
 *  Cada 10 ms (100 Hz), control_step():
 *    1. elige la fuente de (v, w): identificación · seguir ruta [5] · rutina · manual · evasión
 *    2. turn_dz()       → [3] zona muerta del giro
 *    3. heading_hold()  → [4] lazo externo de rumbo (yaw del IMU o, sin IMU, de los encoders)
 *    4. drive_vw()      → [2] mezcla v/w → ruedas; lazo abierto (PWM) o [1] PI por rueda a 20 Hz
 *    5. motor_out()     → [6] rampa de PWM y salida al L298N
 *  Los números [n] son los bloques de control.h.
 * ================================================================================== */

/* ------------------------------------------------------------------ mantener rumbo
 * Lazo externo con el yaw del IMU: si se pide avanzar sin girar (|w| ≈ 0), fija el rumbo
 * en cuanto el robot deja de girar y corrige con w = hh_kp·error / hh_wg.
 *   hh_kp: rapidez de corrección (1/s, ~ frecuencia de cruce del lazo)
 *   hh_wg: ganancia de la planta, rad/s de giro real por unidad de w (fishhook: ≈ 3.8)
 * Funciona igual en lazo abierto o con el PI de ruedas (w es la misma fracción). */
static HeadingHold_t hh;
static float mm_per_tick(uint8_t right);

static float heading_hold(float v, float w)
{
    static uint8_t last_src = 0;
    uint8_t warn = 0;
    const uint8_t on = CtrlLink_Param("hh_on", 1.f) > 0.5f;
    /* fuente del rumbo: el IMU si está; si no, la diferencia de los encoders (patina más,
     * pero mantiene el carro recto aunque una rueda sea más fuerte que la otra) */
    const uint8_t src = (imu_ok && !isnan(yaw_deg)) ? 1u : 2u;
    float yaw, rate;
    if (src == 1u) {
        yaw = yaw_deg;
        rate = mpu.gz - hdg.bias;
    } else {
        const float track = CtrlLink_Param("track_mm", 197.1f);
        yaw = ((float)enc_r * mm_per_tick(1) - (float)enc_l * mm_per_tick(0))
              / (track > 1.f ? track : 1.f) * 57.29578f;
        rate = (speed_r - speed_l) / (track > 1.f ? track : 1.f) * 57.29578f;
    }
    if (src != last_src) { hh.latched = 0; hh.wait = 0; hh.integ = 0.f; last_src = src; }
    const float out = HeadingHold_Step(&hh, on, v, w, yaw, rate,
                                       CtrlLink_Param("hh_kp", 2.f), CtrlLink_Param("hh_ki", 1.f),
                                       CtrlLink_Param("hh_wg", 3.8f), TS_MS / 1000.f, &warn);
    if (warn) {
        static uint32_t last = 0;
        if (HAL_GetTick() - last > 5000u) {
            last = HAL_GetTick();
            CtrlLink_Print("ERR ir recto: el rumbo se alejo 30 grados. Revisa yaw_sign");
        }
    }
    return out;
}

/* [3] zona muerta del giro (control.c): w_dz es el giro mínimo que de verdad mueve al carro.
 * Ajuste: modo manual, Giro al 10 %, W+A; sube w_dz hasta que apenas empiece a girar. */
static float turn_dz(float w)
{
    return Control_TurnDeadzone(w, CtrlLink_Param("w_dz", 0.25f));
}

/* [2] mezcla v/w → ruedas, y luego lazo abierto (PWM directo) o [1] PI de cada rueda */
static void drive_vw(float v, float w)
{
    float l, r;
    w_cmd = w;
    Control_MixVW(v, w, &l, &r);
    if (CtrlLink_Param("drive_pi", 0.f) > 0.5f) {       /* por velocidad con el PI */
        const float vmax = CtrlLink_Param("vmax_mm", 600.f);
        use_pi = 1;
        tgt_l = l * vmax;
        tgt_r = r * vmax;
    } else {                                             /* lazo abierto (por defecto) */
        use_pi = 0;
        ol_l = l;
        ol_r = r;
    }
}

static void control_step(uint32_t k)
{
    read_encoders();
    imu_update(k);
    if (ctrl.zero) {
        ctrl.zero = 0;
        enc_l = enc_r = 0;
        Odom_Reset(&odom);
        Heading_Reset(&hdg);
        if (imu_ok) yaw_deg = 0.f;
    }

    float v = 0.f, w = 0.f;
    uint8_t auto_pi = 0;
    w_cmd = 0.f;
    static uint8_t last_mode = 0xFF;
    if (ctrl.mode != last_mode) {                         /* cambio de modo: todo en cero */
        last_mode = ctrl.mode;
        ctrl.ref = 0.f;                                   /* no arrancar con una r vieja */
        fault = 0;
        auto_ms = 0;
        motors_stop();
    }

    if (ctrl.stop) {                                      /* "S", paro de emergencia o B1 */
        ctrl.stop = 0;
        if (id_state == 1) id_finish(1);
        ctrl.ref = 0.f;
        fault = 0;
        motors_stop();
    } else if (fault) {
        /* quieto hasta S o cambio de modo */
        if (id_state == 1) id_finish(3);
    } else if (id_state == 1) {
        id_step();                                        /* prueba de identificación */
    } else if (nav_step(&v, &w)) {
        drive_vw(v, turn_dz(w));
    } else if (CtrlLink_RoutineRunning() && CtrlLink_Param("r_safe", 1.f) > 0.5f && front_blocked()) {
        CtrlLink_RoutineUpdate(0, &v, &w);                /* espera sin avanzar el tiempo */
        drive_vw(0.f, 0.f);
    } else if (CtrlLink_RoutineUpdate(TS_MS, &v, &w)) {
        drive_vw(v, heading_hold(v, turn_dz(w)));
    } else if (ctrl.mode == CTRL_MODE_MANUAL) {
        v = CtrlLink_ManualV();                           /* watchdog de 500 ms */
        drive_vw(v, heading_hold(v, turn_dz(CtrlLink_ManualW())));
    } else if (ctrl.mode == CTRL_MODE_AVOID) {
        avoid_step(&v, &w);
        drive_vw(v, turn_dz(w));
    } else {                                              /* AUTOMÁTICO: velocidad de rueda */
        const float maxs = CtrlLink_Param("auto_max_s", 8.f);
        float ref = ctrl.ref;
        if (ref != 0.f) {
            auto_ms += TS_MS;
            if (maxs > 0.f && auto_ms > (uint32_t)(maxs * 1000.f)) {
                ctrl.ref = 0.f;
                ref = 0.f;
                CtrlLink_Print("Automatico: se acabo el tiempo (auto_max_s). r = 0");
            }
        } else {
            auto_ms = 0;
        }
        auto_pi = 1;
        use_pi = 1;
        const float vmax = CtrlLink_Param("vmax_mm", 600.f);
        const float c = heading_hold(ref / (vmax > 1.f ? vmax : 1.f), 0.f) * vmax;
        tgt_l = ref - c;
        tgt_r = ref + c;
    }

    /* velocidades y PI a 20 Hz */
    if (k % SPEED_TICKS == 0) {
        update_speeds();
        pi_l.kp = CtrlLink_Param("kp_l", 0.5806f) * PI_PCT_TO_COUNTS;   /* % PWM → cuentas */
        pi_l.ki = CtrlLink_Param("ki_l", 1.7822f) * PI_PCT_TO_COUNTS;
        pi_r.kp = CtrlLink_Param("kp_r", 0.5309f) * PI_PCT_TO_COUNTS;
        pi_r.ki = CtrlLink_Param("ki_r", 1.6930f) * PI_PCT_TO_COUNTS;
        if (!fault && use_pi && (id_state != 1 || id_closed)) {
            const float dt = (float)(SPEED_TICKS * TS_MS) / 1000.f;
            if (tgt_l == 0.f && tgt_r == 0.f) {
                motors_stop();
            } else {
                motor_out(PI_Step(&pi_l, tgt_l - speed_l, dt), PI_Step(&pi_r, tgt_r - speed_r, dt));
                runaway_check();
            }
        }
        y_out = 0.5f * (speed_l + speed_r);
        u_out = 0.5f * (pwm_l + pwm_r);
    }
    if (!fault && !use_pi && id_state != 1) {
        PI_Reset(&pi_l);
        PI_Reset(&pi_r);
        motor_out(ol_l * PWM_MAX, ol_r * PWM_MAX);
        if (!auto_pi) u_out = 0.5f * (pwm_l + pwm_r);
    }
}

/* Lazo de cada rueda para la pestaña Respuesta de la GUI:
 * setpoint (lo que persigue el PI, o en lazo abierto lo que se pide: comando × vmax_mm),
 * velocidad medida por los encoders, PWM aplicado y giro medido / pedido. */
static void send_loop(void)
{
    const float vmax = CtrlLink_Param("vmax_mm", 600.f);
    const float rl = use_pi ? tgt_l : ol_l * vmax;
    const float rr = use_pi ? tgt_r : ol_r * vmax;
    float g;                                              /* °/s, + = izquierda */
    if (imu_ok && !isnan(yaw_deg)) {
        g = CtrlLink_Param("yaw_sign", 1.f) * (mpu.gz - hdg.bias);
    } else {
        const float track = CtrlLink_Param("odo_track", 347.f);
        g = (speed_r - speed_l) / (track > 1.f ? track : 1.f) * 57.29578f;
    }
    const float gr = w_cmd * CtrlLink_Param("hh_wg", 3.8f) * 57.29578f;
    const int16_t v[8] = {
        (int16_t)lroundf(rl), (int16_t)lroundf(rr),
        (int16_t)lroundf(speed_l), (int16_t)lroundf(speed_r),
        (int16_t)lroundf(pwm_l * 100.f / PWM_MAX), (int16_t)lroundf(pwm_r * 100.f / PWM_MAX),
        (int16_t)lroundf(g), (int16_t)lroundf(gr)
    };
    CtrlLink_SendLoop(v, 8u);
}

static void oled_splash(void)
{
    if (!i2c_present(OLED_ADDR)) return;
    ssd1306_Init();
    ssd1306_Fill(Black);
    ssd1306_SetCursor(0, 0);
    ssd1306_WriteString("Beatrix", Font_11x18, White);
    ssd1306_SetCursor(0, 24);
    ssd1306_WriteString("BT + USB 9600", Font_7x10, White);
    ssd1306_SetCursor(0, 38);
    ssd1306_WriteString(imu_ok ? "IMU ok al encender" : "IMU no", Font_7x10, White);
    ssd1306_SetCursor(0, 50);
    ssd1306_WriteString(mag_ok ? "Brujula ok" : "Brujula no", Font_7x10, White);
    ssd1306_UpdateScreen();
}

static uint32_t reset_csr = 0;                        /* RCC->CSR al arrancar */

static const char *reset_cause(void)
{
    /* cualquier reinicio también marca PINRSTF, y el de encendido también BORRSTF */
    if (reset_csr & RCC_CSR_IWDGRSTF) return "watchdog (el programa se trabo)";
    if (reset_csr & RCC_CSR_SFTRSTF)  return "software / programador";
    if (reset_csr & (RCC_CSR_PORRSTF | RCC_CSR_BORRSTF))
        return "encendido o caida fuerte de voltaje";
    if (reset_csr & RCC_CSR_PINRSTF)  return "boton RESET o ruido en NRST";
    return "desconocido";
}

/* Watchdog independiente (LSI ~32 kHz / 32 → ~1 ms por cuenta): si el lazo se traba
 * más de ~1 s, la STM32 se reinicia sola y lo reporta al arrancar. */
static void iwdg_start(void)
{
    DBGMCU->APB1FZ |= DBGMCU_APB1_FZ_DBG_IWDG_STOP;     /* no reinicia al depurar en pausa */
    IWDG->KR = 0x5555;
    IWDG->PR = 3;                                         /* /32 */
    IWDG->RLR = 1000;
    IWDG->KR = 0xAAAA;
    IWDG->KR = 0xCCCC;
}

/* respuesta extra a «?»: con esto la GUI sabe si la STM32 se reinició mientras no había enlace */
void CtrlLink_OnInfo(void)
{
    char buf[96];
    snprintf(buf, sizeof buf, "INFO encendida hace %lu s, ultimo reinicio por: %s",
             (unsigned long)(HAL_GetTick() / 1000u), reset_cause());
    CtrlLink_Print(buf);
    snprintf(buf, sizeof buf, "INFO IMU %s ahora; se cayo %u veces, volvio %u",
             imu_ok ? "OK" : "SIN RESPUESTA", imu_drops, imu_recovers);
    CtrlLink_Print(buf);
}

static void boot_report(void)
{
    static const uint8_t mags[2] = { 0x1E, 0x0D };
    static const char *names[2] = { "HMC5883L (no soportado)", "QMC5883L (no soportado)" };
    char buf[96];
    const char *mag = mag_ok ? "QMC5883P ok" : "ninguno";
    for (int i = 0; i < 2 && !mag_ok; i++)
        if (i2c_present((uint16_t)(mags[i] << 1))) { mag = names[i]; break; }
    snprintf(buf, sizeof buf, "Beatrix fw lista. IMU %s, brujula %s, OLED %s. r en mm/s",
             imu_ok ? "MPU6050 ok" : "NO", mag, i2c_present(OLED_ADDR) ? "ok" : "no");
    CtrlLink_Print(buf);
    snprintf(buf, sizeof buf, "INFO reinicio por: %s", reset_cause());
    CtrlLink_Print(buf);
}
/* USER CODE END 0 */

/**
  * @brief  The application entry point.
  * @retval int
  */
int main(void)
{

  /* USER CODE BEGIN 1 */
  reset_csr = RCC->CSR;             /* por qué arrancó (antes de borrar las banderas) */
  RCC->CSR |= RCC_CSR_RMVF;

  /* USER CODE END 1 */

  /* MCU Configuration--------------------------------------------------------*/

  /* Reset of all peripherals, Initializes the Flash interface and the Systick. */
  HAL_Init();

  /* USER CODE BEGIN Init */

  /* USER CODE END Init */

  /* Configure the system clock */
  SystemClock_Config();

  /* USER CODE BEGIN SysInit */

  /* USER CODE END SysInit */

  /* Initialize all configured peripherals */
  MX_GPIO_Init();
  MX_USART2_UART_Init();
  MX_TIM2_Init();
  MX_TIM6_Init();
  MX_I2C1_Init();
  MX_USART3_UART_Init();
  MX_TIM1_Init();
  MX_TIM3_Init();
  MX_TIM5_Init();
  /* USER CODE BEGIN 2 */
  HAL_TIM_PWM_Start(&htim2, TIM_CHANNEL_1);
  HAL_TIM_PWM_Start(&htim2, TIM_CHANNEL_2);
  motors_stop();
  HAL_TIM_Encoder_Start(&htim1, TIM_CHANNEL_ALL);
  HAL_TIM_Encoder_Start(&htim3, TIM_CHANNEL_ALL);
  HAL_TIM_Base_Start(&htim5);
  imu_init();                       /* ~1 s: el robot debe estar quieto */
  oled_splash();
  CtrlLink_Init(&huart3, 0.0f);     /* GUI por el HC-05 (USART3); r inicial = 0 mm/s */
  CtrlLink_AddMirror(&huart2);      /* y a la vez por el cable USB del ST-Link (USART2) */
  ctrl.mode = CTRL_MODE_MANUAL;     /* arranca quieto, en manual */
  boot_report();
  HAL_TIM_Base_Start_IT(&htim6);
  iwdg_start();
  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  uint32_t k = 0;
  while (1)
  {
    CtrlLink_Poll();
    id_dump_poll();
    if (tick_flag) {
      tick_flag = 0;
      IWDG->KR = 0xAAAA;            /* el lazo sigue vivo */
      k++;
      control_step(k);
      if (k % US_EVERY == 0) us_fire_next();
      if (k % TEL_EVERY == 0)
        CtrlLink_SendTelemetry(enc_l, enc_r, yaw_deg, dist_cm[0], dist_cm[1], dist_cm[2], dist_cm[3]);
      else if (k % SEND_EVERY == 0)
        send_loop();                /* C,t,rL,rR,yL,yR,uL,uR,g,gr (antes t,r,y,u) */
      else if (k % 50u == 27u)
        send_mag();
    }
    /* USER CODE END WHILE */

    /* USER CODE BEGIN 3 */
  }
  /* USER CODE END 3 */
}

/**
  * @brief System Clock Configuration
  * @retval None
  */
void SystemClock_Config(void)
{
  RCC_OscInitTypeDef RCC_OscInitStruct = {0};
  RCC_ClkInitTypeDef RCC_ClkInitStruct = {0};

  /** Configure the main internal regulator output voltage
  */
  __HAL_RCC_PWR_CLK_ENABLE();
  __HAL_PWR_VOLTAGESCALING_CONFIG(PWR_REGULATOR_VOLTAGE_SCALE3);

  /** Initializes the RCC Oscillators according to the specified parameters
  * in the RCC_OscInitTypeDef structure.
  */
  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSI;
  RCC_OscInitStruct.HSIState = RCC_HSI_ON;
  RCC_OscInitStruct.HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
  RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSI;
  RCC_OscInitStruct.PLL.PLLM = 8;
  RCC_OscInitStruct.PLL.PLLN = 72;
  RCC_OscInitStruct.PLL.PLLP = RCC_PLLP_DIV2;
  RCC_OscInitStruct.PLL.PLLQ = 2;
  RCC_OscInitStruct.PLL.PLLR = 2;
  if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK)
  {
    Error_Handler();
  }

  /** Initializes the CPU, AHB and APB buses clocks
  */
  RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK|RCC_CLOCKTYPE_SYSCLK
                              |RCC_CLOCKTYPE_PCLK1|RCC_CLOCKTYPE_PCLK2;
  RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
  RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV2;
  RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV1;

  if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_2) != HAL_OK)
  {
    Error_Handler();
  }
}

/**
  * @brief I2C1 Initialization Function
  * @param None
  * @retval None
  */
static void MX_I2C1_Init(void)
{

  /* USER CODE BEGIN I2C1_Init 0 */

  /* USER CODE END I2C1_Init 0 */

  /* USER CODE BEGIN I2C1_Init 1 */

  /* USER CODE END I2C1_Init 1 */
  hi2c1.Instance = I2C1;
  hi2c1.Init.ClockSpeed = 100000;
  hi2c1.Init.DutyCycle = I2C_DUTYCYCLE_2;
  hi2c1.Init.OwnAddress1 = 0;
  hi2c1.Init.AddressingMode = I2C_ADDRESSINGMODE_7BIT;
  hi2c1.Init.DualAddressMode = I2C_DUALADDRESS_DISABLE;
  hi2c1.Init.OwnAddress2 = 0;
  hi2c1.Init.GeneralCallMode = I2C_GENERALCALL_DISABLE;
  hi2c1.Init.NoStretchMode = I2C_NOSTRETCH_DISABLE;
  if (HAL_I2C_Init(&hi2c1) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN I2C1_Init 2 */

  /* USER CODE END I2C1_Init 2 */

}

/**
  * @brief TIM1 Initialization Function (encoder derecho, PA8/PA9)
  * @param None
  * @retval None
  */
static void MX_TIM1_Init(void)
{

  /* USER CODE BEGIN TIM1_Init 0 */

  /* USER CODE END TIM1_Init 0 */

  TIM_Encoder_InitTypeDef sConfig = {0};
  TIM_MasterConfigTypeDef sMasterConfig = {0};

  /* USER CODE BEGIN TIM1_Init 1 */

  /* USER CODE END TIM1_Init 1 */
  htim1.Instance = TIM1;
  htim1.Init.Prescaler = 0;
  htim1.Init.CounterMode = TIM_COUNTERMODE_UP;
  htim1.Init.Period = 65535;
  htim1.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
  htim1.Init.RepetitionCounter = 0;
  htim1.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
  sConfig.EncoderMode = TIM_ENCODERMODE_TI12;
  sConfig.IC1Polarity = TIM_ICPOLARITY_RISING;
  sConfig.IC1Selection = TIM_ICSELECTION_DIRECTTI;
  sConfig.IC1Prescaler = TIM_ICPSC_DIV1;
  sConfig.IC1Filter = 6;
  sConfig.IC2Polarity = TIM_ICPOLARITY_RISING;
  sConfig.IC2Selection = TIM_ICSELECTION_DIRECTTI;
  sConfig.IC2Prescaler = TIM_ICPSC_DIV1;
  sConfig.IC2Filter = 6;
  if (HAL_TIM_Encoder_Init(&htim1, &sConfig) != HAL_OK)
  {
    Error_Handler();
  }
  sMasterConfig.MasterOutputTrigger = TIM_TRGO_RESET;
  sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
  if (HAL_TIMEx_MasterConfigSynchronization(&htim1, &sMasterConfig) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN TIM1_Init 2 */

  /* USER CODE END TIM1_Init 2 */

}

/**
  * @brief TIM2 Initialization Function (PWM motores, 1 kHz)
  * @param None
  * @retval None
  */
static void MX_TIM2_Init(void)
{

  /* USER CODE BEGIN TIM2_Init 0 */

  /* USER CODE END TIM2_Init 0 */

  TIM_ClockConfigTypeDef sClockSourceConfig = {0};
  TIM_MasterConfigTypeDef sMasterConfig = {0};
  TIM_OC_InitTypeDef sConfigOC = {0};

  /* USER CODE BEGIN TIM2_Init 1 */

  /* USER CODE END TIM2_Init 1 */
  htim2.Instance = TIM2;
  htim2.Init.Prescaler = 71;
  htim2.Init.CounterMode = TIM_COUNTERMODE_UP;
  htim2.Init.Period = 999;
  htim2.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
  htim2.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
  if (HAL_TIM_Base_Init(&htim2) != HAL_OK)
  {
    Error_Handler();
  }
  sClockSourceConfig.ClockSource = TIM_CLOCKSOURCE_INTERNAL;
  if (HAL_TIM_ConfigClockSource(&htim2, &sClockSourceConfig) != HAL_OK)
  {
    Error_Handler();
  }
  if (HAL_TIM_PWM_Init(&htim2) != HAL_OK)
  {
    Error_Handler();
  }
  sMasterConfig.MasterOutputTrigger = TIM_TRGO_RESET;
  sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
  if (HAL_TIMEx_MasterConfigSynchronization(&htim2, &sMasterConfig) != HAL_OK)
  {
    Error_Handler();
  }
  sConfigOC.OCMode = TIM_OCMODE_PWM1;
  sConfigOC.Pulse = 0;
  sConfigOC.OCPolarity = TIM_OCPOLARITY_HIGH;
  sConfigOC.OCFastMode = TIM_OCFAST_DISABLE;
  if (HAL_TIM_PWM_ConfigChannel(&htim2, &sConfigOC, TIM_CHANNEL_1) != HAL_OK)
  {
    Error_Handler();
  }
  if (HAL_TIM_PWM_ConfigChannel(&htim2, &sConfigOC, TIM_CHANNEL_2) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN TIM2_Init 2 */

  /* USER CODE END TIM2_Init 2 */
  HAL_TIM_MspPostInit(&htim2);

}

/**
  * @brief TIM3 Initialization Function (encoder izquierdo, PA6/PA7)
  * @param None
  * @retval None
  */
static void MX_TIM3_Init(void)
{

  /* USER CODE BEGIN TIM3_Init 0 */

  /* USER CODE END TIM3_Init 0 */

  TIM_Encoder_InitTypeDef sConfig = {0};
  TIM_MasterConfigTypeDef sMasterConfig = {0};

  /* USER CODE BEGIN TIM3_Init 1 */

  /* USER CODE END TIM3_Init 1 */
  htim3.Instance = TIM3;
  htim3.Init.Prescaler = 0;
  htim3.Init.CounterMode = TIM_COUNTERMODE_UP;
  htim3.Init.Period = 65535;
  htim3.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
  htim3.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
  sConfig.EncoderMode = TIM_ENCODERMODE_TI12;
  sConfig.IC1Polarity = TIM_ICPOLARITY_RISING;
  sConfig.IC1Selection = TIM_ICSELECTION_DIRECTTI;
  sConfig.IC1Prescaler = TIM_ICPSC_DIV1;
  sConfig.IC1Filter = 6;
  sConfig.IC2Polarity = TIM_ICPOLARITY_RISING;
  sConfig.IC2Selection = TIM_ICSELECTION_DIRECTTI;
  sConfig.IC2Prescaler = TIM_ICPSC_DIV1;
  sConfig.IC2Filter = 6;
  if (HAL_TIM_Encoder_Init(&htim3, &sConfig) != HAL_OK)
  {
    Error_Handler();
  }
  sMasterConfig.MasterOutputTrigger = TIM_TRGO_RESET;
  sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
  if (HAL_TIMEx_MasterConfigSynchronization(&htim3, &sMasterConfig) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN TIM3_Init 2 */

  /* USER CODE END TIM3_Init 2 */

}

/**
  * @brief TIM5 Initialization Function (reloj libre de 1 µs para los ECHO)
  * @param None
  * @retval None
  */
static void MX_TIM5_Init(void)
{

  /* USER CODE BEGIN TIM5_Init 0 */

  /* USER CODE END TIM5_Init 0 */

  TIM_ClockConfigTypeDef sClockSourceConfig = {0};
  TIM_MasterConfigTypeDef sMasterConfig = {0};

  /* USER CODE BEGIN TIM5_Init 1 */

  /* USER CODE END TIM5_Init 1 */
  htim5.Instance = TIM5;
  htim5.Init.Prescaler = 71;
  htim5.Init.CounterMode = TIM_COUNTERMODE_UP;
  htim5.Init.Period = 4294967295;
  htim5.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
  htim5.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
  if (HAL_TIM_Base_Init(&htim5) != HAL_OK)
  {
    Error_Handler();
  }
  sClockSourceConfig.ClockSource = TIM_CLOCKSOURCE_INTERNAL;
  if (HAL_TIM_ConfigClockSource(&htim5, &sClockSourceConfig) != HAL_OK)
  {
    Error_Handler();
  }
  sMasterConfig.MasterOutputTrigger = TIM_TRGO_RESET;
  sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
  if (HAL_TIMEx_MasterConfigSynchronization(&htim5, &sMasterConfig) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN TIM5_Init 2 */

  /* USER CODE END TIM5_Init 2 */

}

/**
  * @brief TIM6 Initialization Function (tick de 10 ms)
  * @param None
  * @retval None
  */
static void MX_TIM6_Init(void)
{

  /* USER CODE BEGIN TIM6_Init 0 */

  /* USER CODE END TIM6_Init 0 */

  TIM_MasterConfigTypeDef sMasterConfig = {0};

  /* USER CODE BEGIN TIM6_Init 1 */

  /* USER CODE END TIM6_Init 1 */
  htim6.Instance = TIM6;
  htim6.Init.Prescaler = 7199;
  htim6.Init.CounterMode = TIM_COUNTERMODE_UP;
  htim6.Init.Period = 99;
  htim6.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
  if (HAL_TIM_Base_Init(&htim6) != HAL_OK)
  {
    Error_Handler();
  }
  sMasterConfig.MasterOutputTrigger = TIM_TRGO_RESET;
  sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
  if (HAL_TIMEx_MasterConfigSynchronization(&htim6, &sMasterConfig) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN TIM6_Init 2 */

  /* USER CODE END TIM6_Init 2 */

}

/**
  * @brief USART2 Initialization Function (ST-Link, sin uso)
  * @param None
  * @retval None
  */
static void MX_USART2_UART_Init(void)
{

  /* USER CODE BEGIN USART2_Init 0 */

  /* USER CODE END USART2_Init 0 */

  /* USER CODE BEGIN USART2_Init 1 */

  /* USER CODE END USART2_Init 1 */
  huart2.Instance = USART2;
  huart2.Init.BaudRate = 9600;
  huart2.Init.WordLength = UART_WORDLENGTH_8B;
  huart2.Init.StopBits = UART_STOPBITS_1;
  huart2.Init.Parity = UART_PARITY_NONE;
  huart2.Init.Mode = UART_MODE_TX_RX;
  huart2.Init.HwFlowCtl = UART_HWCONTROL_NONE;
  huart2.Init.OverSampling = UART_OVERSAMPLING_16;
  if (HAL_UART_Init(&huart2) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN USART2_Init 2 */

  /* USER CODE END USART2_Init 2 */

}

/**
  * @brief USART3 Initialization Function (HC-05)
  * @param None
  * @retval None
  */
static void MX_USART3_UART_Init(void)
{

  /* USER CODE BEGIN USART3_Init 0 */

  /* USER CODE END USART3_Init 0 */

  /* USER CODE BEGIN USART3_Init 1 */

  /* USER CODE END USART3_Init 1 */
  huart3.Instance = USART3;
  huart3.Init.BaudRate = 9600;
  huart3.Init.WordLength = UART_WORDLENGTH_8B;
  huart3.Init.StopBits = UART_STOPBITS_1;
  huart3.Init.Parity = UART_PARITY_NONE;
  huart3.Init.Mode = UART_MODE_TX_RX;
  huart3.Init.HwFlowCtl = UART_HWCONTROL_NONE;
  huart3.Init.OverSampling = UART_OVERSAMPLING_16;
  if (HAL_UART_Init(&huart3) != HAL_OK)
  {
    Error_Handler();
  }
  /* USER CODE BEGIN USART3_Init 2 */

  /* USER CODE END USART3_Init 2 */

}

/**
  * @brief GPIO Initialization Function
  * @param None
  * @retval None
  */
static void MX_GPIO_Init(void)
{
  GPIO_InitTypeDef GPIO_InitStruct = {0};
/* USER CODE BEGIN MX_GPIO_Init_1 */
/* USER CODE END MX_GPIO_Init_1 */

  /* GPIO Ports Clock Enable */
  __HAL_RCC_GPIOC_CLK_ENABLE();
  __HAL_RCC_GPIOH_CLK_ENABLE();
  __HAL_RCC_GPIOA_CLK_ENABLE();
  __HAL_RCC_GPIOB_CLK_ENABLE();

  /*Configure GPIO pin Output Level */
  HAL_GPIO_WritePin(GPIOC, IN3_Pin|IN2_Pin|US2_TRIG_Pin, GPIO_PIN_RESET);

  /*Configure GPIO pin Output Level */
  HAL_GPIO_WritePin(GPIOA, IN4_Pin|US4_TRIG_Pin, GPIO_PIN_RESET);

  /*Configure GPIO pin Output Level */
  HAL_GPIO_WritePin(GPIOB, IN1_Pin|US3_TRIG_Pin|US1_TRIG_Pin, GPIO_PIN_RESET);

  /*Configure GPIO pin : B1_Pin */
  GPIO_InitStruct.Pin = B1_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_IT_FALLING;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  HAL_GPIO_Init(B1_GPIO_Port, &GPIO_InitStruct);

  /*Configure GPIO pins : IN3_Pin IN2_Pin US2_TRIG_Pin */
  GPIO_InitStruct.Pin = IN3_Pin|IN2_Pin|US2_TRIG_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(GPIOC, &GPIO_InitStruct);

  /*Configure GPIO pins : IN4_Pin US4_TRIG_Pin */
  GPIO_InitStruct.Pin = IN4_Pin|US4_TRIG_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(GPIOA, &GPIO_InitStruct);

  /*Configure GPIO pin : US2_ECHO_OLD_Pin (PA5: antes ECHO de US2; solo entrada, NO tolera 5 V) */
  GPIO_InitStruct.Pin = US2_ECHO_OLD_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_INPUT;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  HAL_GPIO_Init(US2_ECHO_OLD_GPIO_Port, &GPIO_InitStruct);

  /*Configure GPIO pins : IN1_Pin US3_TRIG_Pin US1_TRIG_Pin */
  GPIO_InitStruct.Pin = IN1_Pin|US3_TRIG_Pin|US1_TRIG_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
  GPIO_InitStruct.Pull = GPIO_NOPULL;
  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(GPIOB, &GPIO_InitStruct);

  /*Configure GPIO pins : US3_ECHO_Pin US4_ECHO_Pin US1_ECHO_Pin */
  GPIO_InitStruct.Pin = US3_ECHO_Pin|US4_ECHO_Pin|US1_ECHO_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_IT_RISING_FALLING;
  GPIO_InitStruct.Pull = GPIO_PULLDOWN;
  HAL_GPIO_Init(GPIOB, &GPIO_InitStruct);

  /*Configure GPIO pin : US2_ECHO_Pin */
  GPIO_InitStruct.Pin = US2_ECHO_Pin;
  GPIO_InitStruct.Mode = GPIO_MODE_IT_RISING_FALLING;
  GPIO_InitStruct.Pull = GPIO_PULLDOWN;
  HAL_GPIO_Init(US2_ECHO_GPIO_Port, &GPIO_InitStruct);

  /* EXTI interrupt init*/
  HAL_NVIC_SetPriority(EXTI3_IRQn, 0, 0);
  HAL_NVIC_EnableIRQ(EXTI3_IRQn);

  HAL_NVIC_SetPriority(EXTI9_5_IRQn, 0, 0);
  HAL_NVIC_EnableIRQ(EXTI9_5_IRQn);

  HAL_NVIC_SetPriority(EXTI15_10_IRQn, 0, 0);
  HAL_NVIC_EnableIRQ(EXTI15_10_IRQn);

/* USER CODE BEGIN MX_GPIO_Init_2 */
/* USER CODE END MX_GPIO_Init_2 */
}

/* USER CODE BEGIN 4 */
void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim)
{
    if (htim->Instance == TIM6) tick_flag = 1;
}

void HAL_GPIO_EXTI_Callback(uint16_t pin)
{
    if (pin == B1_Pin) {                     /* botón azul: paro */
        ctrl.stop = 1;
        return;
    }
    const uint8_t i = us_cur;
    if (pin != US[i].en) return;             /* solo cuenta el sensor que se disparó */
    uint32_t now = __HAL_TIM_GET_COUNTER(&htim5);
    if (HAL_GPIO_ReadPin(US[i].ep, US[i].en) == GPIO_PIN_SET) {
        us_rise = now;
    } else {
        float d = (float)(now - us_rise) / 58.f;          /* µs -> cm */
        dist_cm[i] = (d > 2.f && d < 400.f) ? d : NAN;
        us_done = 1;
    }
}
/* USER CODE END 4 */

/**
  * @brief  This function is executed in case of error occurrence.
  * @retval None
  */
void Error_Handler(void)
{
  /* USER CODE BEGIN Error_Handler_Debug */
  __disable_irq();
  if (htim2.Instance == TIM2)
  {
    TIM2->CCR1 = 0;                          /* motores sin PWM */
    TIM2->CCR2 = 0;
  }
  while (1)
  {
  }
  /* USER CODE END Error_Handler_Debug */
}

#ifdef  USE_FULL_ASSERT
/**
  * @brief  Reports the name of the source file and the source line number
  *         where the assert_param error has occurred.
  * @param  file: pointer to the source file name
  * @param  line: assert_param error line source number
  * @retval None
  */
void assert_failed(uint8_t *file, uint32_t line)
{
  /* USER CODE BEGIN 6 */
  /* User can add his own implementation to report the file name and line number,
     ex: printf("Wrong parameters value: file %s on line %d\r\n", file, line) */
  /* USER CODE END 6 */
}
#endif /* USE_FULL_ASSERT */
