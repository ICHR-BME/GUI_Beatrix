# Pines de Beatrix — NUCLEO-F446RE

> Este mapa también está en la pestaña **Pines** de la GUI, que valida los cambios y genera `beatrix_pins.h`. Si cambias un pin, hazlo ahí y regenera el `.h`.

Equivalencias Arduino → STM32 según UM1724 (tabla 19, NUCLEO-F446RE).

| Señal | Header | Pin STM32 | Periférico sugerido (CubeMX) | Notas |
|---|---|---|---|---|
| Ultrasónico TRIG | D3 | PB3 | GPIO_Output, o TIM2_CH2 en PWM one-pulse (pulso de 10 µs) | PB3 también es SWO. No actives el trazado SWV en el debugger. |
| Ultrasónico ECHO | D10 | PB6 | TIM4_CH1 Input Capture en ambos flancos | Ancho del pulso en µs / 58 = distancia en cm. **ECHO sale a 5 V**: usa un divisor (p. ej. 1k/2k) o confirma que el pin sea tolerante a 5 V (FT) en el datasheet. |
| Encoder R — verde | D7 | PA8 | TIM1_CH1, **TIM1 Combined Channels = Encoder Mode TI1 and TI2** | Contador de 16 bits. Lee la diferencia como `(int16_t)(cnt - cnt_prev)`. |
| Encoder R — amarillo | D8 | PA9 | TIM1_CH2 | Por esto USART1 (PA9/PA10) queda descartado. |
| Encoder L — verde | D11 | PA7 | TIM3_CH2, **TIM3 Encoder Mode TI1 and TI2** | |
| Encoder L — amarillo | D12 | PA6 | TIM3_CH1 | En TIM3 el verde es CH2 y en TIM1 es CH1. Si el signo sale invertido respecto al derecho, cambia la polaridad de un canal o niega la lectura. |
| IMU (giroscopio + magnetómetro) SDA | D14 | PB9 | I2C1_SDA | ⚠ **D14 es SDA, no SCL.** |
| IMU SCL | D15 | PB8 | I2C1_SCL | Falta confirmar el cableado de este pin. |
| HC-05 RXD ← STM32 TX | CN10-4 (morpho) | PC6 | USART6_TX | |
| HC-05 TXD → STM32 RX | D9 | PC7 | USART6_RX | Libre: TIM3 usa PA6/PA7, no PC7. |

Ocupados por la placa: PA2/PA3 (USART2 → ST-Link VCP, el puerto USB), PA5 (LED LD2 = D13), PC13 (botón azul).

Pendiente de definir: pines PWM y dirección de los motores, y los TRIG/ECHO de los ultrasónicos 2–4. TIM2 (PA0/A0, PA1/A1) y TIM8 (PC8/PC9) siguen libres para PWM.
