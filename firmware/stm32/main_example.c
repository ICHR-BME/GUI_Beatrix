/*
 * main_example.c — Cómo usar ctrl_link en tu main.c de CubeIDE.
 * NO es un main.c completo: copia solo los bloques marcados en las secciones
 * USER CODE correspondientes. La planta / controlador real van en
 * control_step(); aquí hay un PI de ejemplo para que veas el flujo.
 *
 * CubeMX (STM32F446RE):
 *   - USART6: Asynchronous, 9600 (o 115200 si reconfiguraste el HC-05), 8N1,
 *             NVIC "USART6 global interrupt" = Enabled.  PC6 TX, PC7 (D9) RX.
 *             (USART1 no se puede: PA9 = D8 lo usa el encoder derecho.)
 *   Mapa completo de pines de Beatrix: PINOUT.md
 *   - TIM6 (u otro): interrupción al periodo de muestreo Ts (ej. 100 Hz).
 */

/* USER CODE BEGIN Includes */
#include <math.h>
#include "ctrl_link.h"
/* USER CODE END Includes */

/* USER CODE BEGIN PV */
#define TS_S           0.01f   /* periodo de muestreo: 100 Hz            */
#define SEND_EVERY     4       /* manda 1 de cada 4 muestras -> 25 Hz     */
static volatile uint8_t tick_flag = 0;
static float y = 0.f, u = 0.f, integ = 0.f;
/* USER CODE END PV */

/* USER CODE BEGIN 0 */
void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim)
{
    if (htim->Instance == TIM6) tick_flag = 1;
}

static float read_output(void)      { /* TODO: lee tu sensor (encoder, ADC, ...) */ return y; }
static void  apply_input(float uin) { /* TODO: PWM / driver del motor           */ (void)uin; }

static void control_step(void)
{
    y = read_output();

    if (ctrl.stop) {                 /* "S" desde la GUI */
        ctrl.stop = 0;
        integ = 0.f;
        u = 0.f;
    } else if (ctrl.manual) {        /* modo manual: v en [-1,1] -> u */
        const float UMAX = 5.0f;
        u = CtrlLink_ManualV() * UMAX;
        /* robot diferencial: izq = v - w, der = v + w  (CtrlLink_ManualW()) */
    } else {                         /* modo automático: tu controlador */
        const float KP = 1.2f, KI = 2.5f, UMAX = 5.0f;
        float e = ctrl.ref - y;
        integ += e * TS_S;
        u = KP * e + KI * integ;
        if (u >  UMAX) { u =  UMAX; integ -= e * TS_S; }   /* anti-windup */
        if (u < -UMAX) { u = -UMAX; integ -= e * TS_S; }
    }
    apply_input(u);
}
/* USER CODE END 0 */

int main(void)
{
    /* ... HAL_Init(), SystemClock_Config(), MX_GPIO_Init(), MX_USART6_UART_Init(),
           MX_TIM6_Init() generados por CubeMX ... */

    /* USER CODE BEGIN 2 */
    CtrlLink_Init(&huart6, 1.0f);           /* referencia inicial = 1.0 */
    HAL_TIM_Base_Start_IT(&htim6);
    CtrlLink_Print("STM32 lista");          /* aparece en la consola de la GUI */
    /* USER CODE END 2 */

    /* USER CODE BEGIN WHILE */
    uint32_t k = 0;
    while (1)
    {
        CtrlLink_Poll();                     /* procesa comandos de la GUI */
        if (tick_flag) {
            tick_flag = 0;
            control_step();
            if (++k % SEND_EVERY == 0)
                CtrlLink_Send(ctrl.manual ? NAN : ctrl.ref, y, u);   /* NAN: <math.h> */
        }
    /* USER CODE END WHILE */
    }
}
