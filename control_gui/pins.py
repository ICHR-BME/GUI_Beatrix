"""Mapa de pines de Beatrix (NUCLEO-F446RE): datos, validación y generación de
beatrix_pins.h.

Las funciones alternas salen de la hoja de datos del STM32F446RE (DS10693, tabla
de funciones alternas) y del manual de la Nucleo (UM1724, tabla 19). Solo se listan
las que importan aquí (timers, USART/UART, I2C) y solo pines del encapsulado LQFP64.
Si CubeMX dice otra cosa, manda CubeMX.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

# ------------------------------------------------------------ placa
ARDUINO = {
    "D0": "PA3", "D1": "PA2", "D2": "PA10", "D3": "PB3", "D4": "PB5", "D5": "PB4",
    "D6": "PB10", "D7": "PA8", "D8": "PA9", "D9": "PC7", "D10": "PB6", "D11": "PA7",
    "D12": "PA6", "D13": "PA5", "D14": "PB9", "D15": "PB8",
    "A0": "PA0", "A1": "PA1", "A2": "PA4", "A3": "PB0", "A4": "PC1", "A5": "PC0",
}
PIN_TO_ARDUINO = {v: k for k, v in ARDUINO.items()}

ALL_PINS = ([f"PA{i}" for i in range(16)] + [f"PB{i}" for i in range(16) if i != 11]
            + [f"PC{i}" for i in range(16)] + ["PD2"])

RESERVED = {
    "PA2": "USART2_TX → ST-Link (puerto USB). Ocúpalo solo si no usas el USB serie.",
    "PA3": "USART2_RX → ST-Link (puerto USB). Ocúpalo solo si no usas el USB serie.",
    "PA13": "SWDIO: lo usa el programador/debugger.",
    "PA14": "SWCLK: lo usa el programador/debugger.",
    "PC14": "Cristal de 32 kHz (LSE).",
    "PC15": "Cristal de 32 kHz (LSE).",
}
SOFT_WARN = {
    "PA5": "Comparte con el LED verde LD2.",
    "PC13": "Botón azul B1 de la Nucleo.",
    "PB3": "También es SWO: no actives el trazado SWV en el debugger.",
    "PA15": "JTDI (JTAG); libre si usas SWD.",
    "PB4": "NJTRST (JTAG); libre si usas SWD.",
}
NOT_5V_TOLERANT = {"PA4", "PA5"}  # TTa (salidas del DAC)

TIMERS: dict[str, dict[str, list[str]]] = {
    "TIM1": {"CH1": ["PA8"], "CH2": ["PA9"], "CH3": ["PA10"], "CH4": ["PA11"]},
    "TIM2": {"CH1": ["PA0", "PA5", "PA15"], "CH2": ["PA1", "PB3"], "CH3": ["PA2", "PB10"], "CH4": ["PA3"]},
    "TIM3": {"CH1": ["PA6", "PB4", "PC6"], "CH2": ["PA7", "PB5", "PC7"], "CH3": ["PB0", "PC8"], "CH4": ["PB1", "PC9"]},
    "TIM4": {"CH1": ["PB6"], "CH2": ["PB7"], "CH3": ["PB8"], "CH4": ["PB9"]},
    "TIM5": {"CH1": ["PA0"], "CH2": ["PA1"], "CH3": ["PA2"], "CH4": ["PA3"]},
    "TIM8": {"CH1": ["PC6"], "CH2": ["PC7"], "CH3": ["PC8"], "CH4": ["PC9"]},
    "TIM9": {"CH1": ["PA2"], "CH2": ["PA3"]},
    "TIM10": {"CH1": ["PB8"]},
    "TIM11": {"CH1": ["PB9"]},
    "TIM12": {"CH1": ["PB14"], "CH2": ["PB15"]},
    "TIM13": {"CH1": ["PA6"]},
    "TIM14": {"CH1": ["PA7"]},
}
ENCODER_TIMERS = {"TIM1", "TIM2", "TIM3", "TIM4", "TIM5", "TIM8"}

UARTS = {
    "USART1": {"TX": ["PA9", "PB6"], "RX": ["PA10", "PB7"]},
    "USART2": {"TX": ["PA2"], "RX": ["PA3"]},
    "USART3": {"TX": ["PB10", "PC10"], "RX": ["PC5", "PC11"]},
    "UART4": {"TX": ["PA0", "PC10"], "RX": ["PA1", "PC11"]},
    "UART5": {"TX": ["PC12"], "RX": ["PD2"]},
    "USART6": {"TX": ["PC6"], "RX": ["PC7"]},
}
I2CS = {
    "I2C1": {"SCL": ["PB6", "PB8"], "SDA": ["PB7", "PB9"]},
    "I2C2": {"SCL": ["PB10"], "SDA": ["PB3", "PC12"]},
    "I2C3": {"SCL": ["PA8"], "SDA": ["PB4", "PC9"]},
}


def timer_channels(pin: str) -> list[tuple[str, str]]:
    return [(t, ch) for t, chs in TIMERS.items() for ch, pins in chs.items() if pin in pins]


def pin_label(pin: str) -> str:
    if not pin:
        return "— sin asignar —"
    a = PIN_TO_ARDUINO.get(pin)
    return f"{a} · {pin}" if a else f"{pin} (morpho)"


def parse_pin(text: str) -> str:
    """Acepta 'D10', 'PB6', 'pb6', 'D10 · PB6', 'PB6 (morpho)'. Regresa 'PB6' o ''."""
    t = text.strip().upper().replace(" ", "")
    if not t or t.startswith("—"):
        return ""
    for part in t.replace("·", "|").replace("(MORPHO)", "").split("|"):
        if part in ARDUINO:
            return ARDUINO[part]
        if part in ALL_PINS:
            return part
    raise ValueError(f"Pin no válido: {text!r} (usa D0–D15, A0–A5 o PA0…PC15)")


# ------------------------------------------------------------ señales
# kind: trig | echo | enc_a | enc_b | uart_tx | uart_rx | i2c_scl | i2c_sda | pwm | gpio_out
@dataclass
class Signal:
    name: str
    kind: str
    group: str
    label: str
    pin: str = ""
    note: str = ""


def default_signals() -> list[Signal]:
    # Fotos del robot (dic 2026): 1 y 3 al frente, 2 y 4 en los costados.
    us = {1: ("PB5", "PB6", "frontal der."), 2: ("PC7", "PA5", "costado der."),
          3: ("PB4", "PB10", "frontal izq."), 4: ("PA10", "PB3", "costado izq.")}
    s = []
    for i, (trig, echo, where) in us.items():
        s += [Signal(f"US{i}_TRIG", "trig", f"US{i}", f"Ultrasónico {i} ({where}) · TRIG", trig),
              Signal(f"US{i}_ECHO", "echo", f"US{i}", f"Ultrasónico {i} ({where}) · ECHO", echo)]
    s += [
        Signal("ENC_R_A", "enc_a", "ENC_R", "Encoder der. · A (verde)", "PA8"),
        Signal("ENC_R_B", "enc_b", "ENC_R", "Encoder der. · B (amarillo)", "PA9"),
        Signal("ENC_L_A", "enc_a", "ENC_L", "Encoder izq. · A (verde)", "PA7"),
        Signal("ENC_L_B", "enc_b", "ENC_L", "Encoder izq. · B (amarillo)", "PA6"),
        Signal("IMU_SDA", "i2c_sda", "IMU", "I2C1 · SDA (MPU6050, HMC5883L, OLED)", "PB9"),
        Signal("IMU_SCL", "i2c_scl", "IMU", "I2C1 · SCL (MPU6050, HMC5883L, OLED)", "PB8"),
        Signal("BT_TX", "uart_tx", "BT", "Bluetooth · TX de la STM32 → RXD del HC-05", "PC10"),
        Signal("BT_RX", "uart_rx", "BT", "Bluetooth · RX de la STM32 ← TXD del HC-05", "PC11"),
        # Puente H tipo L298N, según PWM_challenge.ioc (EN-A_izq, EN-B_der, IN1..IN4)
        Signal("MOT_L_PWM", "pwm", "MOT_L", "Motor izq. · ENA (PWM)", "PA0"),
        Signal("MOT_L_IN1", "gpio_out", "MOT_L", "Motor izq. · IN1", "PB0"),
        Signal("MOT_L_IN2", "gpio_out", "MOT_L", "Motor izq. · IN2", "PC1"),
        Signal("MOT_R_PWM", "pwm", "MOT_R", "Motor der. · ENB (PWM)", "PA1"),
        Signal("MOT_R_IN1", "gpio_out", "MOT_R", "Motor der. · IN3", "PC0"),
        Signal("MOT_R_IN2", "gpio_out", "MOT_R", "Motor der. · IN4", "PA4"),
    ]
    return s


# valores de fábrica de la versión 1 del archivo de pines (antes de cablear los 4 ultrasónicos
# y mover el Bluetooth a USART3); al cargar un archivo v1 se actualizan solo esos.
V1_DEFAULTS = {"US1_TRIG": "PB3", "US1_ECHO": "PB6", "BT_TX": "PC6", "BT_RX": "PC7"}
V1_US_POSITION = {"US1": "FL", "US2": "FR", "US3": "L", "US4": "R"}
# Cableado de ultrasónicos antes del cambio de dic. 2026; al cargarlo, actualiza
# solo estos valores de fábrica y conserva las reasignaciones manuales.
V3_WIRING_DEFAULTS = {"US1_TRIG": "PB6", "US1_ECHO": "PB5"}
# v4 (dic. 2026) tenía el ECHO de US2 en PC8; ahora vuelve a PA5 (con divisor de voltaje)
V4_WIRING_DEFAULTS = {"US2_ECHO": "PC8"}

RUNTIME_KINDS = {"trig", "echo", "gpio_out"}  # se pueden reasignar con P,... sin recompilar


@dataclass
class PinConfig:
    signals: list[Signal] = field(default_factory=default_signals)
    # posición física de cada ultrasónico (FL, FR, L, R) -> orden de d1..d4 en TEL
    us_position: dict[str, str] = field(default_factory=lambda: {"US1": "FR", "US2": "R", "US3": "FL", "US4": "L"})

    def get(self, name: str) -> Signal | None:
        return next((s for s in self.signals if s.name == name), None)

    def to_json(self) -> dict:
        return {"format": "beatrix-pins", "version": 5,
                "signals": {s.name: s.pin for s in self.signals},
                "us_position": self.us_position}

    @classmethod
    def from_json(cls, d: dict) -> "PinConfig":
        cfg = cls()
        ver = int(d.get("version", 1))
        old = ver < 2
        for name, pin in (d.get("signals") or {}).items():
            s = cfg.get(name)
            if s is None:
                continue
            if old and (pin or "") == V1_DEFAULTS.get(name, ""):
                continue        # valor de fábrica de v1: se cambia por el cableado actual
            if ver < 4 and name in V3_WIRING_DEFAULTS and pin == V3_WIRING_DEFAULTS[name]:
                continue        # actualiza los pines de ultrasonidos de fábrica
            if ver < 5 and name in V4_WIRING_DEFAULTS and pin == V4_WIRING_DEFAULTS[name]:
                continue
            if ver < 3 and not pin and name.startswith("MOT_"):
                continue        # motores pendientes antes de v3: toma los de PWM_challenge.ioc
            s.pin = pin or ""
        pos = d.get("us_position") or {}
        if not (old and pos == V1_US_POSITION):
            cfg.us_position.update(pos)
        return cfg

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_json(), fh, indent=1)

    @classmethod
    def load(cls, path: str) -> "PinConfig":
        with open(path, encoding="utf-8") as fh:
            return cls.from_json(json.load(fh))


# ------------------------------------------------------------ validación
@dataclass
class Check:
    level: str   # ok | warn | err | empty
    msg: str
    periph: str = ""


def validate(cfg: PinConfig) -> dict[str, Check]:
    res: dict[str, Check] = {}
    used: dict[str, list[str]] = {}
    for s in cfg.signals:
        if s.pin:
            used.setdefault(s.pin, []).append(s.name)

    def add(name: str, level: str, msg: str, periph: str = "") -> None:
        prev = res.get(name)
        order = {"empty": 0, "ok": 1, "warn": 2, "err": 3}
        if prev is None or order[level] > order[prev.level]:
            res[name] = Check(level, msg, periph or (prev.periph if prev else ""))
        elif prev and msg and level == prev.level and msg not in prev.msg:
            prev.msg += " " + msg
        if prev is not None and periph and not res[name].periph:
            res[name].periph = periph

    by_group: dict[str, dict[str, Signal]] = {}
    for s in cfg.signals:
        by_group.setdefault(s.group, {})[s.kind] = s

    # timers que ya ocupan los encoders (modo encoder usa el timer completo)
    enc_timers: set[str] = set()
    for g in by_group.values():
        a_, b_ = g.get("enc_a"), g.get("enc_b")
        if a_ and b_ and a_.pin and b_.pin:
            ta = {t for t, c in timer_channels(a_.pin) if c in ("CH1", "CH2")}
            tb = {t for t, c in timer_channels(b_.pin) if c in ("CH1", "CH2")}
            enc_timers |= ta & tb

    # timers que generan el PWM de los motores: su contador es de la base del PWM (p. ej. 1 kHz),
    # no sirve para medir un ECHO de hasta 25 ms con input capture
    pwm_timers: dict[str, str] = {}
    for s in cfg.signals:
        if s.kind == "pwm" and s.pin:
            tcs = [(t, c) for t, c in timer_channels(s.pin) if t not in enc_timers and not c.endswith("N")]
            if tcs:
                pwm_timers[s.name] = tcs[0][0]
    busy_timers = enc_timers | set(pwm_timers.values())

    for s in cfg.signals:
        p = s.pin
        if not p:
            add(s.name, "empty", "Pendiente.")
            continue
        if p not in ALL_PINS:
            add(s.name, "err", f"{p} no existe en el STM32F446RE de 64 pines.")
            continue
        if len(used[p]) > 1:
            add(s.name, "err", f"{p} también lo usa {', '.join(n for n in used[p] if n != s.name)}.")
        if p in RESERVED:
            add(s.name, "err" if p in ("PA13", "PA14") else "warn", RESERVED[p])
        if p in SOFT_WARN:
            add(s.name, "warn", SOFT_WARN[p])

        k = s.kind
        if k == "trig" or k == "gpio_out":
            add(s.name, "ok", "GPIO de salida.", "GPIO_Output")
        elif k == "echo":
            tcs = timer_channels(p)
            ic = [f"{t}_{c}" for t, c in tcs if t not in ("TIM9",) and t not in busy_timers
                  and not c.endswith("N")]
            per = f"{ic[0]} input capture" if ic else f"EXTI{p[2:]}"
            add(s.name, "ok", "ECHO sale a 5 V: confirma que el pin sea FT en el datasheet o usa divisor.", per)
            if p in NOT_5V_TOLERANT:
                add(s.name, "warn", f"{p} no es tolerante a 5 V: pon un divisor en el ECHO "
                                    "(1 kΩ en serie y 2 kΩ a GND) o se puede dañar el pin.")
        elif k == "pwm":
            tcs = timer_channels(p)
            free = [(t, c) for t, c in tcs if t not in enc_timers and not c.endswith("N")]
            if not tcs:
                add(s.name, "err", f"{p} no tiene canal de timer: no puede sacar PWM.")
            elif not free:
                add(s.name, "err", f"{p} solo tiene canales de timers que ya usan los encoders.")
            else:
                add(s.name, "ok", "Canales posibles: " + ", ".join(f"{t}_{c}" for t, c in free) + ".",
                    f"{free[0][0]}_{free[0][1]} PWM")
        elif k in ("enc_a", "enc_b"):
            g = by_group[s.group]
            a, b = g.get("enc_a"), g.get("enc_b")
            if not (a and b and a.pin and b.pin):
                add(s.name, "warn", "Falta el otro canal del encoder.")
                continue
            ta = {t: c for t, c in timer_channels(a.pin) if t in ENCODER_TIMERS}
            tb = {t: c for t, c in timer_channels(b.pin) if t in ENCODER_TIMERS}
            common = [t for t in ta if t in tb and {ta[t], tb[t]} == {"CH1", "CH2"}]
            if common:
                t = common[0]
                add(s.name, "ok", f"A={t}_{ta[t]}, B={t}_{tb[t]} (Encoder Mode TI1 and TI2).", f"{t} encoder")
            else:
                add(s.name, "warn",
                    "A y B no son CH1/CH2 del mismo timer: sin modo encoder por hardware; "
                    "habría que leerlo con EXTI (pierde pasos a alta velocidad).",
                    "EXTI (software)")
        elif k in ("uart_tx", "uart_rx"):
            g = by_group[s.group]
            tx, rx = g.get("uart_tx"), g.get("uart_rx")
            mine = "TX" if k == "uart_tx" else "RX"
            ok_u = [u for u, d in UARTS.items() if p in d[mine]]
            if not ok_u:
                add(s.name, "err", f"{p} no es {mine} de ningún USART.")
                continue
            other = rx if k == "uart_tx" else tx
            if other and other.pin:
                omine = "RX" if mine == "TX" else "TX"
                both = [u for u in ok_u if other.pin in UARTS[u][omine]]
                if both:
                    u = both[0]
                    add(s.name, "ok", "", u)
                    if u == "USART2":
                        add(s.name, "warn", "USART2 va al ST-Link: choca con el cable USB.")
                else:
                    add(s.name, "err", f"TX y RX no son del mismo USART ({'/'.join(ok_u)}).")
            else:
                add(s.name, "ok", "", "/".join(ok_u))
        elif k in ("i2c_scl", "i2c_sda"):
            g = by_group[s.group]
            scl, sda = g.get("i2c_scl"), g.get("i2c_sda")
            mine = "SCL" if k == "i2c_scl" else "SDA"
            ok_i = [i for i, d in I2CS.items() if p in d[mine]]
            if not ok_i:
                wrong = [i for i, d in I2CS.items() if p in d["SDA" if mine == "SCL" else "SCL"]]
                add(s.name, "err", f"{p} no es {mine}." + (f" Es {'SDA' if mine == 'SCL' else 'SCL'} de {wrong[0]}: ¿están invertidos?" if wrong else ""))
                continue
            other = sda if k == "i2c_scl" else scl
            if other and other.pin:
                both = [i for i in ok_i if other.pin in I2CS[i]["SDA" if mine == "SCL" else "SCL"]]
                if both:
                    add(s.name, "ok", "", both[0])
                else:
                    add(s.name, "err", "SCL y SDA no son del mismo I2C.")
            else:
                add(s.name, "ok", "", "/".join(ok_i))

    # dos ECHO por EXTI con el mismo número de pin chocan (EXTI6 = PA6, PB6, PC6…)
    exti: dict[str, list[str]] = {}
    for s in cfg.signals:
        if s.pin and s.kind == "echo" and res.get(s.name) and res[s.name].periph.startswith("EXTI"):
            exti.setdefault(s.pin[2:], []).append(s.name)
    for line, names in exti.items():
        if len(names) > 1:
            for n in names:
                add(n, "err", f"Comparten la línea EXTI{line}: {', '.join(names)}.")
    return res


def summary(res: dict[str, Check]) -> tuple[int, int, int]:
    e = sum(1 for c in res.values() if c.level == "err")
    w = sum(1 for c in res.values() if c.level == "warn")
    p = sum(1 for c in res.values() if c.level == "empty")
    return e, w, p


# ------------------------------------------------------------ generación de código
def generate_header(cfg: PinConfig) -> str:
    res = validate(cfg)
    L = [
        "/* beatrix_pins.h — generado por GUI Beatrix " + time.strftime("%Y-%m-%d %H:%M") + "",
        " * NO lo edites a mano: cambia los pines en la pestaña \"Pines\" y vuelve a generarlo.",
        " * Las señales de timer/USART/I2C también hay que configurarlas en CubeMX (.ioc);",
        " * abajo está la lista de lo que tiene que decir CubeMX. */",
        "#ifndef BEATRIX_PINS_H",
        "#define BEATRIX_PINS_H",
        "",
        '#include "stm32f4xx_hal.h"',
        "",
    ]
    for s in cfg.signals:
        c = res.get(s.name)
        if not s.pin:
            L.append(f"/* {s.name:<10} pendiente — {s.label} */")
            continue
        port, num = "GPIO" + s.pin[1], s.pin[2:]
        extra = f"  [{c.periph}]" if c and c.periph else ""
        if s.kind == "echo" and c and c.periph.endswith("input capture"):
            extra = f"  [{c.periph} disponible; firmware: EXTI{s.pin[2:]}]"
        L.append(f"/* {s.label} — {pin_label(s.pin)}{extra} */")
        L.append(f"#define {s.name}_PORT  {port}")
        L.append(f"#define {s.name}_PIN   GPIO_PIN_{num}")
    L += ["", "/* Posición física de cada ultrasónico (orden de d1..d4 en la telemetría) */"]
    for k, v in cfg.us_position.items():
        L.append(f"#define {k}_POSITION  \"{v}\"")
    L += ["", "/* Tabla para reasignar en caliente (comando P,<señal>,<pin>) — solo GPIO simples */",
          "#define BEATRIX_RUNTIME_PINS(X) \\"]
    rt = [s for s in cfg.signals if s.kind in RUNTIME_KINDS]
    for i, s in enumerate(rt):
        pin = s.pin or "NONE"
        L.append(f"    X({s.name}, \"{pin}\")" + (" \\" if i < len(rt) - 1 else ""))
    L += ["", "/* Lista para CubeMX:"]
    for line in cubemx_checklist(cfg, res):
        L.append(" *   " + line)
    L += [" */", "", "#endif /* BEATRIX_PINS_H */", ""]
    return "\n".join(L)


def cubemx_checklist(cfg: PinConfig, res: dict[str, Check] | None = None) -> list[str]:
    res = res or validate(cfg)
    out = []
    seen = set()
    for s in cfg.signals:
        c = res.get(s.name)
        if not s.pin or not c or not c.periph:
            continue
        key = (c.periph, s.group) if s.kind.startswith(("enc", "uart", "i2c")) else (s.name,)
        if key in seen:
            continue
        seen.add(key)
        if s.kind.startswith("enc"):
            out.append(f"{s.group}: {c.periph} (pines {cfg.get(s.group + '_A').pin}/{cfg.get(s.group + '_B').pin})")
        elif s.kind.startswith("uart"):
            out.append(f"{s.group}: {c.periph} Asynchronous 8N1 + NVIC global interrupt")
        elif s.kind.startswith("i2c"):
            out.append(f"{s.group}: {c.periph} (I2C, 100/400 kHz)")
        elif s.kind == "echo":
            # El firmware incluido usa EXTI en ambos flancos y TIM5 libre para
            # medir el pulso; un canal de captura disponible es solo alternativo.
            out.append(f"{s.name}: {s.pin} → EXTI{s.pin[2:]} (Rising/Falling)")
        else:
            out.append(f"{s.name}: {s.pin} → {c.periph}")
    return out
