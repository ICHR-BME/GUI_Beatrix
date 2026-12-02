/*
 * main_example.c — Cómo usar ctrl_link v2 en tu main.c de CubeIDE.
 * NO es un main.c completo: copia los bloques en las secciones USER CODE
 * correspondientes. Lo marcado TODO depende de tu hardware (sensores, driver
 * de motores) y del modelo de control, que todavía está pendiente.
 *
 * CubeMX (STM32F446RE) — ver PINOUT.md o la pestaña "Pines" de la GUI:
 *   - USART6: Asynchronous, 9600 (o 115200 si reconfiguraste el HC-05), 8N1,
 *             NVIC "USART6 global interrupt" = Enabled.  PC6 TX, PC7 (D9) RX.
 *             (USART1 no se puede: PA9 = D8 lo usa el encoder derecho.)
 *   - TIM1 y TIM3: Combined Channels = Encoder Mode TI1 and TI2 (encoders R y L).
 *   - TIM6: interrupción al periodo de muestreo (ej. 10 ms).
 *   - I2C1 (PB8 SCL / PB9 SDA): IMU.
 */

/* USER CODE BEGIN Includes */
#include <math.h>
#include "ctrl_link.h"
#include "beatrix_pins.h"      /* generado desde la pestaña Pines de la GUI */
/* USER CODE END Includes */

/* USER CODE BEGIN PV */
#define TS_MS          10u     /* periodo del lazo: 100 Hz                         */
/* A 9600 baud caben ~960 bytes/s: TEL (~45 B) a 10 Hz + r,y,u (~30 B) a 10 Hz = ~750 B/s.
 * Con el HC-05 a 115200 puedes bajar ambos a 2 (50 Hz). */
#define TEL_EVERY      10u     /* telemetría: 1 de cada 10 -> 10 Hz                */
#define SEND_EVERY     5u      /* muestra r,y,u en los ticks restantes -> 10 Hz     */
static volatile uint8_t tick_flag = 0;
static float y = 0.f, u = 0.f, integ = 0.f;
static float dist_cm[4] = { NAN, NAN, NAN, NAN };   /* US1..US4 */
static int32_t enc_l = 0, enc_r = 0;
static float yaw_deg = NAN;
/* USER CODE END PV */

/* USER CODE BEGIN 0 */
void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim)
{
    if (htim->Instance == TIM6) tick_flag = 1;
}

/* ---------- TODO: tu hardware ---------- */
static void read_sensors(void)
{
    /* Encoders en modo encoder: el contador de 16 bits se acumula en 32 bits. */
    static uint16_t last_l = 0, last_r = 0;
    uint16_t cl = (uint16_t)__HAL_TIM_GET_COUNTER(&htim3);
    uint16_t cr = (uint16_t)__HAL_TIM_GET_COUNTER(&htim1);
    enc_l += (int16_t)(cl - last_l);   /* niega uno si cuenta al revés */
    enc_r += (int16_t)(cr - last_r);
    last_l = cl; last_r = cr;
    /* yaw_deg  = leer IMU por I2C1 ...;            (deja NAN si no hay IMU)   */
    /* dist_cm[i] = ultrasónicos ...;  ver CtrlLink_GetPin() para pines en caliente */
    y = 0.f;  /* TODO: salida de tu planta (velocidad, posición, ...) */
}

static void set_motors(float v, float w)
{
    /* Mezcla diferencial: v avance, w giro (w > 0 = izquierda), ambos en [-1, 1]. */
    float left = v - w, right = v + w;
    float m = fmaxf(1.f, fmaxf(fabsf(left), fabsf(right)));
    left /= m; right /= m;
    /* TODO: PWM y dirección según tu driver (MOT_L_PWM, MOT_L_IN1, ... en beatrix_pins.h) */
    (void)left; (void)right;
}

static uint8_t front_blocked(void)
{
    const float d_stop = CtrlLink_Param("d_stop", 25.f);
    return (!isnan(dist_cm[0]) && dist_cm[0] < d_stop) || (!isnan(dist_cm[1]) && dist_cm[1] < d_stop);
}

/* Evasión reactiva de ejemplo (la misma lógica que el modo Demo de la GUI). */
static void avoid_step(float *v, float *w)
{
    static int32_t turn_ms = 0;
    static float dir = 1.f;
    const float d_stop = CtrlLink_Param("d_stop", 25.f);
    const float d_slow = CtrlLink_Param("d_slow", 50.f);
    const float vmax   = CtrlLink_Param("v_evasion", 0.5f);
    float fl = dist_cm[0], fr = dist_cm[1], l = dist_cm[2], r = dist_cm[3];  /* revisa el orden en "Pines" */
    float front = fminf(isnan(fl) ? 400.f : fl, isnan(fr) ? 400.f : fr);
    if (turn_ms > 0) { turn_ms -= TS_MS; *v = 0.f; *w = 0.8f * dir; return; }
    if (front < d_stop) {
        dir = ((isnan(l) ? 0 : l) + fl > (isnan(r) ? 0 : r) + fr) ? 1.f : -1.f;
        turn_ms = 400;
        *v = 0.f; *w = 0.8f * dir;
        return;
    }
    *v = front > d_slow ? vmax : vmax * (front - d_stop) / (d_slow - d_stop);
    *w = (!isnan(l) && l < 0.8f * d_stop) ? -0.3f : ((!isnan(r) && r < 0.8f * d_stop) ? 0.3f : 0.f);
}

static void control_step(void)
{
    read_sensors();
    if (ctrl.zero) { ctrl.zero = 0; enc_l = enc_r = 0; }

    float v = 0.f, w = 0.f;
    if (ctrl.stop) {                                   /* "S" desde la GUI */
        ctrl.stop = 0;
        integ = 0.f;
        u = 0.f;
    } else if (CtrlLink_RoutineRunning() && CtrlLink_Param("r_safe", 1.f) > 0.5f && front_blocked()) {
        /* rutina + obstáculo enfrente (la pista tiene obstáculos aleatorios):
           se queda quieta y el tiempo de la rutina no avanza hasta que se libere */
        CtrlLink_RoutineUpdate(0, &v, &w);
        v = w = 0.f;
    } else if (CtrlLink_RoutineUpdate(TS_MS, &v, &w)) {
        /* rutina grabada corriendo en la STM32: v, w ya vienen llenos */
    } else if (ctrl.mode == CTRL_MODE_MANUAL) {
        v = CtrlLink_ManualV();                        /* con watchdog de 500 ms */
        w = CtrlLink_ManualW();
    } else if (ctrl.mode == CTRL_MODE_AVOID) {
        avoid_step(&v, &w);
    } else {                                           /* automático: TODO tu controlador */
        const float KP = CtrlLink_Param("kp", 1.2f), KI = CtrlLink_Param("ki", 2.5f), UMAX = 5.0f;
        float e = ctrl.ref - y;
        integ += e * (TS_MS / 1000.f);
        u = KP * e + KI * integ;
        if (u >  UMAX) { u =  UMAX; integ -= e * (TS_MS / 1000.f); }   /* anti-windup */
        if (u < -UMAX) { u = -UMAX; integ -= e * (TS_MS / 1000.f); }
    }
    if (ctrl.mode != CTRL_MODE_AUTO || CtrlLink_RoutineRunning()) u = v;
    set_motors(v, w);
}
/* USER CODE END 0 */

int main(void)
{
    /* ... HAL_Init(), SystemClock_Config(), MX_GPIO_Init(), MX_USART6_UART_Init(),
           MX_TIM1_Init(), MX_TIM3_Init(), MX_TIM6_Init(), MX_I2C1_Init() de CubeMX ... */

    /* USER CODE BEGIN 2 */
    CtrlLink_Init(&huart6, 1.0f);
    HAL_TIM_Encoder_Start(&htim1, TIM_CHANNEL_ALL);
    HAL_TIM_Encoder_Start(&htim3, TIM_CHANNEL_ALL);
    HAL_TIM_Base_Start_IT(&htim6);
    CtrlLink_Print("STM32 lista");
    /* USER CODE END 2 */

    /* USER CODE BEGIN WHILE */
    uint32_t k = 0;
    while (1)
    {
        CtrlLink_Poll();                     /* comandos de la GUI + mensajes pendientes */
        if (tick_flag) {
            tick_flag = 0;
            control_step();
            k++;
            if (k % TEL_EVERY == 0)
                CtrlLink_SendTelemetry(enc_l, enc_r, yaw_deg, dist_cm[0], dist_cm[1], dist_cm[2], dist_cm[3]);
            else if (k % SEND_EVERY == 0)
                CtrlLink_Send(ctrl.mode == CTRL_MODE_AUTO ? ctrl.ref : NAN, y, u);
        }
    /* USER CODE END WHILE */
    }
}
