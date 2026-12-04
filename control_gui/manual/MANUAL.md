# Manual de usuario — GUI Beatrix

GUI Beatrix es el programa de escritorio para manejar y revisar a **Beatrix**, el robot con STM32 F446RE que se comunica por Bluetooth (HC-05). Con él puedes:

- ver en vivo la **referencia r**, la **salida y** y la **entrada u** del lazo de control,
- manejar el robot **a mano** con el teclado,
- **grabar** un recorrido y **repetirlo** después (rutinas),
- **seguir esa ruta esquivando** lo que aparezca en el camino y volver a ella,
- ver el robot en un **mapa** con sus 4 sensores de distancia,
- activar la **evasión de obstáculos**,
- cambiar **a qué pin** va cada sensor sin tocar el código a mano,
- ajustar **parámetros** del firmware (ganancias, distancias) sin recompilar.

> **Seguridad.** La primera vez que pruebes algo nuevo (una rutina, la evasión, un parámetro), hazlo con el robot **levantado** y las ruedas en el aire. La barra **Espacio** (o **Esc**) detiene el robot en cualquier momento.

## Contenido

1. [Abrir el programa](#1-abrir-el-programa)
2. [Conectar el robot](#2-conectar-el-robot)
3. [La pantalla](#3-la-pantalla)
4. [Modos: Auto, Manual y Evasión](#4-modos-auto-manual-y-evasión)
5. [Grabar una rutina](#5-grabar-una-rutina)
6. [Pestaña Rutinas](#6-pestaña-rutinas)
7. [Pestaña Planta (identificación)](#7-pestaña-planta-identificación)
8. [Pestaña Robot](#8-pestaña-robot)
9. [Pestaña Pines](#9-pestaña-pines)
10. [Pestaña Parámetros](#10-pestaña-parámetros)
11. [Pestaña Respuesta](#11-pestaña-respuesta)
12. [Atajos de teclado](#12-atajos-de-teclado)
13. [Dónde se guardan las cosas](#13-dónde-se-guardan-las-cosas)
14. [Lo que necesita el firmware](#14-lo-que-necesita-el-firmware)
15. [Problemas comunes](#15-problemas-comunes)

---

## 1. Abrir el programa

| Forma | Qué hacer |
|---|---|
| **Windows, .exe** (no necesita Python) | Descarga `Beatrix-Control-Link.exe` desde *Releases* o *Actions → Artifacts* del repo y ábrelo. |
| **Mac, .app** (no necesita Python) | Descarga `Beatrix-macOS.zip`, descomprímelo y arrastra **Beatrix** a *Aplicaciones*. La primera vez ábrelo con **clic derecho → Abrir** (la app no está firmada; ver README). |
| **Desde el código** | Windows: doble clic en `run.bat`. Mac: doble clic en `run.command` (o `./run.sh` en Terminal). Linux: `./run.sh`. La primera vez instala todo (tarda 1–2 min). |
| **Sin robot** | `run.bat --demo` / `./run.sh --demo`, o elige **Demo** en la lista de puertos. |

> En Mac los atajos usan **⌘** en lugar de Ctrl (⌘R graba, ⌘1/2/3 cambian de modo) y **⌥** en lugar de Alt (⌥1…5 cambian de pestaña). Los textos del programa ya los muestran así.

El modo **Demo** simula a la STM32 y a un robot en una pista de 4 × 3 m con tres cajas. Responde a todos los comandos igual que el firmware, así que sirve para aprender a usar el programa y para probar rutinas antes de usarlas con el robot real.

## 2. Conectar el robot

![](img/panel_conexion.png)

1. **Empareja el HC-05** una sola vez (PIN `1234` o `0000`):
   - **Windows**: *Configuración → Bluetooth y dispositivos → Agregar dispositivo*.
   - **Mac**: *Ajustes del Sistema → Bluetooth*, busca **HC-05** y pulsa *Conectar*. Después de emparejarlo, si sale «Conectado», **desconéctalo ahí** (no lo olvides): mientras macOS lo tenga abierto, ningún programa puede usar el puerto.
2. En **Puerto** elige el que dice **[BT]**. El programa ya selecciona el que tiene más probabilidad de funcionar.
3. **Baudios**: tiene que ser el mismo que el UART de la STM32. El HC-05 viene de fábrica a **9600**.
4. Pulsa **Conectar**. Con Bluetooth tarda de 2 a 5 segundos.
5. Pulsa **Info**: si el firmware responde, abajo aparece su versión.

El indicador de arriba a la derecha dice cómo va la conexión:

| Indicador | Significado |
|---|---|
| ● Desconectado | No hay conexión abierta. |
| ● Conectando… | Abriendo el puerto. |
| ● Conectado | Llegan datos. A la izquierda se ven las *muestras/s*. |
| ● Conectado · sin datos | El puerto abrió, pero la STM32 no manda nada. Ver [Problemas comunes](#15-problemas-comunes). |
| ● Reconectando… | Se cayó el Bluetooth y el programa lo intenta de nuevo (hasta 5 veces). |

> Windows crea **dos puertos COM** por cada HC-05. Si uno se queda en *sin datos*, prueba el otro.
>
> En Mac el puerto se llama como el módulo (`HC-05`, `HC-05-DevB`…). El programa solo enseña la versión `/dev/cu.…`, que es la que sirve; la `/dev/tty.…` se queda colgada al abrirla.

## 3. La pantalla

![](img/respuesta.png)

La pantalla sigue el mismo diseño que las apps de ORION:

- **Barra superior**: nombre, dispositivo conectado (ej. *COM7 · 9600 baud*), estado (**● En vivo** parpadea mientras llegan datos), las **pestañas** (Respuesta, Robot, Rutinas, Pines, Parámetros; también **Alt+1…5**), indicadores **REC** / rutina, muestras por segundo, el botón de **consola** y el del **manual**.
- **Escenario** (izquierda): el contenido de la pestaña elegida.
- **Columna de la derecha** (siempre visible): una línea de estado arriba (qué está pasando ahora), **Conexión**, **Modo**, las cuatro lecturas **r, y, u, e**, las métricas del **Último escalón** y, fija abajo, **Paro de emergencia**.
- **Consola** (botón de terminal arriba a la derecha): todo lo que manda la STM32 que no son datos (mensajes, errores) y una caja para mandar comandos a mano.

## 4. Modos: Auto, Manual y Evasión

Se cambian con los tres botones de **Modo** o con **Ctrl+1 / Ctrl+2 / Ctrl+3**. Al cambiar de modo, el programa primero manda un paro (`S`) y luego el modo nuevo (`M,0/1/2`).

### Automático
Escribe la **referencia r** y pulsa **Enviar** (o Enter). *r = 0*, *Invertir* y *Paro* son atajos. Lo que hace la STM32 con r depende del controlador, que todavía está pendiente.

### Manual

![](img/panel_manual.png)

**Ir recto con el giroscopio** (casilla bajo la cruceta, encendida por defecto): si solo avanzas o retrocedes sin girar, la STM32 fija el rumbo en cuanto el robot deja de girar y lo corrige con el yaw del IMU (lazo PI externo, parámetros `hh_kp`, `hh_ki`, `hh_wg`). Al girar con A/D el control es tuyo; al soltar, fija el rumbo nuevo. Funciona igual en Automático y en las rutinas (los tramos sin giro van rectos aunque el terreno empuje). Si el rumbo se aleja más de 30°, lo suelta y avisa: casi siempre es `yaw_sign` al revés (gira el robot a la izquierda con la mano: el yaw debe **subir**).

**Avanzar X m** (debajo): escribe la distancia y pulsa **Ir** (o Enter). El carro avanza en línea recta desde donde está, a la **Velocidad** de arriba, y se detiene solo. Por dentro es una ruta recta de dos puntos que sigue la STM32 con la odometría (en Demo la sigue la PC), así que la exactitud depende de `wheel_mm` calibrado: con encoders bien calibrados queda a unos pocos cm. Si algo queda enfrente se detiene y espera; con **Esquivar** marcado lo rodea y vuelve a la línea (si el obstáculo tapa la meta, llegar a 35 cm cuenta como llegar). Espacio lo detiene en cualquier momento.

**Velocidad en vivo**: el slider **Velocidad** se puede mover mientras el carro avanza, en manual y también durante **Avanzar X m** o **Seguir ruta** (en la STM32 o en la PC). Con el teclado: **Q** o **−** baja 5 %, **E** o **+** sube 5 % (se pueden mantener presionadas). Al arrancar una ruta el slider se pone en la velocidad con la que arranca. En la STM32 viaja como el parámetro `nav_v` (fracción de `v_max`); hace falta el firmware de esta versión.

**Giro y giro mínimo (`w_dz`)**: el deslizador *Giro* solo cambia qué tan fuerte gira con A/D; *Seguir ruta* y *Evasión* calculan su propio giro. Como las ruedas traseras agarran mucho, una diferencia chica entre ruedas no hace girar al carro: la STM32 hace que cualquier giro pedido arranque en `w_dz` (0.25 por defecto) y de ahí crezca. Para ajustarlo: Manual, Giro al 10 %, avanza con W+A y sube `w_dz` de 0.05 en 0.05 hasta que el carro apenas empiece a girar. Si en *Seguir ruta* zigzaguea sobre la línea, bájalo.

| Tecla | Acción |
|---|---|
| **W** o **↑** | Adelante |
| **S** o **↓** | Atrás |
| **A** o **←** | Gira a la izquierda |
| **D** o **→** | Gira a la derecha |
| Dos teclas juntas | Avanza girando (ej. W + A) |
| **Espacio** / **Esc** | Paro |

- El slider **Velocidad** limita qué tan rápido va (5–100 %).
- También puedes usar las flechas en pantalla, manteniéndolas presionadas.
- Mientras mantienes una tecla, el programa repite el comando cada 200 ms. Si el Bluetooth se cae, la STM32 deja de recibirlo y **frena sola en 0.5 s**.
- Las teclas no se toman en cuenta mientras escribes en una caja de texto.

### Evasión
La STM32 maneja sola y esquiva obstáculos con los 4 ultrasónicos. Desde aquí:

- **Frenar a**: si el obstáculo de enfrente está más cerca que esto, frena y gira (parámetro `d_stop`).
- **Bajar velocidad a**: a partir de esta distancia empieza a reducir la velocidad (`d_slow`).
- **Iniciar** activa el modo y abre la pestaña **Robot** para que veas los sensores. **Detener** (o Espacio) lo para.

Los obstáculos de la pista son **aleatorios**, así que la evasión es la forma de recorrerla sin conocerla de antemano. Este modo **no tiene destino**: esquiva y sigue derecho. Para ir a un lugar concreto esquivando lo que aparezca, usa **Seguir rutina con evasión** (el botón de este mismo panel) o **Seguir ruta + evasión** en la pestaña Rutinas: ver [Seguir ruta + evasión](#seguir-ruta--evasión). En modo Demo, **Nueva pista** (pestaña Robot) acomoda los obstáculos al azar para probar el algoritmo en distintas pistas.

![](img/evasion.png)

## 5. Grabar una rutina

Una **rutina** es un recorrido grabado, por ejemplo la pista que tiene que hacer el robot. Se graba manejando en modo manual.

1. Pon el robot en el **punto de inicio** de la pista, mirando hacia donde debe arrancar.
2. Elige la **velocidad** con el slider. Más lento suele salir más preciso.
3. Pulsa **Grabar** (o **Ctrl+R**). Si está activada la cuenta regresiva, verás *Grabando en 3… 2… 1…*.
4. **Maneja** el recorrido con WASD o las flechas. Arriba aparece **REC** con el tiempo.
5. Al llegar, pulsa **Detener** y escribe un **nombre**.

La rutina queda guardada y se abre en la pestaña **Rutinas**.

**Qué se guarda:** cada cambio de tecla genera un **segmento** con *avance v*, *giro w* y *duración*. Si el robot manda telemetría (encoders), también se guarda la **ruta medida** para compararla después.

**Consejos para que la rutina salga bien:**
- Usa movimientos simples: avanza recto, para, gira, vuelve a avanzar. Una curva hecha con tecla y media se repite peor.
- Las pausas al inicio y al final se quitan solas (se puede desactivar en Parámetros).
- **Los obstáculos de la pista cambian.** Graba la rutina con la pista **vacía** (o rodeando lo que haya) y luego reprodúcela con **Seguir ruta + evasión**: el robot sigue tu recorrido y rodea lo que encuentre. Con **Por tiempo** solo puede esperar (**Esperar si hay obstáculo**), no rodear.
- Al reproducir, la rutina se repite **por tiempo**, sin corregir la posición. Si una rueda patina, la batería está más baja o el piso es distinto, el robot puede terminar en otro lugar. Cuando esté listo el control de velocidad de las ruedas, la repetición será mucho más precisa.

## 6. Pestaña Rutinas

![](img/rutinas.png)

### Biblioteca (izquierda)
Muestra todas las rutinas guardadas: **Grabar nueva**, **Renombrar** (también con doble clic), **Duplicar**, **Importar…** (un `.json` de otra compu), **Eliminar** y **Abrir carpeta**.

### Segmentos (centro)
Cada fila es un tramo del recorrido y se puede **editar**: haz doble clic en un número y escribe otro.

| Columna | Qué es |
|---|---|
| **v (avance)** | −1 a 1. Positivo = adelante, negativo = atrás. 0.5 = mitad de la velocidad máxima. |
| **w (giro)** | −1 a 1. Positivo = gira a la izquierda, negativo = a la derecha. |
| **Duración** | Segundos que dura el tramo. |
| **Qué hace** | Descripción automática (ej. *Adelante 50%, gira izq. 20%*). |

Con **+ Agregar**, **− Quitar**, **↑ ↓** cambias la lista. Los cambios no se guardan hasta pulsar **Guardar cambios**. Si cambias de rutina sin guardar, el programa te pregunta.

### Vista previa (derecha)
Dibuja el recorrido **esperado** (línea morada; punto verde = inicio, cuadro rojo = final) y, si existe, el **medido al grabar** (línea punteada azul). La vista previa usa *v máx.* y *ω máx.* de Parámetros → Robot: mide esos valores en el robot real para que la vista previa se parezca a lo que pasa.

Con **Mostrar en el mapa** activado, la ruta también se dibuja en la pestaña Robot, saliendo desde donde está el robot.

### Reproducir

| Opción | Qué hace |
|---|---|
| **Velocidad** | 0.25× a 3×. Repite el **mismo recorrido** más lento o más rápido (escala v, w y los tiempos). Si a esa velocidad algo pasa de 1, se recorta y aparece un aviso, porque el recorrido cambia. |
| **Repeticiones** | Cuántas veces seguidas. |
| **Espejo** | Invierte los giros: lo que iba a la izquierda va a la derecha. Sirve para pistas simétricas. |
| **De regreso** | Recorre la ruta al revés y en reversa, para volver al punto de inicio. |
| **Mostrar en el mapa** | Dibuja la ruta en la pestaña Robot, saliendo desde donde está el robot. |
| **Esperar si hay obstáculo** | Si un sensor frontal marca menos que *Frenar a*, la rutina se pausa (el tiempo no avanza) y sigue sola cuando se libera el paso. Funciona en las dos formas de reproducir (en la STM32 con el parámetro `r_safe`). |

### Por tiempo o siguiendo la ruta

Arriba de las opciones eliges **cómo** se reproduce:

- **Por tiempo**: repite v, w y duraciones tal cual se grabaron. No sabe dónde está el robot, así que no puede rodear nada; a lo más espera (*Esperar si hay obstáculo*).
- **Seguir ruta + evasión**: convierte la rutina en una **ruta** (puntos x, y cada 5 cm) y el robot la sigue **por posición** con la odometría. Si algo le estorba, lo rodea y regresa a la ruta. Ver la sección siguiente.

### Seguir ruta + evasión

![](img/rutinas_seguir.png)

Qué ruta se usa: la **ruta medida** al grabar (si el robot mandaba telemetría y no editaste los segmentos); si no, la **esperada** del modelo, la que ves en la vista previa. **Espejo**, **De regreso** y **Velocidad** también aplican; **Repeticiones** y **Esperar si hay obstáculo** no.

Cómo esquiva, paso a paso:

1. **Sigue** la ruta (*pure pursuit*: apunta a un punto 25 cm adelante sobre la ruta). Si algo se acerca baja la velocidad.
2. Si un sensor **frontal** marca menos que *Frenar a*, **gira en sitio** hacia el lado con más espacio hasta ver libre, y un poco más.
3. **Se separa** de la ruta unos 35 cm hacia ese lado.
4. **Avanza junto** al obstáculo siguiendo una copia de la ruta desplazada. Cuando el sensor lateral deja de verlo, avanza un poco más (para que pase la cola) y **regresa** a la ruta.
5. Si vuelve a topar, repite con un rodeo más abierto. Si pasan 15 s sin avanzar sobre la ruta, se rinde: **bloqueado**.

Arriba aparece **Ruta · 62 %**, el panel derecho dice qué está haciendo (*siguiendo la ruta*, *esquivando: girando*, *esquivando: rodeando*) y en el mapa ves la ruta punteada y el recorrido real:

![](img/seguir_ruta.png)

Igual que antes, hay dos lugares donde puede correr:

| | **Reproducir** (desde la PC) | **Correr en STM32** |
|---|---|---|
| Quién calcula | La GUI, con la odometría de la telemetría; manda `D,v,w` por Bluetooth. | La STM32 (`nav.c`), con su propia odometría. La ruta se sube con `W,A` (máx. 200 puntos; si es más larga, los puntos se espacian más). |
| Necesita | Telemetría `TEL` con encoders. | `nav.c/.h` en el firmware (ver sección 13). |
| Si se cae el Bluetooth | Frena en 0.5 s. | Sigue sola. |

**Limitaciones (léelas antes de la demostración):**
- Todo depende de la **odometría**. Si las ruedas patinan o *Cuentas por vuelta* está mal, el robot sigue la ruta "en su cabeza" pero termina corrido en la pista. Con IMU el ángulo es mucho mejor.
- La ruta empieza **donde está el robot** al arrancar, mirando hacia adelante: colócalo igual que al grabar.
- No hay mapa: solo ve lo que marcan los 4 ultrasónicos en ese momento. Pasillos más angostos que el robot + 2·*Frenar a*, obstáculos pegados a la meta o una pared que tape toda la ruta pueden terminar en **bloqueado**.
- En el simulador (pistas aleatorias) llega a la meta en la mayoría de los casos, pero no en todos; a veces roza una caja al girar. Pruébalo primero con el robot levantado y luego despacio (Velocidad 0.5×).

Hay **dos formas de reproducir** (en cualquiera de los dos modos):

| | **Desde la PC** (Reproducir, F5) | **En la STM32** (Subir / Correr en STM32) |
|---|---|---|
| Cómo funciona | La GUI manda cada comando por Bluetooth en su momento. | La rutina se copia a la STM32 (máx. 128 segmentos) y la STM32 la corre sola. |
| Si se cae el Bluetooth | El robot frena en 0.5 s (watchdog). | El robot sigue con la rutina. |
| Precisión de tiempos | Depende del Bluetooth (±20–50 ms). | Exacta (reloj de la STM32). |
| Cuándo usarla | Para probar y ajustar. | Para la corrida "buena" o la demostración. |

En las dos, la barra de progreso y la tabla marcan el segmento actual. **Detener**, **Espacio** o **tocar cualquier tecla de movimiento** cortan la reproducción: siempre puedes tomar el control a mano.

### Exportar
Los dos íconos a la derecha de los botones de reproducción:
- **‹›  .h**: arreglo de C (`static const BeatrixSegment routine_x[] = {...}`) para dejar la rutina fija dentro del firmware.
- **Archivo  .json**: copia del archivo, por ejemplo para pasársela a alguien del equipo.

### Ruta desde mapa

En vez de grabar manejando (en pasto o piso con juntas la odometría se ensucia), define la pista a mano: **Rutinas → Ruta desde mapa…**

- **Coordenadas de Google Maps**: en vista **satélite**, clic derecho sobre cada punto → clic en los números (se copian como `25.650930, -100.288960`). Pega uno por línea: primero la salida (X) y luego cada punto en orden. *El robot arranca* «mirando al primer punto» (colócalo así en la pista) o con un rumbo fijo. *Cerrar la vuelta* agrega el regreso a la salida.
- **Tramos medidos**: `distancia_m, giro_grados` por línea (avanza y luego gira; + izquierda). Útil si mides la pista con cinta.
- La vista previa muestra la ruta en el marco del robot y la lista de tramos con distancias y giros: compáralos con la pista real antes de correrla.
- La rutina se crea con la ruta para **Seguir ruta + evasión** (la STM32 la sigue en lazo cerrado y rodea obstáculos). Las rutas de más de 200 puntos se reducen al subirlas.

**Copiar y editar ruta…** (bajo la lista de rutinas): hace una copia de la rutina seleccionada y la abre en este mismo diálogo para cambiarla; la original no se toca. Las rutas hechas desde el mapa vuelven con lo que escribiste (coordenadas o tramos). Las rutas viejas, las grabadas manejando y las de solo segmentos se convierten en **coordenadas de Google Maps**: te pide la salida (lat, lon copiada de Maps; la recuerda para la próxima) y, si la rutina no trae el rumbo inicial en sus notas, hacia dónde mira el robot. Cambia o agrega puntos con lo que copies de Maps y mira la vista previa.

**Una vuelta completa sin depender del Bluetooth** («Seguir ruta» con **Correr en la STM32** marcado, que es lo normal): la GUI sube la ruta a la STM32 (las esquinas exactas y puntos cada 5–25 cm; caben hasta 800, una vuelta de ~150 m) y le dice cuántos puntos son y su suma. Si por Bluetooth se perdió una línea, la STM32 no arranca («ERR ruta incompleta») y la GUI la vuelve a subir sola (hasta 3 intentos). Ya arrancada, la STM32 la recorre sola con su odometría: si se cae el Bluetooth, si la GUI se reconecta o si la desconectas o la cierras, sigue hasta el final. Para pararla: **Detener** / **Paro de emergencia** (con Bluetooth) o el **botón azul B1** del carro. Sin la casilla, la sigue la PC y se detiene si se pierde la telemetría.

**Doble cambio de carril…** (Rutinas): crea la maniobra como ruta para «Seguir ruta + evasión»: recta de entrada, cambio al otro carril, recto, regreso y recta de salida. Cada cambio es una media coseno (sin esquinas). Por defecto es ISO 3888-1 a escala 1:10: 1.5 / 3.0 / 2.5 / 2.5 / 1.5 m y 35 cm de desplazamiento, primero a la izquierda. El diálogo dice cuánto mide, cuánto tarda a la velocidad del slider y avisa si el cambio pide más giro del que da el carro (3.8 rad/s medidos) o si es más corto que 2 × `nav_ld`. Se corre como cualquier ruta (PC o «Correr en STM32»); la velocidad se puede cambiar en vivo. «Copiar y editar ruta…» vuelve a abrir este diálogo con sus medidas.

**Si se va separando de la ruta poco a poco**: el robot no sabe dónde está, lo calcula sumando lo que miden los encoders (y el giroscopio si hay IMU), así que cualquier error de rumbo crece con la distancia. Sin IMU, el rumbo sale de la diferencia entre ruedas, y como las ruedas patinan al girar, los encoders cuentan más giro del que hubo. Por eso existe la **vía efectiva** (Parámetros → Robot, por defecto 347 mm, sacada del fishhook): mídela con **Calibrar giro…** en el piso de la pista. Lo que más ayuda es que la IMU funcione (el giroscopio no patina) y la brújula calibrada (rumbo absoluto, el error ya no crece).

Precisión: Google Maps ubica puntos con ~1 m de error, y el robot se ubica con encoders + giroscopio (+ brújula calibrada), así que el error crece con la distancia recorrida. Calibra `wheel_mm` en esa superficie (5 m con cinta) y la brújula ahí mismo antes de correr.

## 7. Pestaña Planta (identificación)

Cuatro pruebas: **Escalón** y **PRBS** para identificar la planta PWM → velocidad, y **Fishhook** y **Doble carril** para revisar cómo gira el robot.

Pruebas para identificar la planta **PWM → velocidad de rueda**. Las corre la STM32 sola, en lazo abierto y con el mismo PWM en las dos ruedas: genera la entrada, guarda 100 muestras por segundo en su RAM (hasta 40 s) y al terminar la GUI las descarga. Si el Bluetooth se cae a media prueba los datos no se pierden: reconecta y pulsa **Volver a descargar**.

**Escalón**: PWM inicial → **x** durante la duración del escalón → PWM inicial otra vez.

**PRBS**: PWM inicial, luego una secuencia pseudoaleatoria de orden *n* (2ⁿ − 1 bits de *tiempo de bit* cada uno, repetida *periodos* veces) y PWM inicial al final.
- *Aleatorios entre x y y* (APRBS): en cada cambio de la PRBS sortea un nivel nuevo entre x e y. Sirve para ver la no linealidad (zona muerta, ganancia que cambia).
- *Solo x y y*: PRBS binaria clásica.
- Con la misma **semilla** la secuencia es idéntica en cada repetición y en cada corrida. La gráfica de arriba muestra exactamente lo que se va a aplicar.

**Fishhook** y **Doble carril** (maniobras de giro, en lazo abierto). El giro δ es una diferencia de PWM: rueda izquierda = avance − δ, derecha = avance + δ (con *Lado* = derecha primero se invierte).
- *Fishhook*: avanza recto, gira hasta δ₁ en la *rampa*, espera el *dwell*, gira al lado contrario hasta δ₂ con la misma rapidez, lo sostiene y regresa a recto. Muestra qué tan rápido responde el giro y si el robot patina cuando se le pide mucho.
- *Doble carril*: un periodo de seno (cambio de carril), un tramo recto y el seno al revés para volver al carril original. Sin control de rumbo el robot normalmente **no** vuelve exacto: esa diferencia es lo que luego corrige el lazo externo con el giroscopio.
- La gráfica de respuesta compara el giro medido por el **IMU** (°/s) contra el que dicen las **ruedas** ((v_der − v_izq) / vía). Si el de las ruedas es mayor, las ruedas patinan. A la derecha se dibuja la trayectoria estimada (x, y).
- Si avance + δ pasa de 100 %, la rueda exterior se recorta (aparece un aviso).

**Con el PI de cada rueda**: los % pasan a ser **% de `vmax_mm`** y van como referencia de velocidad al PI de cada rueda (lazo cerrado). Sirve para identificar lo que ve el lazo externo (giro sobre el lazo de ruedas). El CSV trae además `ref_l_mm_s` y `ref_r_mm_s`. En todas las pruebas se guarda `gyro_z_dps`: el giro del giroscopio sin bias, más limpio que derivar el yaw.

**Repeticiones**: corre la misma prueba N veces. Con *Pausar entre repeticiones* espera a que regreses el robot y pulses **Continuar**; si no, espera el descanso y sigue sola. *Detener si hay obstáculo enfrente* corta la prueba si algo queda a menos de `d_stop` (los datos hasta ahí sí se guardan).

**Archivos** (en `Documentos/Beatrix/identificacion/<fecha>_<prueba>/`):
- `repNN.csv` por repetición y `todas.csv` con todas, columnas `rep, t_s, pwm_l_pct, pwm_r_pct, enc_l, enc_r, vel_l_mm_s, vel_r_mm_s, v_long_mm_s, yaw_deg, yaw_rate_dps, yaw_rate_enc_dps, x_mm, y_mm` (yaw del IMU; + = izquierda), `gyro_z_dps`, `ref_l_mm_s`, `ref_r_mm_s`.
- `info.txt` con la configuración, el comando exacto y cómo cargarlo en MATLAB.
- Las velocidades salen de los encoders por diferencia centrada (±10 ms) con `cpr_l`, `cpr_r` y `wheel_mm` de Parámetros; `v_long_mm_s` es el promedio de las dos.

> La rampa de PWM no se aplica durante la prueba (el escalón tiene que ser escalón). Si los arranques fuertes tiran el Bluetooth, no importa: los datos quedan en la STM32. Para la prueba en el piso deja espacio: a 50 % el robot avanza ~0.35 m por segundo.

## 8. Pestaña Robot

![](img/robot.png)

- **Mapa**: posición estimada del robot (odometría con los encoders y el yaw del IMU), su rastro y el contorno real de Beatrix, con medidas sacadas del modelo CAD (`AutonomousVehicle.STEP`).
- **Haces**: el cono de cada HC-SR04, con largo igual a la distancia medida. Verde = libre, amarillo = más cerca que *Bajar velocidad a*, rojo = más cerca que *Frenar a*.
- **Distancias**: las 4 lecturas en barras.
- **Odometría**: x, y, θ, distancia recorrida, v y ω.
- **Sensores crudos**: cuentas de los encoders, yaw del IMU y a cuántos Hz llega la telemetría.
- **Línea de estado** (arriba): *Libre*, *Precaución* o *Obstáculo cerca*, con la distancia más corta y de qué sensor.
- Íconos: **centrar** en el robot, **borrar el rastro** y **reiniciar odometría** (x = y = θ = 0, y manda `Z` para que la STM32 ponga sus encoders en cero). Reinicia en el punto de inicio, antes de grabar o reproducir.
- **Nueva pista** (solo en Demo): vuelve a acomodar los obstáculos al azar, como en la pista real, y regresa el robot a la salida. El número de pista aparece en la línea de estado.

### Vista Radar

Arriba a la izquierda eliges **Mapa** o **Radar**. Al pasar a modo **Manual** cambia sola a Radar.

![](img/radar.png)

- El **robot se queda fijo al centro, mirando hacia arriba**; lo que se mueve es lo de alrededor. Es la vista para manejar a mano y para darte una idea de dónde está el robot en la pista real.
- Cada **cono** es un ultrasónico (el HC-SR04 ve unos ±15°). El **arco grueso** al final es la distancia medida: el obstáculo está en algún punto de ese arco, no necesariamente enfrente del sensor.
- Un cono **tenue y punteado** con "sin eco" es que ese sensor no regresó nada (fuera de rango o sin dato).
- **Anillos** a 25, 50, 100, 150 y 200 cm. Los punteados rojo y ámbar son *Frenar a* y *Bajar velocidad a*.
- **Ecos**: los arcos de los últimos 6 s se quedan como puntos azules que se desvanecen. Se mueven con la odometría, así que al avanzar o girar se van dibujando las paredes y cajas que pasaron por los sensores laterales. Si la odometría está mal (ruedas que patinan, signo de encoder), los ecos se embarran: en ese caso apágalos.
- Rueda del mouse para acercar; **doble clic** o el ícono de centrar regresa a la vista normal. El borrador limpia los ecos.

### Brújula e IMU

Tarjeta en la columna derecha de la pestaña Robot:

- **Rumbo brújula**: hacia dónde dice la brújula que apunta el robot, alineado con el yaw (si los dos se separan mucho, algo deforma el campo).
- **|B|**: tamaño del campo comparado con la calibración. Cerca de **1** está bien; si se sale de 0.7–1.3 la brújula se ignora.
- **Bias giroscopio**: lo que el firmware le resta al giroscopio. Se re-aprende solo cada vez que el robot se queda quieto.
- **Inclinación**: debe ser casi 0° si la tarjeta está plana.
- **Calibrar brújula**: pulsa, gira el robot 2 vueltas completas despacio y plano, y pulsa **Terminar calibración**. Los valores quedan en Parámetros (`mag_…`) y se mandan solos al conectar.

> El mapa solo se mueve si el firmware manda la línea `TEL` (ver [sección 14](#14-lo-que-necesita-el-firmware)). En modo Demo también aparecen las paredes y los obstáculos de la pista simulada.

## 9. Pestaña Pines

![](img/pines.png)

Aquí se define **a qué pin de la Nucleo va cada sensor**. Si conectaste algo mal, lo cambias aquí y el programa revisa que sea válido.

**Cambiar un pin:** haz clic en la celda **Pin** y elige de la lista, o escribe `D10`, `A0` o `PB6` y presiona Enter. Se guarda solo.

**Estado** de cada señal:

| Marca | Significado |
|---|---|
| ✓ verde | Correcto. *Periférico* dice qué configurar en CubeMX (ej. *TIM1 encoder*, *USART3*, *I2C1*). |
| ! amarillo | Funciona, pero hay algo que saber (ej. *PB3 también es SWO*). |
| ✗ rojo | **No va a funcionar**: pin repetido, SCL/SDA invertidos, TX y RX de distinto USART, encoder sin canales del mismo timer, etc. |
| · gris | Pendiente (todavía no se asigna). |

![](img/pines_error.png)

*Ejemplo: con el SCL del IMU en D14 (PB9) el programa avisa que PB9 es SDA y que probablemente están invertidos.*

**Headers Arduino** (derecha) muestra qué ocupa cada pin D0–D15 / A0–A5. Los colores indican el grupo y el rojo marca un conflicto.

**Posición de cada ultrasónico:** dice qué sensor (US1–US4, que llegan como d1–d4 en la telemetría) está en qué lugar del robot (frontal izq./der., lateral izq./der.). Así el mapa dibuja cada haz en su lugar.

**Firmware:**
- **Generar beatrix_pins.h…** crea una cabecera con un `#define` por pin (`US1_ECHO_PORT`, `US1_ECHO_PIN`…) y, al final, la lista de lo que hay que configurar en CubeMX. Cópiala a `Core/Inc` del proyecto.
- **Copiar lista para CubeMX** copia esa lista al portapapeles.
- **Enviar pines GPIO a la STM32** manda `P,<señal>,<pin>` para las señales que se pueden cambiar **en caliente** (columna *En caliente* = sí: TRIG, ECHO, IN1, IN2), sin recompilar.

> **Qué se puede cambiar en caliente y qué no.** Los encoders (timer en modo encoder), el I2C del IMU, el UART del Bluetooth y el PWM de los motores dependen de la configuración del `.ioc`. Para esos hay que cambiar el pin en CubeMX, regenerar el código y volver a compilar; la pestaña te dice si el pin nuevo sirve antes de que lo hagas.

## 10. Pestaña Parámetros

![](img/parametros.png)

### Parámetros del firmware
Una tabla de **nombre → valor** que se manda como `K,<nombre>,<valor>`. El firmware los lee con `CtrlLink_Param("kp", 1.2f)`, así que puedes ajustar ganancias o distancias **sin recompilar**.

- **Enviar seleccionado / Enviar todos**. Con **Enviar todos al conectar** se mandan solos cada vez que te conectas.
- **+ Agregar** para crear los que necesite tu controlador cuando esté el modelo de la planta.

| Parámetro | Para qué |
|---|---|
| `kp`, `ki`, `kd` | Ganancias del controlador (pendiente). |
| `ts_ms` | Periodo de muestreo del lazo. |
| `d_stop`, `d_slow` | Distancias de la evasión (cm). |
| `v_evasion` | Velocidad de crucero en evasión (0–1). |

### Robot
Medidas para la odometría y la vista previa. El diámetro de rueda (104.1 mm) y la vía (197.1 mm) vienen del STEP.

- **Cuentas por vuelta de rueda** = PPR del encoder × 4 × reducción del motorreductor. Beatrix usa dos JGA25-371 iguales de **140 RPM**; el encoder tiene 11 PPR y la reducción hay que confirmarla con la hoja del motor o midiéndola. Para medirla: marca una rueda, dale 10 vueltas a mano y divide las cuentas entre 10.
- **v máx.** y **ω máx.**: velocidad real con v = 1 y w = 1. Por defecto están los valores nominales de 140 RPM sin carga (0.76 m/s y 7.7 rad/s); con el peso del robot serán menores. Mídelas: corre 2 s en línea recta a v = 1 y divide la distancia entre 2.

### Datos
- **Carpeta de datos** (ver [sección 13](#13-dónde-se-guardan-las-cosas)).
- **Guardar cada sesión en CSV**: guarda todo lo que llega en `logs/`, en dos archivos (control y telemetría). Útil para el reporte.
- **Cuenta regresiva**, **Quitar pausas** y **Reconectar solo**.

## 11. Pestaña Respuesta

- Tres gráficas, de arriba abajo: **setpoint r** (punteada) y **salida y**; **error e = r − y** (la entrada del controlador; se quita con la casilla *Error e*); y **control u** (la salida del controlador: el PWM en %).
- **Velocidad / Rueda izq. / Rueda der. / Giro** elige qué lazo ves:
  - *Velocidad*: promedio de las dos ruedas. r = la velocidad que persigue el PI (en lazo abierto, la que se pide: comando × `vmax_mm`), y = velocidad medida con los encoders (mm/s), u = PWM promedio.
  - *Rueda izq.* / *Rueda der.*: lo mismo para una sola rueda.
  - *Giro*: r = giro pedido (w × `hh_wg`), y = giroscopio en °/s (sin IMU, la diferencia de encoders), u = PWM diferencial (der − izq)/2. + = izquierda.
  - Cambiar de vista vuelve a dibujar todo lo que ya está en memoria; las métricas (Mp, tr, ts, ess) se calculan sobre la vista elegida.
  - Necesita el firmware que manda la línea `C,t,rL,rR,yL,yR,uL,uR,g,gr` a 10 Hz. Con un firmware viejo solo llega el promedio r, y, u.
- **Ventana**: cuántos segundos se ven.
- **Pausar** congela la gráfica y deja hacer zoom con la rueda del mouse y arrastrar.
- **Auto-escala** ajusta el eje vertical solo. Si la quitas, puedes hacer zoom vertical.
- **Exportar CSV** guarda los datos (t, r, y, u, e y, con el firmware nuevo, también las 8 columnas de cada rueda y el giro) y **Imagen** guarda la gráfica en PNG.
- **Último escalón** (columna de la derecha) calcula **Mp**, **tr** (10–90 %), **ts** (banda del 2 %) y el **error en estado estacionario** del último cambio de referencia.

## 12. Atajos de teclado

| Atajo | Acción |
|---|---|
| **Espacio** / **Esc** | Paro (y corta rutinas y evasión) |
| **W A S D** / flechas | Manejar (modo manual) |
| **Ctrl+R** | Empezar / terminar grabación |
| **F5** | Reproducir la rutina seleccionada |
| **Ctrl+1 / 2 / 3** | Modo Auto / Manual / Evasión |
| **Alt+1 … 6** | Pestañas Respuesta / Robot / Rutinas / Planta / Pines / Parámetros |
| **F1** | Este manual |

## 13. Dónde se guardan las cosas

Todo va a **Documentos\Beatrix** (se puede cambiar en Parámetros → Datos):

```
Documentos\Beatrix\
  rutinas\        un .json por rutina
  logs\           sesiones en CSV (si está activado)
  pines.json      mapa de pines
  config.json     parámetros, medidas del robot y opciones
```

Las rutinas se guardan en **JSON** porque es texto legible, se puede editar a mano, se puede subir a git junto con el código y se puede convertir a C. Así se ve una:

```json
{
 "format": "beatrix-routine",
 "name": "Pista 1",
 "segments": [
  [0.5, 0.0, 1.86],
  [0.0, 0.5, 0.16],
  [0.5, 0.0, 0.99]
 ]
}
```

Cada segmento es `[v, w, duración en s]`.

## 14. Lo que necesita el firmware

Los archivos están en `firmware/stm32/` del repo: `ctrl_link.c/.h` y `nav.c/.h` (cópialos a `Core/Src` y `Core/Inc`), `beatrix_pins.h` (se genera desde la pestaña Pines) y `main_example.c` (muestra dónde va cada cosa). En resumen:

```c
CtrlLink_Init(&huart3, 1.0f);
while (1) {
    CtrlLink_Poll();                                   // comandos de la GUI
    if (tick) {                                        // cada 10 ms
        float v = 0, w = 0;
        if (nav_step(&v, &w)) { }                      // ruta + evasión (W,...), ver main_example.c
        else if (CtrlLink_RoutineUpdate(10, &v, &w)) { }  // rutina guardada en la STM32
        else if (ctrl.mode == CTRL_MODE_MANUAL) { v = CtrlLink_ManualV(); w = CtrlLink_ManualW(); }
        else if (ctrl.mode == CTRL_MODE_AVOID)  { /* tu evasión */ }
        else { /* tu controlador con ctrl.ref y CtrlLink_Param("kp", ...) */ }
        set_motors(v, w);
        CtrlLink_SendTelemetry(encL, encR, yaw, d1, d2, d3, d4);   // ~10 Hz
        CtrlLink_Send(ctrl.ref, y, u);                             // ~10 Hz
    }
}
```

**Ancho de banda:** a 9600 baud caben unos 960 bytes/s, que alcanzan para la telemetría a ~10 Hz más r, y, u a ~10 Hz. Para gráficas más finas, configura el HC-05 a 115200 (README → *Ancho de banda*).

El protocolo completo está en el README.

## 15. Problemas comunes

| Síntoma | Qué revisar |
|---|---|
| No aparece ningún puerto [BT] | Empareja el HC-05 (Windows o Mac). Pulsa ↻. En Mac, si ya estaba emparejado y no aparece, quítalo en *Ajustes → Bluetooth* (Olvidar) y vuelve a emparejarlo. |
| Mac: "Resource busy" / *está ocupado* | macOS dejó abierta la conexión. En *Ajustes → Bluetooth* desconecta el HC-05 (no lo olvides), o apaga y prende el robot, y vuelve a pulsar Conectar. |
| Se cae el Bluetooth o deja de llegar telemetría **al mover los motores** | Es la alimentación: el arranque de los motores baja el voltaje y reinicia el HC-05 o la Nucleo. La consola dice *La STM32 se reinició sola* si fue la Nucleo. Revisa: Nucleo y HC-05 con su propio regulador o batería (no del 5 V del L298N), tierras unidas, capacitor de 470–1000 µF en la entrada del L298N, 100 nF en las terminales de cada motor y cables de motor lejos de los de I2C/Bluetooth. `pwm_ramp` (por defecto 4) suaviza los arranques; bájalo a 2 si sigue pasando. |
| "Access denied" / "PermissionError" | Otro programa tiene abierto el COM (monitor serial de CubeIDE, PuTTY, Arduino). Ciérralo. |
| *Conectado · sin datos* | Prueba el otro COM del módulo. Revisa los baudios y que TX/RX estén cruzados (TX de la STM32 → RXD del HC-05). Abre la Consola para ver si llega algo. |
| Basura rara en la consola | Los baudios no coinciden entre el HC-05, la STM32 y la GUI. |
| El mapa no se mueve | El firmware no manda `TEL`, o *Cuentas por vuelta* está mal. Activa *Mostrar TEL* en la Consola. |
| El robot gira al revés en el mapa | Un encoder cuenta al revés: niega su lectura en el firmware. |
| Un haz aparece en el lugar equivocado | Corrige la *Posición de cada ultrasónico* en la pestaña Pines. |
| La rutina no termina donde debería | Normal en lazo abierto. Graba más lento, con movimientos simples, y mide v máx. / ω máx. Para la corrida final usa *Correr en STM32*. |
| La rutina se queda quieta a medio camino | Hay un obstáculo enfrente y está activado *Esperar si hay obstáculo*. Quítalo o desactiva la opción. |
| "rutina llena" | La STM32 guarda 128 segmentos. Simplifica la rutina o reprodúcela desde la PC. |
| La rutina se corta sola | Tocaste una tecla de movimiento, o el Bluetooth se cayó (reproducción desde la PC). |
| *Seguir ruta* dice "necesita telemetría" | El firmware no manda `TEL` con los encoders. Sin odometría no se puede seguir una ruta por posición. |
| Termina en **bloqueado** | Pasó 15 s esquivando sin avanzar: el paso es muy angosto o algo tapa la ruta. Mueve el obstáculo o graba otra ruta. |
| Rodea bien pero termina lejos de la meta | Odometría: revisa *Cuentas por vuelta* y el diámetro de rueda, o agrega el IMU. |
| "ruta llena" | La STM32 guarda 200 puntos; la GUI ya los espacia para que quepan. Si sale este error, actualiza `ctrl_link.c`. |
