# Pistas (rutinas) de Beatrix

Las rutas que usamos en las pruebas, tal como las guarda la GUI en `Documents\Beatrix\rutinas\`.
Para usarlas en otra PC, copia los `.json` a esa carpeta (o en la GUI: Rutinas → Abrir carpeta) y
aparecen en la lista. **La pista correcta es `Track3_1.json` (Track3.1)**: es la que completó la vuelta.
Se corren con **Seguir ruta** y, para la vuelta completa, con
**Correr en la STM32** (no depende del Bluetooth).

- **Mapa (Google Maps):** hechas con «Desde mapa…» a partir de coordenadas; la ruta está en metros en el
  marco del robot (x adelante, y a la izquierda) desde donde arranca. Se siguen por posición, no por tiempo.
  Ojo: el campo `source` guarda las coordenadas de inicio (lat/lon), así que dicen dónde está la pista.
- **Grabada manejando:** se manejó con el teclado y la GUI guardó la trayectoria de la odometría.
- *Cierre* = distancia entre el inicio y el final de la ruta (0 = vuelta cerrada).

| Archivo | Nombre | Tipo | Largo | Cierre |
|---|---|---|---|---|
| `TracV2_2.json` | TracV2.2 | Mapa (Google Maps) | 141.8 m | 0.00 m |
| `Track1.json` | Track1 | Mapa (Google Maps) | 128.4 m | 0.00 m |
| `Track3.json` | Track3 | Mapa (Google Maps) | 144.8 m | 0.00 m |
| `Track3_1.json` | **Track3.1 ✓ (la buena)** | Mapa (Google Maps) | 143.8 m | 0.00 m |
| `Track3_1_copia.json` | Track3.1 (copia) | Mapa (Google Maps) | 143.5 m | 0.00 m |
| `TrackV2.json` | TrackV2 | Mapa (Google Maps) | 135.2 m | 0.00 m |
| `TrackV2_1.json` | TrackV2.1 | Mapa (Google Maps) | 137.1 m | 0.00 m |
| `TrackV2_2.json` | TrackV2.2 | Mapa (Google Maps) | 139.8 m | 1.09 m |
| `prueba3.json` | prueba3 | Grabada manejando | 4.7 m | 4.23 m |
| `test1.json` | test1 | Grabada manejando | 129.9 m | 48.70 m |
| `test2.json` | test2 | Grabada manejando | 2.8 m | 0.66 m |
| `test3.json` | test3 | Grabada manejando | 1.7 m | 0.21 m |

## Resultado

- Primera vuelta completa corrida en la STM32 (2026-12-04) con **Track3.1** (`Track3_1.json`, 143.8 m):
  terminó a ~1.6 m del punto de inicio, **≈ 1.1 % de la distancia recorrida**. El carro creía haber cerrado la vuelta (tolerancia
  de llegada 8 cm), así que el error es de la odometría (rumbo del giroscopio, brújula sin calibrar), no del
  seguimiento.
