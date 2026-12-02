import math
import os
import sys
import threading
import time

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from control_gui.analysis import DataBuffer, last_step_metrics  # noqa: E402
from control_gui.link import SerialLink  # noqa: E402
from control_gui.protocol import cmd_drive, cmd_reference, parse_line  # noqa: E402


def test_csv_3():
    s = parse_line("1.0,0.5,2\r\n")
    assert (s.r, s.y, s.u, s.t) == (1.0, 0.5, 2.0, None)


def test_csv_4_ms_and_s():
    assert parse_line("1500,1,0.5,2").t == 1.5
    assert parse_line("1.5,1,0.5,2").t == 1.5
    assert parse_line("1500,1,0.5,2", "s").t == 1500


def test_separators_and_prefix():
    s = parse_line("$ 1 ; 2\t3")
    assert (s.r, s.y, s.u) == (1, 2, 3)


def test_key_value():
    s = parse_line("y=0.8 u:-2 ref=1 ms=250")
    assert (s.r, s.y, s.u, s.t) == (1, 0.8, -2, 0.25)


def test_nan_allowed():
    s = parse_line("nan,0.5,0")
    assert math.isnan(s.r) and s.y == 0.5


def test_rejects_text():
    for line in ["", "OK ref=", "Hola mundo", "R,1.5", "1,2", "1,2,3,4,5", "1,inf,2"]:
        assert parse_line(line) is None, line


def test_commands():
    assert cmd_reference(2.5) == "R,2.5\n"
    assert cmd_reference(0) == "R,0\n"
    assert cmd_drive(2, -0.25) == "D,1,-0.25\n"


def test_buffer_roll():
    b = DataBuffer(capacity=10)
    for k in range(5):
        a = np.arange(k * 4, k * 4 + 4, dtype=float)
        b.extend(a, a, a, a)
    t, *_ = b.view(None)
    assert list(t) == list(range(10, 20))
    t, *_ = b.view(3)
    assert t[0] == 16


def test_step_metrics_first_order():
    dt, tau = 0.001, 0.5
    t = np.arange(0, 4, dt)
    r = np.where(t >= 1, 2.0, 0.0)
    y = np.where(t >= 1, 2.0 * (1 - np.exp(-(t - 1) / tau)), 0.0)
    m = last_step_metrics(t, r, y)
    assert abs(m.rise_time - 2.197 * tau) < 0.01
    assert abs(m.settling_time - 3.912 * tau) < 0.01
    assert m.overshoot_pct < 0.1


@pytest.mark.skipif(sys.platform == "win32", reason="pty solo en Linux/macOS")
def test_serial_link_over_pty():
    import pty

    master, slave = pty.openpty()
    name = os.ttyname(slave)
    link = SerialLink(name, 115200)
    link.start()
    time.sleep(0.3)
    got = []

    def mcu():
        os.write(master, b"booting...\r\n")
        for k in range(50):
            os.write(master, f"{k * 10},1.0,{k / 50:.3f},0.5\r\n".encode())
        time.sleep(0.05)
        got.append(os.read(master, 100))

    th = threading.Thread(target=mcu)
    th.start()
    link.send("R,2\n")
    th.join(2)
    time.sleep(0.2)
    samples, logs = link.drain()
    link.stop()
    assert link.error is None
    assert len(samples) == 50
    assert samples[-1][1].t == 0.49
    assert any(k == "rx" and "booting" in t for k, t in logs)
    assert b"R,2\n" in got[0]
