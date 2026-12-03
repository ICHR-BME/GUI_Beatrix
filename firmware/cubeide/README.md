# Firmware de Beatrix (proyecto STM32CubeIDE)

Este es el proyecto `PWM_challenge` reescrito para hablar con la GUI. Se conserva el lazo de velocidad que ya tenían (un PI por rueda, con sus ganancias) y se agrega todo lo demás: modo manual con watchdog, ultrasónicos, giroscopio, rutinas, evasión y ruta con evasión.

## Cargarlo

1. En STM32CubeIDE: *File → Open Projects from File System* → esta carpeta (o tu carpeta `PWM_Challenge`, que ya tiene estos archivos).
2. *Project → Build* y *Run* (o el botón verde). No hace falta *Generate Code*.
3. Abre la GUI, conecta el puerto del HC-05. En la consola debe salir:
   `Beatrix fw lista. IMU ok, magnetometro ..., OLED ok. r en mm/s`

Si vuelves a generar código desde el `.ioc`, CubeMX respeta lo que está entre `USER CODE BEGIN/END`; el `.ioc` ya trae los timers y pines nuevos, pero revisa que el *Pinout* coincida con [`../stm32/PINOUT.md`](../stm32/PINOUT.md) antes de generar.

## Qué cambió respecto a PWM_challenge

| | Antes | Ahora |
|---|---|---|
| Protocolo | `AM`, `MM`, `F(500)`, `V(150)`, `T,...` | El de la GUI (`M`, `D`, `R`, `S`, `K`, `Q`, `W`, `Z`, `?`; manda `t,r,y,u` y `TEL`) |
| Encoders | EXTI en el flanco de bajada de A (494 cuentas/vuelta) | TIM1 y TIM3 en modo encoder (≈1975 cuentas/vuelta, sin interrupciones) |
| Lazo de velocidad | 10 Hz, solo hacia adelante | 20 Hz, ambos sentidos, mismas ganancias (en mm/s no dependen de la resolución) |
| Manual | Sigue andando si se cae el Bluetooth | Se detiene a los 500 ms sin comando `D` |
| Ultrasónicos | 1, por TIM4 en PB6 | 4, por EXTI + TIM5 a 1 µs, uno cada 30 ms |
| IMU | Lee con `HAL_MAX_DELAY` (se congela si falta) | Detecta el MPU6050; si no está, sigue sin yaw |
| OLED | Se actualizaba en el lazo | Solo un mensaje al arrancar (actualizarla tarda ~100 ms y frenaría el lazo) |

## Modos

- **Automático** (`M,0`): `r` es la velocidad de las dos ruedas en **mm/s** (puede ser negativa). La GUI grafica `r`, `y` = velocidad promedio medida y `u` = PWM promedio (−999…999). Se detiene solo después de `auto_max_s` segundos (8 por defecto) para que no se vaya de la mesa.
- **Manual** (`M,1`): `D,v,w` desde la GUI. Por defecto es PWM directo; con `K,drive_pi,1` va por velocidad con el PI (más parejo, pero primero confirma los signos de los encoders).
- **Evasión** (`M,2`), **rutinas** y **ruta con evasión**: igual que en la GUI.
- **Botón azul** de la Nucleo: paro.

## Primera vez: tres revisiones (5 minutos, con las ruedas en el aire)

1. **Encoders.** Modo Manual, avanza despacio. En la pestaña Robot los dos contadores deben **subir**. Si uno baja, cambia su signo en Parámetros (`enc_l_sign` o `enc_r_sign` a `1`) y envía. Los dejé en `−1` porque así sale de cómo contaba `PWM_challenge`, pero no lo pude probar en el robot.
2. **Giroscopio.** Gira el robot a mano hacia la izquierda: el ángulo debe subir. Si baja: `yaw_sign = −1`. El robot debe estar **quieto al encender** (calibra el giroscopio ~1 s).
3. **Automático.** `r = 150` mm/s → `y` debe acercarse a 150 y `u` quedarse lejos de 999.

Si algo está mal, el firmware frena solo y lo dice en la consola:
- `ERR encoder ... al reves`: la rueda cuenta contra el PWM → cambia `enc_*_sign`.
- `ERR rueda ...: PWM al tope y no avanza`: rueda trabada, motor desconectado o encoder sin señal.

Después de un error, manda `S` (o cambia de modo) para seguir.

## Parámetros (pestaña Parámetros → `K,nombre,valor`)

| Nombre | Por defecto | Qué hace |
|---|---|---|
| `kp_l`, `ki_l` | 0.2659, 1.4436 | PI de la rueda izquierda (PWM por mm/s) |
| `kp_r`, `ki_r` | 0.3267, 1.4402 | PI de la rueda derecha |
| `auto_max_s` | 8 | Automático se detiene tras estos segundos (0 = nunca) |
| `drive_pi` | 0 | 1 = manual/rutinas/evasión por velocidad con el PI |
| `vmax_mm` | 600 | Con `drive_pi = 1`: velocidad de rueda para `v = 1` |
| `enc_l_sign`, `enc_r_sign` | −1, −1 | Signo de cada encoder |
| `yaw_sign` | 1 | Signo del giroscopio |
| `d_stop`, `d_slow`, `v_evasion`, `r_safe` | 25, 50, 0.5, 1 | Evasión y rutinas |

## Pendientes de hardware

- **ECHO del ultrasónico 2:** el firmware lo lee en **PC8** (CN10 pin 2). Mientras siga en D13/PA5 ese sensor saldrá vacío, y PA5 recibe 5 V que no tolera. PA5 quedó como entrada para no pelear con el sensor.
- **Magnetómetro:** el firmware solo lo detecta (0x1E, 0x0D o 0x2C) y lo reporta al arrancar; no lo usa.
- **Reloj:** se quedó en 72 MHz con HSI, como estaba, para no cambiar PWM ni tiempos.

## Lo que se probó y lo que no

- Compila sin advertencias (`make` aquí y CI en GitHub).
- La lógica de control (PI, watchdog, paro por encoder al revés, rueda trabada, `auto_max_s`) se probó en la PC con un modelo simple de los motores.
- **No se ha probado en el robot.** Haz las tres revisiones de arriba antes de ponerlo en el piso.

## Conectar por USB en vez de Bluetooth

Útil en Mac si el HC-05 no se deja reconectar, o para depurar en la mesa. Compila con el símbolo `BEATRIX_LINK_USB` y la STM32 habla con la GUI por el cable del ST-Link (USART2, PA2/PA3, 9600 baud) en lugar del HC-05:

- **Makefile:** `make LINK=usb`
- **STM32CubeIDE:** *Project → Properties → C/C++ Build → Settings → MCU GCC Compiler → Preprocessor* y agrega `BEATRIX_LINK_USB`.

En la GUI elige el puerto **[USB]** (Windows: *STMicroelectronics STLink Virtual COM Port*; Mac: `usbmodem…`; Linux: `/dev/ttyACM0`). Con el cable puesto el robot no debe moverse por el piso: úsalo con las ruedas en el aire.
