/*
 * main_example.c — Cómo usar ctrl_link v2 en tu main.c de CubeIDE.
 * NO es un main.c completo: copia los bloques en las secciones USER CODE
 * correspondientes. Lo marcado TODO depende de tu hardware (sensores, driver
 * de motores) y del modelo de control, que todavía está pendiente.
 *
 * CubeMX (STM32F446RE) — ver PINOUT.md o la pestaña "Pines" de la GUI:
 *   - USART3: Asynchronous, 9600 (o 115200 si reconfiguraste el HC-05), 8N1,
 *             NVIC "USART3 global interrupt" = Enabled.  PC10 TX, PC11 RX (CN7 1-2).
 *   - TIM2: PWM Generation CH1 (PA0/A0, ENA motor izq.) y CH2 (PA1/A1, ENB motor der.),
 *           como en PWM_challenge.ioc. IN1 PB0/A3, IN2 PC1/A4, IN3 PC0/A5, IN4 PA4/A2: GPIO_Output.
 *   - Ultrasónicos: ECHO por EXTI en ambos flancos (GPIO_EXTIx, Rising/Falling) y
 *           TIM5 (32 bits, sin pines) libre a 1 µs por cuenta para medir el pulso.
 *           ECHO: US1 PB6/D10 (EXTI6), US2 PC8/CN10-2 (EXTI8), US3 PB10/D6, US4 PB3/D3.
 *           TRIG: PB5/D4, PC7/D9, PB4/D5, PA10/D2 como GPIO_Output.
 *   - TIM1 y TIM3: Combined Channels = Encoder Mode TI1 and TI2 (encoders R y L).
 *   - TIM6: interrupción al periodo de muestreo (ej. 10 ms).
 *   - I2C1 (PB8 SCL / PB9 SDA): MPU6050 (0x68), magnetómetro y OLED SSD1306 (0x3C).
 */

/* USER CODE BEGIN Includes */
#include <math.h>
#include "ctrl_link.h"
#include "nav.h"           /* seguir ruta + evasión (W,...) */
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
static float dist_cm[4] = { NAN, NAN, NAN, NAN };   /* d1..d4 = US1..US4 (FR, R, FL, L) */
static int32_t enc_l = 0, enc_r = 0;
static float yaw_deg = NAN;
static Nav_t  nav;                                  /* ruta con evasión */
static Odom_t odom;
static uint8_t nav_on = 0;
/* USER CODE END PV */

/* USER CODE BEGIN 0 */
void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim)
{
    if (htim->Instance == TIM6) tick_flag = 1;
}

/* ---------- Ultrasónicos: uno a la vez, ECHO por EXTI + TIM5 a 1 µs ---------- */
static const struct { GPIO_TypeDef *tp; uint16_t tn; GPIO_TypeDef *ep; uint16_t en; } US[4] = {
    { US1_TRIG_PORT, US1_TRIG_PIN, US1_ECHO_PORT, US1_ECHO_PIN },
    { US2_TRIG_PORT, US2_TRIG_PIN, US2_ECHO_PORT, US2_ECHO_PIN },
    { US3_TRIG_PORT, US3_TRIG_PIN, US3_ECHO_PORT, US3_ECHO_PIN },
    { US4_TRIG_PORT, US4_TRIG_PIN, US4_ECHO_PORT, US4_ECHO_PIN },
};
static volatile uint8_t  us_cur = 0;
static volatile uint32_t us_rise = 0;

/* Llamar cada 25 ms (cada 2-3 ticks de TIM6): mide uno y dispara el siguiente. */
static void us_fire_next(void)
{
    us_cur = (uint8_t)((us_cur + 1u) % 4u);
    HAL_GPIO_WritePin(US[us_cur].tp, US[us_cur].tn, GPIO_PIN_SET);
    uint32_t t0 = __HAL_TIM_GET_COUNTER(&htim5);
    while (__HAL_TIM_GET_COUNTER(&htim5) - t0 < 10u) { }          /* 10 µs */
    HAL_GPIO_WritePin(US[us_cur].tp, US[us_cur].tn, GPIO_PIN_RESET);
}

void HAL_GPIO_EXTI_Callback(uint16_t pin)
{
    const uint8_t i = us_cur;
    if (pin != US[i].en) return;
    uint32_t now = __HAL_TIM_GET_COUNTER(&htim5);
    if (HAL_GPIO_ReadPin(US[i].ep, US[i].en) == GPIO_PIN_SET) {
        us_rise = now;
    } else {
        float d = (float)(now - us_rise) / 58.f;                    /* µs -> cm */
        dist_cm[i] = (d > 2.f && d < 400.f) ? d : NAN;
    }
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
    /* Puente H tipo L298N (PWM_challenge.ioc): ENA = TIM2_CH1 izq., ENB = TIM2_CH2 der.
     * IN1=1/IN2=0 avanza (así lo hace forward() del proyecto PWM_challenge). */
    const uint32_t arr = __HAL_TIM_GET_AUTORELOAD(&htim2);
    HAL_GPIO_WritePin(MOT_L_IN1_PORT, MOT_L_IN1_PIN, left  >= 0.f ? GPIO_PIN_SET : GPIO_PIN_RESET);
    HAL_GPIO_WritePin(MOT_L_IN2_PORT, MOT_L_IN2_PIN, left  >= 0.f ? GPIO_PIN_RESET : GPIO_PIN_SET);
    HAL_GPIO_WritePin(MOT_R_IN1_PORT, MOT_R_IN1_PIN, right >= 0.f ? GPIO_PIN_SET : GPIO_PIN_RESET);
    HAL_GPIO_WritePin(MOT_R_IN2_PORT, MOT_R_IN2_PIN, right >= 0.f ? GPIO_PIN_RESET : GPIO_PIN_SET);
    __HAL_TIM_SET_COMPARE(&htim2, TIM_CHANNEL_1, (uint32_t)(fabsf(left)  * (float)arr));
    __HAL_TIM_SET_COMPARE(&htim2, TIM_CHANNEL_2, (uint32_t)(fabsf(right) * (float)arr));
}

/* Cableado de Beatrix: US1 = frontal der., US2 = lateral der., US3 = frontal izq., US4 = lateral izq.
 * (pestaña Pines -> "Posición de cada ultrasónico"). Aquí se ordenan como FL, FR, L, R. */
#define US_FL 2
#define US_FR 0
#define US_L  3
#define US_R  1
static void dist_flfrlr(float out[4])
{
    out[0] = dist_cm[US_FL]; out[1] = dist_cm[US_FR]; out[2] = dist_cm[US_L]; out[3] = dist_cm[US_R];
}

static uint8_t front_blocked(void)
{
    const float d_stop = CtrlLink_Param("d_stop", 25.f);
    float fl = dist_cm[US_FL], fr = dist_cm[US_FR];
    return (!isnan(fl) && fl < d_stop) || (!isnan(fr) && fr < d_stop);
}

/* Evasión reactiva de ejemplo (la misma lógica que el modo Demo de la GUI). */
static void avoid_step(float *v, float *w)
{
    static int32_t turn_ms = 0;
    static float dir = 1.f;
    const float d_stop = CtrlLink_Param("d_stop", 25.f);
    const float d_slow = CtrlLink_Param("d_slow", 50.f);
    const float vmax   = CtrlLink_Param("v_evasion", 0.5f);
    float fl = dist_cm[US_FL], fr = dist_cm[US_FR], l = dist_cm[US_L], r = dist_cm[US_R];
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

/* Seguir la ruta que subió la GUI (botón "Correr en STM32" con "Seguir ruta + evasión").
 * La odometría va en el marco de la pose al recibir W,R. Regresa 1 si está activa. */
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
        /* v_max (m/s) y w_max (rad/s) los manda la GUI con K desde la geometría del robot */
        Nav_Init(&nav, wp, n, CtrlLink_Param("v_max", 0.76f), CtrlLink_Param("w_max", 7.7f), &p);
        Odom_Reset(&odom);
        nav_on = 1;
    }
    if (!nav_on) return 0;
    Odom_Update(&odom, enc_l, enc_r, yaw_deg,
                CtrlLink_Param("mm_tick", 0.5f) / 1000.f, CtrlLink_Param("mm_tick", 0.5f) / 1000.f,
                CtrlLink_Param("track_mm", 197.1f) / 1000.f);
    static NavState_t last = NAV_FOLLOW;
    static uint16_t last_idx = 0xFFFF, k = 0;
    float d[4];
    dist_flfrlr(d);
    NavState_t st = Nav_Step(&nav, odom.x, odom.y, odom.th, d, TS_MS / 1000.f, v, w);
    k++;
    if ((st != last || (nav.idx != last_idx && k >= 20))) {      /* WS a <= 5 Hz o al cambiar */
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

static void control_step(void)
{
    read_sensors();
    if (ctrl.zero) { ctrl.zero = 0; enc_l = enc_r = 0; Odom_Reset(&odom); }

    float v = 0.f, w = 0.f;
    if (nav_step(&v, &w)) {
        /* siguiendo la ruta con evasión: v, w ya vienen llenos */
    } else if (ctrl.stop) {                                   /* "S" desde la GUI */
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
    /* ... HAL_Init(), SystemClock_Config(), MX_GPIO_Init(), MX_USART3_UART_Init(),
           MX_TIM1_Init(), MX_TIM2_Init(), MX_TIM3_Init(), MX_TIM5_Init(), MX_TIM6_Init(),
           MX_I2C1_Init() de CubeMX ... */

    /* USER CODE BEGIN 2 */
    CtrlLink_Init(&huart3, 1.0f);
    HAL_TIM_Encoder_Start(&htim1, TIM_CHANNEL_ALL);
    HAL_TIM_Encoder_Start(&htim3, TIM_CHANNEL_ALL);
    HAL_TIM_PWM_Start(&htim2, TIM_CHANNEL_1);     /* ENA motor izq. */
    HAL_TIM_PWM_Start(&htim2, TIM_CHANNEL_2);     /* ENB motor der. */
    HAL_TIM_Base_Start(&htim5);                   /* reloj de 1 µs para los ECHO */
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
            if (k % 3 == 0) us_fire_next();   /* un ultrasónico cada 30 ms -> c/u a ~8 Hz */
            if (k % TEL_EVERY == 0)
                CtrlLink_SendTelemetry(enc_l, enc_r, yaw_deg, dist_cm[0], dist_cm[1], dist_cm[2], dist_cm[3]);
            else if (k % SEND_EVERY == 0)
                CtrlLink_Send(ctrl.mode == CTRL_MODE_AUTO ? ctrl.ref : NAN, y, u);
        }
    /* USER CODE END WHILE */
    }
}
