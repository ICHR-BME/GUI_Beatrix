# Pines de Beatrix — NUCLEO-F446RE

> Este mapa también está en la pestaña **Pines** de la GUI, que valida los cambios y genera `beatrix_pins.h`. Si cambias un pin, hazlo ahí y regenera el `.h`.

Equivalencias Arduino → STM32 según UM1724 (NUCLEO-F446RE). Cableado según las fotos del robot (dic 2026).

## Ultrasónicos (4 × HC-SR04)

Vistos desde el frente del robot: **1** frontal derecho, **3** frontal izquierdo, **2** costado derecho, **4** costado izquierdo. En la telemetría `TEL` van como d1..d4 = US1..US4; la GUI los acomoda con *Posición de cada ultrasónico* (US1→FR, US2→R, US3→FL, US4→L).

| Sensor | Posición | TRIG | ECHO | ECHO en CubeMX | Notas |
|---|---|---|---|---|---|
| US1 | Frontal der. (FR) | D10 · PB6 | D4 · PB5 | **GPIO_EXTI5** (ambos flancos) | PB5 es TIM3_CH2, pero TIM3 ya es del encoder izquierdo. |
| US2 | Costado der. (R) | D9 · PC7 | D13 · PA5 | TIM2_CH1 Input Capture | ⚠ **PA5 no tolera 5 V** y además tiene el LED LD2. Ver abajo. |
| US3 | Frontal izq. (FL) | D5 · PB4 | D6 · PB10 | TIM2_CH3 Input Capture | PB4 es NJTRST: libre con SWD. |
| US4 | Costado izq. (L) | D2 · PA10 | D3 · PB3 | TIM2_CH2 Input Capture | PB3 es SWO: no actives el trazado SWV. |

TRIG: los cuatro como `GPIO_Output`, pulso de 10 µs. Distancia en cm = ancho del ECHO en µs / 58.

**TIM2** (32 bits) mide tres ECHO a la vez: Input Capture en ambos flancos (*Both Edges*), prescaler para 1 µs por cuenta (con 90 MHz en APB1×2: PSC = 89), NVIC TIM2 global interrupt. El de US1 va por **EXTI5** leyendo el contador de TIM2 en cada flanco. Solo puede haber un pin por línea EXTI: no pongas otro ECHO en un pin 5 (PA5, PC5…) usando EXTI. Dispara los sensores uno por uno (cada ~25 ms) para que no se escuchen entre ellos.

### ECHO de US2 en D13 (PA5): hay que cambiarlo

El HC-SR04 saca el ECHO a **5 V** y PA5 es de los pocos pines del F446 que **no** toleran 5 V (es salida del DAC, tipo TTa). Además el LED verde LD2 está conectado a ese pin. Opciones, de mejor a peor:

1. **Mover el cable a A0 (PA0)**: también es TIM2_CH1, así que el firmware no cambia. En la pestaña Pines escribe `A0` en *US2_ECHO* y regenera el `.h`.
2. Dejarlo en D13 con un **divisor** 1 kΩ / 2 kΩ en el ECHO. Funciona, pero el LED LD2 también carga la línea; si lees distancias raras, es eso.

Los demás ECHO están en pines tolerantes a 5 V (FT), pero un divisor en los cuatro no estorba.

## Resto

| Señal | Header | Pin STM32 | Periférico (CubeMX) | Notas |
|---|---|---|---|---|
| Encoder R — verde | D7 | PA8 | TIM1_CH1, **TIM1 Combined Channels = Encoder Mode TI1 and TI2** | Contador de 16 bits. Lee la diferencia como `(int16_t)(cnt - cnt_prev)`. |
| Encoder R — amarillo | D8 | PA9 | TIM1_CH2 | |
| Encoder L — verde | D11 | PA7 | TIM3_CH2, **TIM3 Encoder Mode TI1 and TI2** | |
| Encoder L — amarillo | D12 | PA6 | TIM3_CH1 | En TIM3 el verde es CH2 y en TIM1 es CH1. Si el signo sale invertido respecto al derecho, cambia la polaridad de un canal o niega la lectura. |
| IMU SDA | D14 | PB9 | I2C1_SDA | ⚠ **D14 es SDA, no SCL.** |
| IMU SCL | D15 | PB8 | I2C1_SCL | Falta confirmar el cableado de este pin. |
| HC-05 RXD ← STM32 TX | CN7 pin 1 (morpho, columna exterior) | PC10 | USART3_TX | |
| HC-05 TXD → STM32 RX | CN7 pin 2 (morpho, columna interior) | PC11 | USART3_RX | Si no llega nada, intercambia los dos cables. |

En CubeMX activa USART3 en **PC10/PC11** (por defecto puede proponer PB10 para TX, que aquí es el ECHO de US3), Asynchronous 8N1 y *USART3 global interrupt*.

Ocupados por la placa: PA2/PA3 (USART2 → ST-Link, el puerto USB), PA13/PA14 (SWD), PC13 (botón azul).

**Pendiente:** PWM y dirección de los motores. TIM1, TIM2 y TIM3 ya están ocupados; para PWM quedan **TIM8** (PC8/PC9, morpho CN10) o **TIM4** CH1/CH2 si no usas PB6/PB7 (PB6 es el TRIG de US1), y **TIM5** en PA1 (A1) si pasas el ECHO de US2 a A0.
