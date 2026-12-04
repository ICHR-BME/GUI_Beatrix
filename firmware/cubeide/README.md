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
| `kp_l`, `ki_l` | 0.5806, 1.7822 | PI de la rueda izquierda, en % de PWM por mm/s (SIMC sobre la planta identificada; el firmware los pasa a cuentas ×9.99) |
| `kp_r`, `ki_r` | 0.5309, 1.6930 | PI de la rueda derecha, mismas unidades |
| `auto_max_s` | 8 | Automático se detiene tras estos segundos (0 = nunca) |
| `drive_pi` | 0 | 1 = manual/rutinas/evasión por velocidad con el PI |
| `vmax_mm` | 600 | Con `drive_pi = 1`: velocidad de rueda para `v = 1` |
| `enc_l_sign`, `enc_r_sign` | −1, −1 | Signo de cada encoder |
| `yaw_sign` | 1 | Signo del giroscopio |
| `d_stop`, `d_slow`, `v_evasion`, `r_safe` | 25, 50, 0.5, 1 | Evasión y rutinas |
| `pwm_ramp` | 4 | Rampa del PWM: × 100 % por segundo (4 = de 0 a tope en 0.25 s; 0 = sin rampa). Frenar sigue siendo inmediato |
| `cpr_l`, `cpr_r` | 493.87, 493.69 | Pulsos por vuelta de rueda contando **un flanco de A** (el firmware cuenta 4×) |
| `wheel_mm`, `track_mm` | 102, 197.1 | Diámetro de rueda y distancia entre ruedas |
| `hh_on`, `hh_kp`, `hh_ki`, `hh_wg` | 1, 2.0, 1.0, 3.8 | Ir recto: PI de rumbo con el yaw del IMU cuando se avanza sin girar (Manual, Automático, rutinas). `hh_wg` = rad/s de giro real por unidad de w (de la prueba fishhook) |
| `w_dz` | 0.25 | Giro mínimo: todo giro pedido (\|w\| > 0.02) arranca en este valor y crece hasta 1, porque con menos diferencia las ruedas traseras no dejan girar. Aplica en Manual, rutinas, Evasión y Seguir ruta. 0 = apagado |
| `odo_track` | 347 | Vía efectiva (mm) para el rumbo por encoders cuando no hay IMU (las ruedas patinan al girar). La GUI la manda al conectar; se mide con «Calibrar giro…» |
| `mag_k` | 0.05 | Qué tan rápido corrige la brújula el yaw (1/s; 0 = solo giroscopio) |
| `mag_ox` … `mag_dir` | 0 | Calibración de la brújula; los llena «Calibrar brújula» |

## Si algo falla al mover los motores

- Al arrancar, la STM32 manda `INFO reinicio por: …` (encendido o caída fuerte de voltaje, watchdog, botón RESET, programador). La GUI avisa si pasa a mitad de la sesión.
- **Watchdog**: si el lazo principal se traba más de ~1 s (por ejemplo, el I2C colgado por ruido), la STM32 se reinicia sola en vez de quedarse muda.
- **Rampa** `pwm_ramp`: arranques e inversiones sin picos de corriente.

## Rumbo: MPU6050 + QMC5883P

El yaw que manda la línea `TEL` ya no es solo el giroscopio integrado:

1. **Giroscopio (MPU6050, ±500 °/s, 100 Hz)**: da el giro rápido. Al encender mide su bias 1 s (deja el robot quieto) y **lo vuelve a aprender cada vez que el robot se queda quieto** (encoders sin moverse 0.3 s y giro < 2 °/s). Quieto, el yaw no deriva.
2. **Brújula (QMC5883P en 0x2C, ±8 G, 50 Hz)**: corrige lento la deriva que quede (constante de tiempo 1/`mag_k` = 20 s) y además afina el bias del giroscopio mientras el robot se mueve. Solo se usa si está calibrada y si |B| está entre 0.7 y 1.3 veces el de la calibración; si un motor, imán o fierro deforma el campo, se ignora.
3. **Acelerómetro**: da la inclinación (para ver si la tarjeta está montada plana).

La odometría de la STM32 (seguir ruta) y el mapa de la GUI usan este yaw. El avance sale de los encoders con `cpr_l`, `cpr_r` y `wheel_mm` de cada rueda.

**Calibrar la brújula** (una vez, o cuando cambies algo de lugar en el robot): pestaña **Robot → Calibrar brújula**, gira el robot **2 vueltas completas, despacio y plano** (a mano sirve, lejos de mesas de metal) y pulsa **Terminar calibración**. La STM32 detecta sola cuál eje quedó vertical, el centro y la escala de cada eje y el sentido respecto al giroscopio, y manda `MAGCAL,…`. La GUI guarda los valores en Parámetros y los manda cada vez que te conectas.

Cada 0.5 s la STM32 manda `MAG,rumbo,|B|,estado,bias,inclinación`; la pestaña Robot lo muestra en la tarjeta **Brújula e IMU**.

## Pendientes de hardware

- **ECHO del ultrasónico 2:** el firmware lo lee en **PC8** (CN10 pin 2). Mientras siga en D13/PA5 ese sensor saldrá vacío, y PA5 recibe 5 V que no tolera. PA5 quedó como entrada para no pelear con el sensor.
- **Magnetómetro:** el firmware solo lo detecta (0x1E, 0x0D o 0x2C) y lo reporta al arrancar; no lo usa.
- **Reloj:** se quedó en 72 MHz con HSI, como estaba, para no cambiar PWM ni tiempos.

## Lo que se probó y lo que no

- Compila sin advertencias (`make` aquí y CI en GitHub).
- La lógica de control (PI, watchdog, paro por encoder al revés, rueda trabada, `auto_max_s`) se probó en la PC con un modelo simple de los motores.
- **No se ha probado en el robot.** Haz las tres revisiones de arriba antes de ponerlo en el piso.

## Bluetooth y USB a la vez

El firmware manda y recibe lo mismo por el HC-05 (USART3, PC10/PC11) y por el cable USB del ST-Link (USART2, PA2/PA3), los dos a 9600 baud. En la GUI elige **[BT]** o **[USB]** (Windows: *STMicroelectronics STLink Virtual COM Port*; Mac: `usbmodem…`; Linux: `/dev/ttyACM0`). Usa uno a la vez: si los dos mandan comandos, se mezclan.

El USB sirve para depurar en la mesa o cuando el Bluetooth falla. Con el cable puesto, prueba con las ruedas en el aire.

## Identificación de la planta (`I,…`)

La pestaña **Planta** de la GUI usa estos comandos; la STM32 genera la entrada (`ident.c`), la aplica en lazo abierto a las dos ruedas (sin rampa ni PI) y guarda 100 muestras/s en RAM (hasta 4000 = 40 s, 80 KB): PWM de cada rueda, encoders y yaw.

| Comando | Qué hace |
|---|---|
| `I,S,1,u0,x,pre_ms,hold_ms,post_ms,obst` | Escalón u0 → x → u0 |
| `I,S,2,u0,lo,hi,pre_ms,bit_ms,orden,periodos,binaria,semilla,post_ms,obst` | PRBS (binaria = 1) o APRBS (binaria = 0) entre lo y hi |
| `I,S,3,base,d1,d2,pre_ms,rampa_ms,dwell_ms,hold_ms,post_ms,dir,obst` | Fishhook (giro δ: izq = base − dir·δ, der = base + dir·δ) |
| `I,S,4,base,amp,periodo_ms,gap_ms,pre_ms,post_ms,dir,obst` | Doble cambio de carril (seno, recto, seno al revés) |
| …`,pi` al final | 1 = los % son de `vmax_mm` y van al PI de cada rueda (lazo cerrado); 0 = PWM directo |
| `I,A` | Aborta (guarda lo que lleva) |
| `I,D` / `I,D,b` | Descarga todo / reenvía el bloque b |
| `I,Q` | Estado: `IDQ,estado,n` |

Respuestas: `IDS,total_ms`, `IDF,n,motivo` (0 completa, 1 paro, 2 obstáculo, 3 falla), y en la descarga `IDH,n,10,motivo`, `IDB,b,datos,checksum` (6 muestras; por muestra 6 canales × 2 letras: diferencias de pwm_l, pwm_r, enc_l, enc_r y yaw en centésimas de grado, y el giro del gyro sin bias como valor absoluto en cuartos de °/s) y `IDE,bloques`. A 9600 baudios se descargan unas 70 muestras por segundo (una prueba de 5 s tarda ~7 s). Errores: `IDX,mensaje`. La GUI tiene una copia exacta del generador (`control_gui/ident.py`) y una prueba compara las dos.
