# GUI Beatrix

[![build](https://github.com/ICHR-BME/GUI_Beatrix/actions/workflows/build.yml/badge.svg)](https://github.com/ICHR-BME/GUI_Beatrix/actions/workflows/build.yml)

GUI de escritorio para **Beatrix**, un robot diferencial con **STM32 F446RE** que se comunica por **Bluetooth (HC-05 / HC-06)**. Grafica el lazo de control (r, y, u), maneja el robot a mano, graba y repite rutinas (también **siguiendo la ruta y rodeando obstáculos**), muestra el robot y sus 4 ultrasónicos en un mapa, activa la evasión de obstáculos y valida el mapa de pines de la Nucleo.

**📖 [Manual de usuario](control_gui/manual/MANUAL.md)**: también se abre dentro del programa con **F1**.

El diseño sigue el app kit de **ORION x FrED** (tarjetas, pestañas en píldora, columna de detalle con paro de emergencia) con la paleta grafito y la tipografía Inter (licencia OFL, incluida). Licencia MIT.

![screenshot](assets/screenshot.png)

## Instalación

Funciona en **Windows 10/11**, **macOS 12 o más nuevo** (Intel y Apple Silicon) y **Linux**. Hay dos formas: la app ya armada (no necesita Python) o correrlo desde el código.

| | App lista (sin Python) | Desde el código |
|---|---|---|
| **Windows** | `Beatrix-Control-Link.exe` | doble clic en `run.bat` |
| **macOS** | `Beatrix-macOS.zip` → `Beatrix.app` | doble clic en `run.command` (o `./run.sh`) |
| **Linux** | — | `./run.sh` |

Las apps listas se descargan de [Releases](../../releases) o de la pestaña **Actions** (último build verde → *Artifacts*).

Para probar sin robot, agrega `--demo` (`run.bat --demo`, `./run.sh --demo`) o elige **Demo** en la lista de puertos.

### Windows

1. **Opción A:** descarga `Beatrix-Control-Link.exe` y ábrelo. Si SmartScreen avisa, *Más información → Ejecutar de todas formas*.
2. **Opción B:** instala [Python 3.10+](https://www.python.org/downloads/windows/) marcando **Add python.exe to PATH**, y luego:

   ```bat
   git clone https://github.com/ICHR-BME/GUI_Beatrix.git
   cd GUI_Beatrix
   run.bat
   ```

   La primera vez crea `.venv` e instala las dependencias (1–2 min). Para generar tu propio `.exe`: `build_exe.bat`.

### macOS

**Opción A: app lista.**

1. Descarga `Beatrix-macOS.zip`, descomprímelo y arrastra **Beatrix** a *Aplicaciones*.
2. La app no está firmada con un certificado de Apple, así que la primera vez macOS la bloquea. Ábrela con **clic derecho → Abrir → Abrir**. En macOS 15 (Sequoia) o más nuevo ese botón ya no aparece: intenta abrirla una vez, ve a *Ajustes del Sistema → Privacidad y seguridad* y pulsa **Abrir de todas formas**. Desde Terminal también funciona:

   ```bash
   xattr -dr com.apple.quarantine /Applications/Beatrix.app
   ```

**Opción B: desde el código.**

1. Instala Python 3.10 o más nuevo. El `python3` que trae macOS (el de las herramientas de Xcode) suele ser 3.9 y **no sirve**. Usa el instalador de [python.org](https://www.python.org/downloads/macos/) o Homebrew:

   ```bash
   brew install python@3.12
   ```

2. Clona y corre:

   ```bash
   git clone https://github.com/ICHR-BME/GUI_Beatrix.git
   cd GUI_Beatrix
   ./run.sh            # o ./run.sh --demo
   ```

   Después basta con **doble clic en `run.command`** desde el Finder. `run.sh` busca solo el Python más nuevo que haya (3.13 → 3.10) y rehace `.venv` si se rompe.

3. Para armar tu propia app: `./build_app.sh` (deja `dist/Beatrix.app` y `dist/Beatrix-macOS.zip`).

**Conectar el HC-05 en Mac**

1. Prende el robot (el LED del HC-05 parpadea rápido).
2. *Ajustes del Sistema → Bluetooth*, busca **HC-05** y pulsa *Conectar*. PIN `1234` (o `0000`).
3. Si después de emparejarlo aparece como **Conectado**, desconéctalo ahí: no lo olvides, solo desconéctalo. Mientras macOS tenga abierta la conexión, ningún programa puede usar el puerto y sale *Resource busy*.
4. En la GUI elige el puerto **[BT] HC-05** (en Terminal se ve como `/dev/cu.HC-05` o `/dev/cu.HC-05-DevB`) y pulsa **Conectar**.

La GUI solo enseña los puertos `/dev/cu.*`. Los `/dev/tty.*` del mismo módulo se ocultan porque se quedan esperando la señal de portadora y congelan la apertura, y `Bluetooth-Incoming-Port` / `debug-console` se ocultan porque nunca son el robot. Con el cable USB del ST-Link, la Nucleo aparece como **[USB] usbmodem…**; no necesita driver.

> **Ojo con macOS y el HC-05.** El HC-05 usa Bluetooth clásico (SPP). macOS lo soporta, pero en versiones recientes hay reportes de que se empareja la primera vez y luego no se reconecta, o de que el puerto aparece «ocupado» ([Apple Community](https://discussions.apple.com/thread/255488094), [foro de Arduino](https://forum.arduino.cc/t/macos-monterey-cant-reconnect-to-hc-05-bluetooth-without-remove-re-add/1016587)). Si pasa: apaga y prende el robot, y si no aparece, *Olvidar* el HC-05 en Bluetooth y emparéjalo otra vez. Si nada funciona, usa el cable USB: el firmware habla a la vez por el HC-05 y por el ST-Link, así que basta con elegir el puerto **[USB]** ([firmware/cubeide/README.md](firmware/cubeide/README.md#bluetooth-y-usb-a-la-vez)).

En Mac los atajos usan **⌘** en vez de Ctrl (⌘R graba, ⌘1/2/3 cambian de modo) y **⌥** en vez de Alt (⌥1…5 cambian de pestaña). Los textos y tooltips de la GUI ya los muestran así. Los datos se guardan en `~/Documents/Beatrix/`.

### Linux

```bash
sudo apt install python3 python3-venv          # Debian/Ubuntu
sudo usermod -aG dialout $USER                 # permiso para los puertos serie; cierra sesión y vuelve a entrar
git clone https://github.com/ICHR-BME/GUI_Beatrix.git
cd GUI_Beatrix
./run.sh
```

Para el HC-05: empareja con `bluetoothctl` y crea el puerto con `sudo rfcomm bind 0 <MAC-del-HC-05>`; aparecerá como `/dev/rfcomm0`.

### Problemas al instalar

| Síntoma | Solución |
|---|---|
| `No encontré Python 3.10 o más nuevo` | Instala Python desde python.org (Windows: marca *Add to PATH*) o con `brew install python@3.12`. |
| Mac: *«Beatrix» no se puede abrir porque Apple no puede comprobar…* | Clic derecho → Abrir, o *Privacidad y seguridad → Abrir de todas formas*, o el comando `xattr` de arriba. |
| Mac: `run.command` no abre, *permiso denegado* | En Terminal: `chmod +x run.sh run.command` (pasa si bajaste el ZIP en vez de clonar). |
| Mac: `xcrun: error: invalid active developer path` al usar `git` | `xcode-select --install`, o baja el repo como ZIP desde GitHub. |
| `qt.qpa.plugin: Could not load the Qt platform plugin "xcb"` (Linux) | `sudo apt install libxcb-cursor0`. |
| La instalación quedó a medias | Borra la carpeta `.venv` y vuelve a correr `run.bat` / `./run.sh`. |

## Qué hace

| | |
|---|---|
| **Conexión** | Detecta los puertos Bluetooth (`[BT]`), ST-Link (`[USB]`) y el modo **Demo**. Recuerda el último puerto, se reconecta solo si se cae el Bluetooth y pide la versión del firmware (`?`). |
| **Modos** | **Auto** (manda la referencia r), **Manual** (W A S D / flechas / cruceta, con slider de velocidad y watchdog) y **Evasión** (la STM32 evade sola; se ajustan `d_stop`/`d_slow`). **Espacio / Esc = paro** siempre. |
| **Rutinas** | **● REC** graba lo que manejas en manual como segmentos (v, w, duración) y la ruta medida. Las rutinas se editan en una tabla, tienen vista previa del recorrido, opciones de velocidad, repeticiones, **espejo** y **de regreso**, y se reproducen **desde la PC** o **dentro de la STM32** (sin depender del Bluetooth). Se reproducen **por tiempo** (con **Esperar si hay obstáculo**, se pausa en vez de chocar) o en modo **Seguir ruta + evasión**: el robot sigue el recorrido por posición con la odometría y, si algo le estorba, lo rodea y vuelve a la ruta (desde la PC o dentro de la STM32 con `nav.c`). Se exportan a `.json` o a un `.h` de C. |
| **Robot** | Mapa con odometría (encoders + IMU), contorno real del robot (sacado del STEP), haces de los 4 HC-SR04 coloreados por distancia, rastro, la ruta de la rutina seleccionada y una línea de estado con el obstáculo más cercano. En Demo, **Nueva pista** acomoda los obstáculos al azar, como en la pista real. |
| **Pines** | Tabla de qué sensor va a qué pin. Valida contra las funciones alternas del F446RE (pines repetidos, SCL/SDA invertidos, encoders que no caen en CH1/CH2 de un mismo timer, TX/RX de distinto USART, pines reservados) y genera **`beatrix_pins.h`** con la lista para CubeMX. Los pines GPIO se pueden reasignar **en caliente** (`P,…`). |
| **Parámetros** | Tabla de parámetros del firmware (`K,nombre,valor`: kp, ki, d_stop…), medidas del robot y opciones (logs en CSV, cuenta regresiva…). |
| **Respuesta** | r, y, e y u en vivo; Mp, tr, ts (2 %) y e_ss del último escalón; exporta CSV y PNG. |

Los datos se guardan en `Documentos\Beatrix\` en Windows y `~/Documents/Beatrix/` en Mac y Linux (rutinas en JSON, logs en CSV, pines y configuración).

## Capturas

| Robot | Rutinas |
|---|---|
| ![Robot](control_gui/manual/img/robot.png) | ![Rutinas](control_gui/manual/img/rutinas.png) |
| **Pines** | **Evasión** |
| ![Pines](control_gui/manual/img/pines_error.png) | ![Evasión](control_gui/manual/img/evasion.png) |
| **Seguir ruta + evasión** | **Respuesta** |
| ![Seguir ruta](control_gui/manual/img/seguir_ruta.png) | ![Respuesta](control_gui/manual/img/respuesta.png) |

## El robot

Medidas tomadas de `AutonomousVehicle.STEP` (SolidWorks), que usa la GUI para dibujar el robot y calcular la odometría:

| | |
|---|---|
| Ruedas | Ø 104.1 mm. Eje motriz adelante, eje trasero libre sobre baleros 6000-2RS |
| Motores | 2 × JGA25-371 de **140 RPM** (iguales), con encoder. Velocidad nominal sin carga ≈ 0.76 m/s |
| Vía (centro a centro de las ruedas motrices) | 197.1 mm |
| Distancia entre ejes | 202.1 mm |
| Chasis | 175 × 250 mm, con tapa |
| Ultrasónicos (4 × HC-SR04) | 2 al frente (a ±50 mm del centro) y 1 en cada costado. US1 frontal der., US2 costado der., US3 frontal izq., US4 costado izq. |
| Microcontrolador | NUCLEO-F446RE · Bluetooth HC-05 en USART3 (PC10/PC11) · IMU en I2C1 · encoders en TIM1 y TIM3 · motores en TIM2 (PWM, L298N) · ultrasónicos por EXTI + TIM5 |

El mapa de pines completo está en [`firmware/stm32/PINOUT.md`](firmware/stm32/PINOUT.md) y en la pestaña **Pines**.

## Estado del proyecto

**Listo:** GUI completa con el diseño de ORION (conexión, modos, gráficas, rutinas, mapa, pines, parámetros, manual), firmware `ctrl_link` v2.1 y `nav.c` probados en PC (nav.c se compara paso a paso con la versión de Python), modo Demo con robot simulado y builds del `.exe` (Windows) y la `.app` (macOS) en GitHub Actions.

**Pendiente:**

- [x] **Modelo de control**: plantas identificadas (ARX por mínimos cuadrados) y PI por SIMC; todo en [`control/`](control/README.md).
- [x] **Pines de ultrasónicos actualizados**: US1 frontal derecho usa TRIG PB5 / ECHO PB6; US2 lateral derecho usa TRIG PC7 / ECHO PC8 (CN10-2). PA5 queda libre porque no tolera los 5 V del ECHO.
- [ ] Confirmar el magnetómetro: el código de PWM_challenge usa 0x2C (QMC5883P), no 0x1E (HMC5883L).
- [ ] Confirmar qué encoder es cuál: `PWM_challenge.ioc` pone el derecho en PA6/PA7 y el izquierdo en PA8/PA9, al revés de lo que usa Beatrix.
- [ ] Modelo del **IMU** (giroscopio + magnetómetro).
- [x] **Cuentas por vuelta** medidas (`cpr_l` 493.87, `cpr_r` 493.69) y giro real 3.8 rad/s (prueba fishhook).
- [x] Probado en el **robot real**: vuelta completa de 143.8 m (pista **Track3.1**, la correcta) corrida en la STM32, a ~1.6 m del inicio (≈ 1.1 %). Las pistas están en [`tracks/`](tracks/README.md).
- [ ] Calibrar la brújula en la pista y una corrección de escala del giroscopio para bajar el error de cierre.

**Por tiempo** las rutinas se repiten en lazo abierto. **Seguir ruta + evasión** corrige con la odometría, así que su precisión depende de los encoders (y del IMU para el ángulo). En el simulador, con pistas aleatorias, llega a la meta en ~3 de cada 4 corridas; las demás terminan bloqueadas en pasos angostos. En el robot real ya cierra una vuelta de 143.8 m con Track3.1 (ver [`tracks/`](tracks/README.md)).

## Protocolo

Texto ASCII, una línea por mensaje, terminada en `\n` (se acepta `\r\n`).

**STM32 → PC**

| Línea | Significado |
|---|---|
| `t_ms,r,y,u` | Muestra del lazo (también `r,y,u` o `r=… y=… u=…` con al menos dos variables). Usa `nan` para lo que no aplique. |
| `TEL,t_ms,encL,encR,yaw,d1,d2,d3,d4` | Telemetría: cuentas de los encoders, yaw del IMU en grados y los 4 ultrasónicos en cm (`nan` = sin dato). |
| `QS,i` / `QE` | La rutina guardada en la STM32 empezó el segmento *i* / terminó. |
| `WS,i,e` / `WE,r` | Siguiendo la ruta: va en el punto *i*, estado *e* (0 sigue, 1 gira, 2 rodea) / terminó (*r* = 1 llegó, 0 bloqueado o abortado). |
| `INFO,…` `OK …` `ERR …` | Respuestas a comandos. Cualquier otra línea se muestra en la consola. |

**PC → STM32**

| Comando | Significado |
|---|---|
| `R,<valor>` | Referencia |
| `M,0` / `M,1` / `M,2` | Modo automático / manual / evasión |
| `D,<v>,<w>` | Manual: avance y giro en [-1, 1]. Se reenvía cada 200 ms mientras hay movimiento. |
| `S` | Paro (también aborta la rutina) |
| `K,<nombre>,<valor>` | Parámetro (`CtrlLink_Param()` en el firmware) |
| `P,<señal>,<pin>` | Reasignar un GPIO, ej. `P,US1_TRIG,PB3` (`CtrlLink_GetPin()`) |
| `Q,C` · `Q,A,<v>,<w>,<ms>` · `Q,R,<veces>` · `Q,X` | Borrar / agregar segmento / ejecutar / abortar la rutina guardada en la STM32 (máx. 128 segmentos) |
| `W,C` · `W,A,<x_mm>,<y_mm>` · `W,R,<v>` · `W,X` | Borrar / agregar punto / seguir con evasión a velocidad *v* (0–1) / abortar la ruta en la STM32 (máx. 200 puntos, en el marco del robot al recibir `W,R`). Antes de `W,R` la GUI manda `K` con `d_stop`, `d_slow`, `mm_tick`, `track_mm`, `v_max`, `w_max`. |
| `Z` | Encoders y odometría a cero |
| `SIM,TRACK,<semilla>` | Solo modo Demo: pista nueva con obstáculos aleatorios |
| `?` | Pide `INFO` |

## Firmware (STM32CubeIDE)

**El firmware completo de Beatrix** está en [`firmware/cubeide/`](firmware/cubeide): el proyecto de CubeIDE listo para compilar y cargar (lazo de velocidad por rueda con el PI de PWM_challenge, encoders por hardware, 4 ultrasónicos, giroscopio, watchdog y paros de seguridad). Lee su [README](firmware/cubeide/README.md) antes de cargarlo: hay tres revisiones de 5 minutos con las ruedas en el aire.

Las piezas sueltas, para usarlas en otro proyecto, están en [`firmware/stm32/`](firmware/stm32):

- **`ctrl_link.h` / `ctrl_link.c`**: módulo para copiar en `Core/Inc` y `Core/Src`. Recibe por interrupción, envía sin bloquear (los mensajes cortos esperan en cola), no necesita `printf` con floats, y trae parámetros, pines en caliente, rutina a bordo y telemetría.
- **`nav.h` / `nav.c`**: seguir ruta + evasión (misma lógica que `control_gui/nav.py`) y odometría. Sin HAL; ~1.6 KB de RAM para la ruta.
- **`main_example.c`**: dónde va cada bloque en tu `main.c`: lazo a 100 Hz, modos, rutina, ruta con evasión (`nav_step`), evasión reactiva de ejemplo, mezcla diferencial y telemetría.
- **`beatrix_pins.h`**: `#define` de cada pin, generado desde la pestaña **Pines**.
- **[`PINOUT.md`](firmware/stm32/PINOUT.md)**: mapa de pines actual y cómo configurar cada periférico en CubeMX.

`CtrlLink_ManualV()` / `ManualW()` regresan 0 si pasan 500 ms sin comando `D` (watchdog): si se cae el Bluetooth, el robot se detiene.

### Conexión HC-05 ↔ Nucleo F446RE (USART3)

El Bluetooth va en los dos primeros pines del morpho izquierdo **CN7** (arriba, junto a "MB1136"):

| HC-05 | Nucleo |
|---|---|
| VCC | 5V |
| GND | GND |
| TXD | PC11 = CN7 pin 2, columna interior (USART3_RX) |
| RXD | PC10 = CN7 pin 1, columna exterior (USART3_TX) |

En CubeMX: USART3 *Asynchronous* en **PC10/PC11** (CubeMX a veces propone PB10 para TX, que aquí es un ECHO), 8N1, mismo baud que en la GUI, y **NVIC → USART3 global interrupt = Enabled**. Si conectas y no llega nada, lo primero es intercambiar los dos cables.

### Ancho de banda

A **9600 baud** caben unos 960 bytes/s. Una línea `TEL` mide ~45 bytes y una `t,r,y,u` ~30, así que el ejemplo manda cada una a **10 Hz**. `CtrlLink_Send*` descarta la muestra si el UART sigue ocupado, así que nunca frena el lazo. Para gráficas más finas, sube el HC-05 a 115200 en modo AT (botón presionado al encender, 38400 baud): `AT+UART=115200,0,0`, y cambia también el baud del UART en CubeMX y en la GUI.

## Desarrollo

```
control_gui/
  app.py          ventana principal, modos, grabación y reproducción
  ui_robot.py     pestaña Robot (mapa, sensores)        robot.py     geometría del STEP y odometría
  ui_routines.py  pestaña Rutinas                       routines.py  grabar, compactar, opciones, JSON, C
  ui_pins.py      pestaña Pines                         pins.py      funciones alternas del F446RE, validación, .h
  ui_params.py    pestaña Parámetros                    storage.py   carpetas, config, logs CSV
  link.py         hilo del puerto serie + detección BT  protocol.py  parseo de líneas y comandos
  sim.py          STM32 + robot simulados (modo Demo)   analysis.py  buffer y métricas del escalón
  nav.py          seguir ruta + evasión (= firmware/stm32/nav.c)
  manual/         MANUAL.md + capturas
firmware/cubeide/ proyecto STM32CubeIDE completo (Beatrix)
firmware/stm32/   ctrl_link, nav, ejemplo, pines
tests/            pytest (protocolo, rutinas, pines, odometría, simulador, puerto serie con pty,
                  y el firmware compilado con gcc: nav.c vs nav.py, comandos W)
```

```bash
pip install -r requirements.txt pytest
pytest -q
python main.py --demo
```

Para generar el `.exe` local se usa `build_exe.bat`. En cada push a `main`, GitHub Actions corre las pruebas y compila el `.exe`; al crear un tag `v*` lo publica en Releases.

## Versiones

- **v0.5.1**: vista **Radar** en la pestaña Robot: el robot fijo al centro con los conos de los 4 ultrasónicos, distancias y ecos que se acumulan con la odometría. Se activa sola en modo Manual.

- **v0.5**: firmware real en `firmware/cubeide/` (basado en PWM_challenge): protocolo de la GUI, PI de velocidad por rueda en ambos sentidos, encoders TIM1/TIM3, 4 ultrasónicos por EXTI, MPU6050, watchdog y paros por encoder al revés o rueda trabada. La GUI usa r en mm/s, rueda de 102 mm y 1975.5 cuentas/vuelta; nuevos parámetros `kp_l`… `yaw_sign`. CI compila el firmware.

- **v0.4**: modo **Seguir ruta + evasión** (Rutinas y panel Evasión): sigue la rutina por posición, rodea obstáculos y regresa a la ruta, desde la PC o en la STM32 (`nav.c`, comandos `W`, eventos `WS`/`WE`). Regresa la paleta **grafito**. Pruebas del firmware compilado en PC.

- **v0.3**: rediseño con el app kit de ORION x FrED (barra superior con pestañas, columna de detalle con KPIs y paro de emergencia, íconos, Inter), pistas con **obstáculos aleatorios** en el Demo, rutinas que **esperan si hay obstáculo** (PC y STM32, parámetro `r_safe`), odometría que tolera reinicios de encoders, motores de 140 RPM.

- **v0.2**: rutinas (grabar con REC, editar, reproducir desde la PC o en la STM32, espejo / regreso / velocidad, exportar JSON y .h), pestañas Robot, Pines y Parámetros, modo Evasión, telemetría `TEL`, logs CSV, reconexión automática, firmware `ctrl_link` v2 y manual de usuario (F1).
- **v0.1**: conexión Bluetooth, gráficas r / y / u, métricas del escalón, modo manual, modo Demo y `.exe`.
