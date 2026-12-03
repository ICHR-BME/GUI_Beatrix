# Pines de Beatrix — NUCLEO-F446RE

> Este mapa también está en la pestaña **Pines** de la GUI, que valida los cambios y genera `beatrix_pins.h`. Si cambias un pin, hazlo ahí y regenera el `.h`.

Equivalencias Arduino → STM32 según UM1724 (NUCLEO-F446RE). Cableado según las fotos del robot (dic 2026).

## Ultrasónicos (4 × HC-SR04)

Vistos desde el frente del robot: **1** frontal derecho, **3** frontal izquierdo, **2** costado derecho, **4** costado izquierdo. En la telemetría `TEL` van como d1..d4 = US1..US4; la GUI los acomoda con *Posición de cada ultrasónico* (US1→FR, US2→R, US3→FL, US4→L).

| Sensor | Posición | TRIG | ECHO | ECHO en CubeMX | Notas |
|---|---|---|---|---|---|
| US1 | Frontal der. (FR) | D4 · PB5 | D10 · PB6 | GPIO_EXTI6 | PB6 también permite TIM4_CH1; el firmware incluido usa EXTI + TIM5. |
| US2 | Costado der. (R) | D9 · PC7 | D13 · PA5 ⚠ | GPIO_EXTI5 | **Con divisor de voltaje**, ver abajo. |
| US3 | Frontal izq. (FL) | D5 · PB4 | D6 · PB10 | GPIO_EXTI10 | PB4 es NJTRST: libre con SWD. |
| US4 | Costado izq. (L) | D2 · PA10 | D3 · PB3 | GPIO_EXTI3 | PB3 es SWO: no actives el trazado SWV. |

TRIG: los cuatro como `GPIO_Output`, pulso de 10 µs. ECHO: `GPIO_EXTIx` en ambos flancos (*External Interrupt Mode with Rising/Falling edge*) y su NVIC habilitado. El ancho del pulso se mide con **TIM5** corriendo libre a 1 µs por cuenta (32 bits, sin pines; con 72 MHz en APB1×1 → PSC = 71). Distancia en cm = µs / 58. `main_example.c` los dispara uno por uno cada 30 ms para que no se escuchen entre ellos.

TIM2 ya no sirve para los ECHO: es el PWM de los motores (abajo), y su contador da la vuelta cada 1 ms.

### ECHO de US2 en D13 (PA5): lleva divisor de voltaje

PA5 **no tolera 5 V** (es salida del DAC, tipo TTa) y el HC-SR04 saca el ECHO a 5 V. Conectado directo puede dañar el pin con el tiempo. Pon un divisor:

```
ECHO (HC-SR04) ──[ 1 kΩ ]──┬── PA5 (D13)
                           [ 2 kΩ ]
                           GND
```

Así llegan ~3.3 V. Sirven también 2.2 kΩ / 3.3 kΩ o 10 kΩ / 20 kΩ. EXTI5 ya está libre porque el ECHO de US1 pasó a PB6 (EXTI6). El LED verde LD2 está en el mismo pin y parpadeará con cada medición; es normal.

Si prefieres no poner divisor, usa PC8 (CN10 pin 2), que sí tolera 5 V.

## Resto

> ⚠ `PWM_challenge.ioc` tiene los encoders al revés: *FaseA/B_der* en PA6/PA7 y *FaseA/B_izq* en PA9/PA8. Aquí se usa lo que se acordó (derecho en D7/D8). Gira una rueda a mano con la GUI conectada y mira qué contador cambia en la pestaña Robot.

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

## Motores (puente H tipo L298N)

Tomado de `PWM_challenge.ioc`:

| Señal | Header | Pin | CubeMX |
|---|---|---|---|
| ENA motor izq. (PWM) | A0 | PA0 | TIM2_CH1 PWM Generation |
| IN1 motor izq. | A3 | PB0 | GPIO_Output |
| IN2 motor izq. | A4 | PC1 | GPIO_Output |
| ENB motor der. (PWM) | A1 | PA1 | TIM2_CH2 PWM Generation |
| IN3 motor der. | A5 | PC0 | GPIO_Output |
| IN4 motor der. | A2 | PA4 | GPIO_Output |

TIM2 con PSC = 71 y ARR = 999 da **1 kHz** con el reloj de 72 MHz de ese proyecto. Si subes el reloj a 180 MHz (APB1 timers a 90 MHz), cambia PSC a 89 para seguir en 1 kHz. IN1 = 1 / IN2 = 0 es avanzar, igual que `forward()` en PWM_challenge.

## Bus I2C1 (PB8 SCL / PB9 SDA)

Comparten el bus el **MPU6050** (0x68), el **magnetómetro** y la **OLED SSD1306** (0x3C).

⚠ En `PWM_challenge` el magnetómetro está en **0x2C**, pero un HMC5883L real responde en **0x1E**. 0x2C es la dirección del **QMC5883P**, un clon que se vende como "HMC5883L" y tiene **otro mapa de registros**: escribir 0x00–0x02 y leer desde 0x03 (registros del HMC) no da el rumbo correcto en ese chip. Haz un escaneo I2C para confirmar qué chip tienes antes de confiar en el yaw del magnetómetro.

Si el MPU6050 viene en una placa GY-87/GY-88 junto con el magnetómetro, puede que el magnetómetro esté detrás del bus auxiliar del MPU: activa el *bypass* (registro 0x37, bit I2C_BYPASS_EN = 1, y 0x6A bit I2C_MST_EN = 0) para verlo en el bus principal.
