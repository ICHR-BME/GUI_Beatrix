"""Enlace con la STM32: puerto serie (Bluetooth HC-05/HC-06 o USB) o simulador.

Todo corre en un hilo aparte. La GUI solo llama a send() y drain(); no hay
señales de Qt cruzando hilos, así que no se congela aunque el Bluetooth tarde.
"""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass

import serial
from serial.tools import list_ports

from .protocol import Sample, Telemetry, parse_event, parse_line, parse_loop, parse_telemetry
from .sim import DemoPlant

DEMO_PORT = "DEMO"


@dataclass
class PortInfo:
    device: str
    label: str
    bluetooth: bool
    score: int  # mayor = mejor candidato para auto-conexión


# Puertos que macOS crea siempre y que nunca son el robot
_MAC_IGNORE = ("bluetooth-incoming-port", "debug-console", "wlan-debug", "bluetooth-modem")


def list_serial_ports() -> list[PortInfo]:
    out: list[PortInfo] = []
    ports = list(list_ports.comports())
    devices = {p.device for p in ports}
    for p in ports:
        desc = p.description or ""
        hwid = (p.hwid or "").upper()
        dev = p.device
        low = dev.lower()
        if any(k in low for k in _MAC_IGNORE):
            continue
        # macOS crea /dev/tty.X y /dev/cu.X para cada puerto: solo /dev/cu.X sirve para
        # abrirlo desde un programa (tty.X espera la señal de portadora y se queda colgado).
        if dev.startswith("/dev/tty.") and dev.replace("/dev/tty.", "/dev/cu.", 1) in devices:
            continue
        text = f"{desc} {hwid} {dev}".lower()
        bt = ("bluetooth" in text or "bthenum" in text or "rfcomm" in text
              or "hc-0" in text or "hc0" in text or "devb" in text)
        score = 0
        if bt:
            score = 10
            # En Windows cada módulo emparejado crea 2 COM. El "saliente" trae la
            # MAC del módulo en el HWID; el "entrante" trae puros ceros.
            if "BTHENUM" in hwid and "000000000000" not in hwid:
                score = 20
            if dev.startswith("/dev/tty."):
                score -= 5
        elif "stlink" in text or "st-link" in text or "stm" in text or "VID:PID=0483" in hwid:
            score = 5  # ST-Link Virtual COM (cable USB); en Mac sale como /dev/cu.usbmodem…
        tag = "[BT] " if bt else ("[USB] " if score == 5 else "")
        name = dev.replace("/dev/cu.", "") if dev.startswith("/dev/cu.") else dev
        label = f"{tag}{name} — {desc}" if desc and desc != "n/a" else f"{tag}{name}"
        out.append(PortInfo(dev, label, bt, score))
    out.sort(key=lambda x: (-x.score, x.device))
    return out


def friendly_open_error(dev: str, err: Exception) -> str:
    """Mensaje de error al abrir el puerto, con la causa más probable según el sistema."""
    msg = str(err)
    low = msg.lower()
    if "busy" in low or "errno 16" in low:
        return (f"{dev} está ocupado. Cierra otros programas que lo usen (monitor serial, screen, "
                "Arduino). En Mac, si el HC-05 aparece «Conectado» en Bluetooth, desconéctalo ahí "
                "(no lo olvides) y vuelve a intentar.")
    if "permission" in low or "access is denied" in low or "errno 13" in low:
        return (f"Sin permiso para abrir {dev}. Otro programa lo tiene abierto"
                + (" o tu usuario no está en el grupo dialout (Linux)." if dev.startswith("/dev/tty") else "."))
    if dev.upper().startswith("COM") and ("filenotfound" in low or "cannot find" in low
                                          or "semaphore" in low or "no such file" in low):
        return (f"{dev} no responde. Si es el Bluetooth: el HC-05 está apagado, reiniciándose "
                "(¿bajó el voltaje al mover los motores?) o lejos. Espera unos segundos y pulsa Conectar.")
    if "no such file" in low or "could not open port" in low or "errno 2" in low:
        return (f"{dev} ya no existe. Pulsa ↻. En Mac, si el HC-05 dejó de aparecer, quítalo en "
                "Ajustes → Bluetooth (Olvidar) y vuelve a emparejarlo.")
    return msg


class LinkStats:
    def __init__(self) -> None:
        self.rx_lines = 0
        self.samples = 0
        self.bad = 0
        self.telemetry = 0
        self.last_rx = 0.0


class BaseLink:
    """Hilo con colas de entrada/salida. Subclases implementan _loop()."""

    def __init__(self, mcu_time_unit: str = "auto") -> None:
        self.mcu_time_unit = mcu_time_unit
        self._tx: queue.Queue[str] = queue.Queue()
        self._samples: queue.Queue[tuple[float, Sample]] = queue.Queue()
        self._log: queue.Queue[tuple[str, str]] = queue.Queue()  # (tipo, texto)
        self._tel: queue.Queue[tuple[float, Telemetry]] = queue.Queue()
        self._events: queue.Queue[tuple] = queue.Queue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.connected = False
        self.error: str | None = None
        self.stats = LinkStats()

    # --- API para la GUI -------------------------------------------------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)

    def send(self, text: str) -> None:
        self._tx.put(text)

    def drain_extra(self) -> tuple[list[tuple[float, Telemetry]], list[tuple]]:
        tel, ev = [], []
        try:
            while True:
                tel.append(self._tel.get_nowait())
        except queue.Empty:
            pass
        try:
            while True:
                ev.append(self._events.get_nowait())
        except queue.Empty:
            pass
        return tel, ev

    def drain(self) -> tuple[list[tuple[float, Sample]], list[tuple[str, str]]]:
        s, l = [], []
        try:
            while True:
                s.append(self._samples.get_nowait())
        except queue.Empty:
            pass
        try:
            while len(l) < 400:
                l.append(self._log.get_nowait())
        except queue.Empty:
            pass
        return s, l

    @property
    def alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    # --- interno ----------------------------------------------------------
    def _handle_line(self, line: str, now: float) -> None:
        self.stats.rx_lines += 1
        self.stats.last_rx = now
        tel = parse_telemetry(line)
        if tel is not None:
            self.stats.telemetry += 1
            self._tel.put((now, tel))
            return
        ev = parse_event(line)
        if ev is not None:
            self._events.put(ev)
            if ev[0] not in ("wstep", "qstep") and not (ev[0] == "ident" and ev[1] == "IDB"):
                # el avance se ve en la barra, no en la consola
                self._log.put(("rx", line.rstrip()))
            return
        smp = parse_loop(line) or parse_line(line, self.mcu_time_unit)
        if smp is None:
            if line.strip():
                self._log.put(("rx", line.rstrip()))
            return
        self.stats.samples += 1
        self._samples.put((now, smp))

    def _run(self) -> None:
        try:
            self._loop()
        except Exception as exc:  # noqa: BLE001 - se reporta a la GUI
            self.error = str(exc)
            self._log.put(("err", str(exc)))
        finally:
            self.connected = False


class SerialLink(BaseLink):
    def __init__(self, port: str, baud: int, mcu_time_unit: str = "auto") -> None:
        super().__init__(mcu_time_unit)
        self.port = port
        self.baud = baud

    def _loop(self) -> None:
        self._log.put(("sys", f"Abriendo {self.port} @ {self.baud} baud…"))
        ser = serial.Serial()
        ser.port = self.port
        ser.baudrate = self.baud
        ser.timeout = 0.02
        ser.write_timeout = 1.0
        try:
            ser.open()  # con Bluetooth puede tardar unos segundos
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(friendly_open_error(self.port, exc)) from exc
        try:
            ser.reset_input_buffer()
        except Exception:  # noqa: BLE001
            pass
        self.connected = True
        self._log.put(("sys", f"Conectado a {self.port}"))
        buf = bytearray()
        try:
            while not self._stop.is_set():
                # TX
                try:
                    while True:
                        msg = self._tx.get_nowait()
                        ser.write(msg.encode("ascii", "ignore"))
                        self._log.put(("tx", msg.rstrip()))
                except queue.Empty:
                    pass
                # RX
                chunk = ser.read(max(1, ser.in_waiting))
                if chunk:
                    buf.extend(chunk)
                    now = time.perf_counter()
                    while True:
                        i = buf.find(b"\n")
                        if i < 0:
                            break
                        raw = bytes(buf[:i]).replace(b"\r", b"")
                        del buf[: i + 1]
                        self._handle_line(raw.decode("ascii", "replace"), now)
                    if len(buf) > 4096:  # basura sin '\n'
                        buf.clear()
        finally:
            try:
                ser.close()
            except Exception:  # noqa: BLE001
                pass
            self._log.put(("sys", "Puerto cerrado"))


class DemoLink(BaseLink):
    """Simula una STM32 con un lazo PI sobre una planta de 1er orden, para
    probar la GUI sin hardware. Responde a los mismos comandos."""

    RATE_HZ = 200

    def _loop(self) -> None:
        plant = DemoPlant()
        self.connected = True
        self._log.put(("sys", "Modo demo: STM32 simulada (planta de 1er orden + PI y robot en una pista de 4 x 3 m)"))
        dt = 1.0 / self.RATE_HZ
        t0 = time.perf_counter()
        k = 0
        while not self._stop.is_set():
            try:
                while True:
                    msg = self._tx.get_nowait()
                    self._log.put(("tx", msg.rstrip()))
                    reply = plant.command(msg)
                    if reply:
                        self._handle_line(reply, time.perf_counter())
            except queue.Empty:
                pass
            r, y, u = plant.step(dt)
            k += 1
            now = time.perf_counter()
            if k % 20 == 0:  # lazo de cada rueda a 10 Hz, como el firmware
                self._handle_line(plant.loop_line(k * dt, r, y, u), now)
            if k % 10 == 0:  # telemetría a 20 Hz
                self._handle_line(plant.telemetry_line(), now)
            for ev in plant.pop_events():
                self._handle_line(ev, now)
            sleep = t0 + k * dt - time.perf_counter()
            if sleep > 0:
                time.sleep(sleep)
