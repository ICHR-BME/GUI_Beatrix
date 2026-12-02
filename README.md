# GUI Beatrix

GUI de escritorio para ver y operar un lazo de control en una **STM32 F446RE** a través de un módulo **Bluetooth (HC-05 / HC-06)**. Grafica en vivo la **referencia r**, la **salida y** y la **entrada de control u**, mide la respuesta al escalón y trae un **modo manual** con teclado o cruceta para mover el robot.

Usa el tema oscuro *Neutral Graphite* de ORION Edu Platform. Licencia MIT.

![screenshot](assets/screenshot.png)

## Inicio rápido (Windows)

**Opción A: sin instalar nada.** Descarga `Beatrix-Control-Link.exe` de [Releases](../../releases) o de la pestaña **Actions** (último build → *Artifacts*) y ábrelo.

**Opción B: desde el código.** Instala Python 3.10+ (marca *Add to PATH*), clona el repo y haz **doble clic en `run.bat`**. La primera vez crea un entorno virtual e instala las dependencias.

```bat
git clone https://github.com/ICHR-BME/GUI_Beatrix.git
cd GUI_Beatrix
run.bat            :: o: run.bat --demo  (STM32 simulada, sin hardware)
```

En Linux o macOS se usa `./run.sh`.

### Conectar el HC-05

1. Alimenta el módulo y emparéjalo en *Configuración → Bluetooth* de Windows (PIN `1234` o `0000`).
2. Abre la app. Los puertos Bluetooth aparecen marcados con `[BT]`, y el más probable queda seleccionado.
3. Elige el baud rate (el de fábrica del HC-05 es **9600**) y pulsa **Conectar**. El LED del módulo cambia a parpadeo lento.

> Windows crea **dos COM por cada módulo** (entrante y saliente). La app intenta escoger el saliente; si se queda en *Conectado · sin datos*, prueba el otro.

## Qué hace

| Panel | Función |
|---|---|
| **Conexión** | Detecta los puertos automáticamente (Bluetooth, ST-Link USB y modo Demo). Recuerda el último puerto y baud rate. |
| **Modo automático** | Envía la referencia (Enter o *Enviar*). Atajos para `r = 0`, *Invertir* y *Paro*. |
| **Modo manual** | Cruceta en pantalla o **W A S D / flechas**, con slider de velocidad. **Espacio / Esc = paro** en cualquier modo. |
| **En vivo** | Valores actuales de r, y, u y e = r − y. |
| **Último escalón** | Sobreimpulso Mp, tiempo de subida (10–90 %), tiempo de asentamiento (2 %) y error en estado estacionario, calculados sobre el último cambio de referencia. |
| **Gráficas** | r/y (y el error, opcional) arriba y u abajo, con ventana deslizante configurable, pausa con zoom, auto-escala y exportación a CSV. |
| **Consola** | Muestra las líneas que no son datos (mensajes de depuración de la STM32) y permite enviar comandos a mano. |

## Protocolo

Texto ASCII, una línea por mensaje, terminada en `\n` (se acepta `\r\n`).

**STM32 → PC** (cualquiera de estos formatos):

```
t_ms,r,y,u        1234,1.0000,0.8732,2.1500   ← recomendado (el tiempo lo da el MCU)
r,y,u             1.0,0.8732,2.15             ← el tiempo lo pone la PC
r=1 y=0.87 u=2.1  pares clave=valor o clave:valor, en cualquier orden
```

- Los separadores pueden ser `,` `;`, espacio o tabulador.
- Usa `nan` para un valor que no aplica (por ejemplo r en modo manual).
- Con 4 columnas y el tiempo en modo *Auto*, un `t` sin punto decimal se toma como **ms** (`HAL_GetTick()`) y uno con punto como **s**. Se puede forzar en el selector *Tiempo*.
- Cualquier otra línea (`"STM32 lista"`, `"OK"`, etc.) va a la consola y no afecta las gráficas.

**PC → STM32**:

| Comando | Significado |
|---|---|
| `R,<valor>` | Nueva referencia |
| `M,0` / `M,1` | Modo automático / manual (se envía al conectar y al cambiar de modo) |
| `D,<v>,<w>` | Manual: avance `v` y giro `w`, ambos en [-1, 1]. Se reenvía cada 200 ms mientras haya movimiento |
| `S` | Paro: u = 0 |

## Firmware (STM32CubeIDE)

En [`firmware/stm32/`](firmware/stm32) están los archivos:

- `ctrl_link.h` / `ctrl_link.c`: módulo listo para copiar en `Core/Inc` y `Core/Src`. La recepción es por interrupción, el envío no bloquea, y no necesita `printf` con floats.
- `main_example.c`: muestra dónde poner cada bloque en tu `main.c`, con un PI de ejemplo que hay que sustituir por tu planta y controlador.

Uso mínimo:

```c
CtrlLink_Init(&huart6, 1.0f);              // después de MX_USART6_UART_Init()
while (1) {
    CtrlLink_Poll();                        // procesa R / M / D / S
    if (tick_flag) {                        // tu periodo de muestreo
        tick_flag = 0;
        /* control: usa ctrl.ref, ctrl.manual, CtrlLink_ManualV(), ctrl.stop */
        CtrlLink_Send(ctrl.manual ? NAN : ctrl.ref, y, u);
    }
}
```

`CtrlLink_ManualV()` / `ManualW()` regresan 0 si pasan más de 500 ms sin comando `D` (watchdog): si se cae el Bluetooth, el robot se detiene.

### Conexión HC-05 ↔ Nucleo F446RE (USART6)

En Beatrix, PA9 (D8) ya lo usa el encoder derecho, así que el Bluetooth va en USART6. El mapa completo de pines está en [`firmware/stm32/PINOUT.md`](firmware/stm32/PINOUT.md).

| HC-05 | Nucleo |
|---|---|
| VCC | 5V |
| GND | GND |
| TXD | PC7 = D9 (USART6_RX) |
| RXD | PC6 = CN10 pin 4, morpho (USART6_TX) |

En CubeMX: USART6 *Asynchronous*, 8N1, mismo baud que en la GUI, y **NVIC → USART6 global interrupt = Enabled**.

### Ancho de banda

A **9600 baud** cada línea `t,r,y,u` (unos 30 bytes) tarda unos 31 ms en enviarse, así que el máximo real es de **~25–30 muestras/s**. Hay dos formas de manejarlo:

- Controla a tu frecuencia de muestreo, pero envía 1 de cada N muestras (`SEND_EVERY` en el ejemplo). `CtrlLink_Send` descarta la muestra si el UART sigue ocupado, así que nunca frena el lazo.
- O sube el HC-05 a 115200 en modo AT (botón presionado al encender, 38400 baud): `AT+UART=115200,0,0`. Después cambia también el baud del UART en CubeMX y en la GUI.

Para depurar sin Bluetooth, el mismo módulo funciona con `huart2` (cable USB del Nucleo, puerto `[USB]` en la GUI).

## Problemas comunes

| Síntoma | Causa probable |
|---|---|
| "Access denied" / "PermissionError" | Otro programa tiene abierto el COM (monitor serial de CubeIDE, Arduino, PuTTY). Ciérralo. |
| Conecta pero *sin datos* | El otro COM del módulo, baud rate distinto, TX/RX cruzados mal o la STM32 no está enviando. Abre la *Consola*. |
| Valores raros / basura en consola | Baud rate distinto entre el HC-05, la STM32 y la GUI. |
| Tarda en conectar | Es normal con Bluetooth en Windows (2–5 s). |
| El robot sigue moviéndose al perder la conexión | Usa `CtrlLink_ManualV()` (con watchdog) en lugar de `ctrl.v`. |

## Desarrollo

```
control_gui/
  app.py        ventana, gráficas, modos
  link.py       hilo de puerto serie + detección de puertos Bluetooth + modo demo
  protocol.py   parseo de líneas y construcción de comandos
  analysis.py   buffer circular y métricas del escalón
  sim.py        planta simulada (modo demo)
  theme.py      tokens del tema oscuro de ORION
firmware/stm32/ módulo C para la STM32
tests/          pytest (incluye prueba del puerto serie con un pty virtual)
```

```bash
pip install -r requirements.txt pytest
pytest -q
python main.py --demo
```

Para generar el `.exe` local se usa `build_exe.bat`. En cada push a `main` GitHub Actions lo compila, y al crear un tag `v*` lo publica en Releases.
