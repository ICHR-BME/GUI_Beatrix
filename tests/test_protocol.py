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
from control_gui import protocol as P  # noqa: E402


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


# ------------------------------------------------------------ v2
from control_gui import pins as PN  # noqa: E402
from control_gui import routines as R  # noqa: E402
from control_gui.protocol import parse_event, parse_telemetry  # noqa: E402
from control_gui.robot import Odometry, RobotGeometry  # noqa: E402
from control_gui.sim import DemoPlant  # noqa: E402


def test_replies_are_not_samples():
    assert parse_line("OK ref=2") is None
    assert parse_line("ref=2") is None          # una sola variable = mensaje
    assert parse_line("INFO,beatrix fw=2") is None


def test_telemetry_and_events():
    t = parse_telemetry("TEL,1500,10,-20,nan,30.5,400")
    assert t.t == 1.5 and t.enc_r == -20 and math.isnan(t.yaw_deg)
    assert t.dist[1] == 400 and math.isnan(t.dist[3])
    assert parse_telemetry("1,2,3") is None
    assert parse_event("QS,3") == ("qstep", 3)
    assert parse_event("QE") == ("qend",)


def test_compress_merges_and_trims():
    s = [(0, 0, 0), (0.1, 0.5, 0), (0.2, 0.5, 0), (0.3, 0.5, 0.3), (0.32, 0.5, 0), (0.5, 0, 0.5), (1.0, 0, 0), (1.1, 0, 0)]
    segs = R.compress(s)
    assert [(x.v, x.w) for x in segs] == [(0.5, 0), (0, 0.5)]
    assert abs(segs[0].dt - 0.4) < 1e-9 and abs(segs[1].dt - 0.5) < 1e-9


def test_routine_roundtrip_and_options(tmp_path):
    r = R.Routine("Pista 1", [R.Segment(0.5, 0, 1.0), R.Segment(0, 0.5, 0.5)], path=[[0, 0, 0, 0]])
    path = R.save(r, str(tmp_path))
    r2 = R.load(path)
    assert r2.name == "Pista 1" and len(r2.segments) == 2 and r2.path
    rev, _ = R.apply_options(r2.segments, R.PlayOptions(reverse=True))
    assert (rev[0].v, rev[0].w) == (0, -0.5) and rev[1].v == -0.5
    fast, clipped = R.apply_options(r2.segments, R.PlayOptions(speed=2.0, loops=2))
    assert len(fast) == 4 and fast[0].v == 1.0 and fast[0].dt == 0.5 and not clipped
    _, clipped = R.apply_options(r2.segments, R.PlayOptions(speed=3.0))
    assert clipped
    assert "routine_pista_1" in R.export_c(r2)


def test_player_and_preview():
    segs = [R.Segment(1, 0, 1.0), R.Segment(0, 1, 0.5)]
    p = R.Player(segs)
    assert p.at(0.5)[0] == 0 and p.at(1.2)[0] == 1 and p.at(1.6) is None
    xs, ys = R.predict_path([R.Segment(1, 0, 2.0)], v_max=0.5, w_max=3)
    assert abs(xs[-1] - 1.0) < 1e-6 and abs(ys[-1]) < 1e-9


def test_pins_default_and_errors():
    cfg = PN.PinConfig()
    res = PN.validate(cfg)
    assert res["ENC_R_A"].periph.startswith("TIM1") and res["ENC_L_B"].periph.startswith("TIM3")
    assert res["BT_TX"].periph == "USART3" and res["IMU_SCL"].periph == "I2C1"
    # Cableado nuevo: US2 usa PC8; PB6 también conserva TIM4_CH1 como entrada de captura.
    # PC8 también tiene TIM8_CH3; el validador lo reporta, pero el firmware usa EXTI8
    assert PN.summary(res)[0] == 0 and res["US2_ECHO"].periph in ("EXTI8", "TIM8_CH3 input capture")
    assert "US2_ECHO: PC8 → EXTI8" in PN.generate_header(PN.PinConfig())
    assert res["US1_ECHO"].periph == "TIM4_CH1 input capture"       # PB6 conserva la captura disponible
    assert res["US3_ECHO"].periph == "EXTI10"                       # TIM2 ya es del PWM
    assert res["MOT_L_PWM"].periph == "TIM2_CH1 PWM" and res["MOT_R_PWM"].periph == "TIM2_CH2 PWM"
    cfg.get("US2_ECHO").pin = "PA5"                                 # ECHO de 5 V no tolerado
    assert PN.validate(cfg)["US2_ECHO"].level == "err"
    assert cfg.us_position == {"US1": "FR", "US2": "R", "US3": "FL", "US4": "L"}
    cfg.get("IMU_SCL").pin, cfg.get("IMU_SDA").pin = "PB9", "PB8"   # invertidos
    cfg.get("ENC_L_B").pin = "PA8"                                  # duplicado con ENC_R_A
    cfg.get("BT_TX").pin = "PA9"                                    # USART1_TX, pero RX es USART3
    res = PN.validate(cfg)
    assert res["IMU_SCL"].level == "err" and "invertidos" in res["IMU_SCL"].msg
    assert res["ENC_L_B"].level == "err" and res["ENC_R_A"].level == "err"
    assert res["BT_TX"].level == "err"
    assert PN.parse_pin("D10") == "PB6" and PN.parse_pin("d10 · PB6") == "PB6"
    assert "#define US1_ECHO_PIN   GPIO_PIN_6" in PN.generate_header(PN.PinConfig())


def test_odometry_straight_and_turn():
    g = RobotGeometry(wheel_diameter=0.1, track=0.2, track_odo=0.2, ticks_per_rev=1000)
    o = Odometry(g)
    o.update(0, 0, float("nan"), 0)
    n = 1000 / (math.pi * 0.1)          # cuentas para 1 m
    o.update(n, n, float("nan"), 1)
    assert abs(o.x - 1) < 1e-6 and abs(o.y) < 1e-9
    o.update(n - n * 0.1 * math.pi / 2, n + n * 0.1 * math.pi / 2, float("nan"), 2)   # giro 90° en sitio
    assert abs(math.degrees(o.th) - 90) < 1e-6


def test_odometry_effective_track():
    # sin IMU: con la vía efectiva, un giro que patina cuenta lo que de verdad giró
    g = RobotGeometry(wheel_diameter=0.1, track=0.2, track_odo=0.35, ticks_per_rev=1000)
    o = Odometry(g)
    o.update(0, 0, float("nan"), 0)
    k = 1000 / (math.pi * 0.1)
    arc = 0.35 * math.pi / 4                          # 90° con la vía efectiva
    o.update(-arc * k, arc * k, float("nan"), 1)
    assert abs(math.degrees(o.th) - 90) < 1e-6


def test_sim_routine_and_avoid():
    p = DemoPlant()
    for cmd in ["M,1", "Q,C", "Q,A,0.5,0,500", "Q,A,0,0.5,500", "Q,R,1"]:
        p.command(cmd)
    evs = []
    for _ in range(300):
        p.step(0.005)
        evs += p.pop_events()
    assert evs[0] == "QS,0" and "QS,1" in evs and evs[-1] == "QE"
    p = DemoPlant()
    p.command("M,2")
    x0 = p.px
    for _ in range(2000):
        p.step(0.005)
    assert p.px > x0 + 0.5           # avanza en modo evasión
    assert parse_telemetry(p.telemetry_line()) is not None


def test_random_track_is_reproducible_and_safe():
    from control_gui.sim import START_POSE, make_track
    a, b = make_track(123), make_track(123)
    assert a == b and 5 <= len(a) <= 8
    assert make_track(124) != a
    for cx, cy, w, h in a:          # la zona de salida queda libre
        assert math.hypot(cx - START_POSE[0], cy - START_POSE[1]) >= 0.65


def test_sim_routine_waits_for_obstacle():
    p = DemoPlant()
    p.command("SIM,TRACK,5")
    p.px, p.py, p.pth = 1.7, 0.0, 0.0        # mirando a la pared derecha, a ~10 cm
    for cmd in ["M,1", "Q,C", "Q,A,0.5,0,400", "Q,R,1"]:
        p.command(cmd)
    for _ in range(200):
        p.step(0.005)
    assert p.r_run and p.r_idx == 0          # sigue esperando: no avanzó


def test_odometry_ignores_encoder_reset():
    g = RobotGeometry(wheel_diameter=0.1, track=0.2, ticks_per_rev=1000)
    o = Odometry(g)
    n = 1000 / (math.pi * 0.1)
    o.update(5 * n, 5 * n, 30.0, 0)      # primera muestra = referencia
    o.update(5 * n + 100, 5 * n + 100, 30.0, 0.1)
    x = o.x
    o.update(0, 0, 0.0, 0.2)             # la STM32 puso todo en cero
    assert o.x == x and abs(o.th) < 1e-9
    o.update(100, 100, 0.0, 0.3)
    assert o.x > x


def test_path_protocol_and_events():
    assert P.cmd_path_clear() == "W,C\n"
    assert P.cmd_path_add(0.5, -0.25) == "W,A,500,-250\n"
    assert P.cmd_path_run(0.4).startswith("W,R,0.4")
    assert P.cmd_path_abort() == "W,X\n"
    assert P.parse_event("WS,12,2") == ("wstep", 12, 2)
    assert P.parse_event("WE,1") == ("wend", 1)
    assert P.parse_event("WE,0") == ("wend", 0)
    assert P.parse_line("WS,12,2") is None


def test_nav_resample_and_follow_straight():
    from control_gui import nav as N
    wp = N.resample([(0, 0), (1.0, 0)], 0.05)
    assert len(wp) == 21 and wp[-1] == (1.0, 0)
    f = N.PathFollower(wp, 0.76, 7.7)
    x = y = th = 0.0
    for _ in range(400):                       # robot ideal, sin obstáculos
        v, w = f.step(x, y, th, [400, 400, 400, 400], 0.02)
        th += w * 7.7 * 0.02
        x += v * 0.76 * 0.02 * math.cos(th)
        y += v * 0.76 * 0.02 * math.sin(th)
        if f.state == N.DONE:
            break
    assert f.state == N.DONE and f.avoids == 0 and abs(y) < 0.02


def test_sim_follows_route_onboard_around_obstacle():
    from control_gui import nav as N
    p = DemoPlant()
    p.command("SIM,TRACK,14")
    p.command("M,1")
    p.command("W,C")
    for x, y in N.resample([(0, 0), (2.75, 0)]):
        assert p.command(f"W,A,{int(x * 1000)},{int(y * 1000)}") is None
    assert p.command("W,R,0.5").startswith("OK ruta")
    evs = []
    for _ in range(int(40 / 0.01)):
        p.step(0.01)
        evs += p.pop_events()
        if p.nav is None:
            break
    assert any(e.startswith("WS,") and e.endswith(",1") for e in evs)   # tuvo que esquivar
    assert "WE,1" in evs


def test_pins_v1_file_migrates_to_current_wiring():
    old = {"format": "beatrix-pins", "version": 1,
           "signals": {"US1_TRIG": "PB3", "US1_ECHO": "PB6", "BT_TX": "PC6", "BT_RX": "PC7",
                       "US2_TRIG": "", "MOT_L_PWM": "PA0"},
           "us_position": {"US1": "FL", "US2": "FR", "US3": "L", "US4": "R"}}
    cfg = PN.PinConfig.from_json(old)
    assert cfg.get("US1_ECHO").pin == "PB6" and cfg.get("BT_TX").pin == "PC10"
    assert cfg.get("US2_TRIG").pin == "PC7"         # en v1 estaba pendiente: toma el cableado nuevo
    assert cfg.get("MOT_L_PWM").pin == "PA0"        # cambios propios se conservan
    v2 = {"format": "beatrix-pins", "version": 2, "signals": {"MOT_R_PWM": "", "US1_ECHO": "PB5"}}
    v2cfg = PN.PinConfig.from_json(v2)
    assert v2cfg.get("MOT_R_PWM").pin == "PA1" and v2cfg.get("US1_ECHO").pin == "PB6"
    assert cfg.us_position["US1"] == "FR"
    again = PN.PinConfig.from_json(cfg.to_json())
    assert again.to_json() == cfg.to_json()


def test_radar_view_draws_without_errors():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from control_gui.robot import RobotGeometry
    from control_gui.ui_radar import RadarView
    rv = RadarView(RobotGeometry())
    rv.add_echoes([40.0, float("nan"), 15.0, 350.0], (0.0, 0.0, 0.0))   # > 3 m no deja eco
    rv.update_view([40.0, float("nan"), 15.0, 300.0], 25, 50, (0.1, 0.0, 0.2))
    rv.update_view([float("nan")] * 4, 25, 50, None)          # sin telemetría
    assert len(rv.echoes) == 10                                # 2 sensores con eco válido x 5 puntos
    assert rv.labels[1].textItem.toPlainText() == "sin eco"
    rv.clear_echoes()
    assert not rv.echoes
    app.processEvents()


def test_port_list_macos_and_windows():
    from unittest import mock
    from control_gui import link

    class P:
        def __init__(self, dev, desc="n/a", hwid="n/a"):
            self.device, self.description, self.hwid = dev, desc, hwid

    ports = [P("/dev/cu.Bluetooth-Incoming-Port"), P("/dev/tty.Bluetooth-Incoming-Port"),
             P("/dev/tty.HC-05"), P("/dev/cu.HC-05"), P("/dev/cu.debug-console"),
             P("/dev/tty.usbmodem1103", "STM32 STLink", "USB VID:PID=0483:374B"),
             P("/dev/cu.usbmodem1103", "STM32 STLink", "USB VID:PID=0483:374B"),
             P("COM8", "Serial BT", "BTHENUM\\{00001101}\\7&1&000000000000_0"),
             P("COM7", "Serial BT", "BTHENUM\\{00001101}\\7&1&98D331F5A1B2_C")]
    with mock.patch.object(link.list_ports, "comports", return_value=ports):
        out = link.list_serial_ports()
    devs = [p.device for p in out]
    assert devs[0] == "COM7"                       # Windows: el COM saliente primero
    assert "/dev/cu.HC-05" in devs and "/dev/tty.HC-05" not in devs
    assert not any("Incoming" in d or "debug-console" in d for d in devs)
    usb = [p for p in out if p.device == "/dev/cu.usbmodem1103"][0]
    assert usb.label.startswith("[USB] usbmodem1103")
    assert "ocupado" in link.friendly_open_error("/dev/cu.HC-05", OSError(16, "Resource busy"))


def test_mag_lines_and_compass_card():
    ev = P.parse_event("MAG,-12.5,0.98,1,0.123,1.5")
    assert ev[0] == "mag" and ev[1] == -12.5 and ev[3] == 1 and abs(ev[4] - 0.123) < 1e-9
    ev = P.parse_event("MAG,nan,nan,0,0.010,0.4")
    assert ev[0] == "mag" and math.isnan(ev[1]) and ev[3] == 0
    ok = P.parse_event("MAGCAL,1,300.1,120.4,1799.8,1649.6,1,-1,1.98")
    assert ok[0] == "magcal" and ok[1] is True and ok[2]["mag_dir"] == -1 and ok[2]["mag_rx"] == 1799.8
    bad = P.parse_event("MAGCAL,0,falta girar: da al menos una vuelta completa")
    assert bad[1] is False and "vuelta" in bad[2]
    from control_gui.storage import DEFAULT_PARAMS
    names = [p[0] for p in DEFAULT_PARAMS]
    assert len(names) <= 48 and all(len(n) <= 11 for n in names)   # caben en ctrl_link
    assert {"mag_k", "mag_rx", "cpr_l", "wheel_mm"} <= set(names)


def test_ident_demo_roundtrip_and_csv(tmp_path):
    """Demo: corre una APRBS, descarga (con bloques perdidos), arma el CSV y repite igual."""
    from control_gui import ident as I
    from control_gui.sim import DemoPlant
    cfg = I.IdentConfig(type=I.PRBS, u0=0, lo=30, hi=70, pre_ms=200, bit_ms=50, order=6, periods=1,
                        seed=777, post_ms=200)
    assert cfg.check() is None and cfg.command().startswith("I,S,2,0,30,70,200,50,6,1,0,777,200,1")
    outs = []
    for _rep in range(2):
        p = DemoPlant()
        assert p.command(cfg.command()).startswith("IDS,")
        for _ in range(int(cfg.total_ms() / 5) + 10):
            p.step(0.005)
        assert p.pop_events() == [f"IDF,{cfg.total_ms() // 10},0"]
        p.command("I,D")
        d = I.Download()
        for line in p.pop_events():
            ev = P.parse_event(line)
            assert ev[0] == "ident"
            assert d.feed(ev[1], ev[2])
        for b in d.missing():                      # el demo pierde bloques a propósito
            p.command(f"I,D,{b}")
            for line in p.pop_events():
                ev = P.parse_event(line)
                d.feed(ev[1], ev[2])
        assert d.complete() and d.n == cfg.total_ms() // 10
        rows = I.to_rows(1, d, I.mm_per_tick(493.87, 102), I.mm_per_tick(493.69, 102))
        outs.append([r[2] for r in rows])
        assert rows[-1][4] > 0 and abs(rows[50][8] - (rows[50][6] + rows[50][7]) / 2) < 0.02
        I.write_csv(tmp_path / "r.csv", rows)
        assert (tmp_path / "r.csv").read_text().splitlines()[0] == ",".join(I.HEADER)
    assert outs[0] == outs[1]                       # misma entrada en cada repetición
    bad = P.parse_event("IDX,prueba muy larga para la RAM")
    assert bad == ("ident", "IDX", ["prueba muy larga para la RAM"])
    assert I.IdentConfig(type=I.STEP, hold_ms=60000).check() is not None   # no cabe en RAM


def test_map_route_from_coordinates_and_legs():
    import math
    from control_gui import maproute as MR
    from control_gui import nav as N
    lat0, lon0 = 25.6509239, -100.2889544
    k = math.pi / 180 * MR.EARTH_R
    north10 = (lat0 + 10 / k, lon0)
    east5 = (lat0 + 10 / k, lon0 + 5 / (k * math.cos(math.radians(lat0))))
    mr = MR.from_coordinates([(lat0, lon0), north10, east5], heading_deg=0.0)   # mirando al norte
    assert abs(mr.points[1][0] - 10) < 0.01 and abs(mr.points[1][1]) < 0.01      # 10 m adelante
    assert abs(mr.points[2][0] - 10) < 0.01 and abs(mr.points[2][1] + 5) < 0.01  # este = derecha
    assert abs(mr.legs[1][1] + 90) < 0.5                                          # gira 90° a la derecha
    mr2 = MR.from_coordinates([(lat0, lon0), east5], heading_deg=None, close_loop=True)
    assert abs(mr2.points[1][1]) < 1e-6 and abs(mr2.legs[1][1]) > 179            # mirando al punto, regresa
    sq = MR.from_legs([(4, 90), (4, 90), (4, 90), (4, 0)])
    assert abs(sq.points[-1][0]) < 1e-9 and abs(sq.points[-1][1]) < 1e-9 and abs(sq.length() - 16) < 1e-9
    r = MR.to_routine("pista", sq, 0.7, 3.8)
    pts = N.path_from_pose_log(r.path)
    assert abs(pts[10][0] - 1.0) < 1e-6 and len(r.path) == 161                  # cada 10 cm
    assert any(abs(s.w) > 0 for s in r.segments) and "16.0 m" in r.notes
    import pytest
    with pytest.raises(ValueError):
        MR.from_coordinates([(250.0, 3.0), (1.0, 2.0)])
    with pytest.raises(ValueError):
        MR.parse_lines("hola")


def test_follower_turns_with_phantom_side_reading():
    """Un lateral que ve al propio robot (7 cm) no debe impedir los giros de la ruta."""
    import math
    from control_gui import nav as N
    route = N.resample([(0.0, 0.0), (3.0, 0.0), (3.0, -3.0)], 0.05)

    def run(side_min):
        f = N.PathFollower(route, 0.7, 3.8, N.NavParams(v_cruise=0.5, side_min=side_min))
        x = y = th = 0.0
        for _ in range(3000):
            v, w = f.step(x, y, th, [math.inf, math.inf, math.inf, 7.0], 0.02)
            if f.state in (N.DONE, N.BLOCKED):
                break
            x += v * 0.7 * math.cos(th) * 0.02
            y += v * 0.7 * math.sin(th) * 0.02
            th += w * 3.8 * 0.02
        return x, y
    x, y = run(15.0)
    assert abs(x - 3.0) < 0.3 and y < -2.5          # dobló a la derecha y llegó
    x0, y0 = run(0.0)                               # sin el filtro (comportamiento anterior)
    assert y0 > -0.5                                # se seguía derecho


def test_map_route_detected_and_not_recorded():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from control_gui import maproute as MR
    from control_gui.ui_routines import is_map_route
    mr = MR.from_legs([(3.0, 0.0), (2.0, -90.0)])
    r = MR.to_routine("pista", mr, 0.7, 3.8)
    assert is_map_route(r)
    rec = R.Routine(name="grabada", path=[[0, 0, 0, 0], [0.1, 0.05, 0, 0.01]], encoders=[[0, 0, 0]])
    assert not is_map_route(rec)
    assert not is_map_route(R.Routine(name="vacía"))


def test_route_copy_roundtrip_legs():
    import json
    from control_gui import maproute as MR
    from control_gui import nav as N
    mr = MR.from_legs([(0, 30), (5, -90), (3.5, 45), (2, 0)])
    r = MR.to_routine("pista", mr, 0.7, 3.8)
    pts = N.path_from_pose_log(r.path)
    again = MR.from_legs(MR.parse_lines(MR.legs_text(MR.simplify(pts, 0.05))))
    assert len(again.legs) == len(mr.legs)
    for (d1, t1), (d2, t2) in zip(mr.legs, again.legs):
        assert abs(d1 - d2) < 0.02 and abs(t1 - t2) < 0.5
    r.source = {"mode": 1, "text": "5, 90\n"}
    assert R.Routine.from_json(json.loads(json.dumps(r.to_json()))).source == r.source


def test_pi_gains_migrate_from_counts_to_percent():
    from control_gui import storage as S
    old = [["kp_l", 0.2659, "PI rueda izquierda: Kp (PWM por mm/s)"], ["ki_l", 1.4436, "PI rueda izquierda: Ki"],
           ["kp_r", 0.9990, "PI rueda derecha: Kp"], ["ki_r", 1.4402, "PI rueda derecha: Ki"]]
    got = {p[0]: p[1] for p in S.migrate_params(old)}
    assert got["kp_l"] == 0.5806 and got["ki_l"] == 1.7822 and got["ki_r"] == 1.6930
    assert abs(got["kp_r"] - 0.1) < 1e-4          # valor propio: misma ganancia efectiva
    again = {p[0]: p[1] for p in S.migrate_params(S.migrate_params(old))}
    assert again == got                             # no se convierte dos veces


def test_loop_line_and_views():
    import numpy as np
    from control_gui.analysis import project_loop
    s = P.parse_loop("C,12345,300,310,290,305,45,47,-12,-20")
    assert s is not None and s.t == 12.345 and s.r_l == 300 and s.u_r == 47 and s.g_ref == -20
    assert P.parse_loop("C,1,2,3") is None and P.parse_loop("TEL,1,2,3,4,5,6,7,8") is None
    rows = np.array([[300, 310, 290, 305, 45, 47, -12, -20]], dtype=float)
    r, y, u = project_loop(rows, 0)
    assert (r[0], y[0], u[0]) == (305, 297.5, 46)
    assert project_loop(rows, 1)[1][0] == 290 and project_loop(rows, 2)[2][0] == 47
    r, y, u = project_loop(rows, 3)
    assert (r[0], y[0], u[0]) == (-20, -12, 1)


def test_double_lane_change_route():
    import math
    from control_gui import lanechange as LC
    from control_gui import routines as R
    p = LC.DLCParams()
    pts = LC.points(p)
    assert pts[0] == (0.0, 0.0) and abs(pts[-1][0] - p.total()) < 1e-9 and abs(pts[-1][1]) < 1e-9
    assert abs(max(y for _, y in pts) - p.offset) < 1e-6          # izquierda primero
    mid = [y for x, y in pts if p.entry + p.change + 0.1 < x < p.entry + p.change + p.lane - 0.1]
    assert mid and all(abs(y - p.offset) < 1e-9 for y in mid)
    right = LC.points(LC.DLCParams(left_first=False))
    assert min(y for _, y in right) < -0.3
    assert abs(LC.max_curvature(p) - 0.175 * (math.pi / 2.5) ** 2) < 1e-9
    r = LC.to_routine("dlc", p, 0.7, 3.8)
    assert r.source["mode"] == "dlc" and r.path[-1][1] == round(p.total(), 4)
    xs, ys = R.predict_path(r.segments, 0.7, 3.8)          # por tiempo: termina cerca del final
    assert abs(xs[-1] - p.total()) < 0.3 and abs(ys[-1]) < 0.15
    assert LC.check(LC.DLCParams(change=0.8, back=0.8, offset=1.0), 0.5, 3.8, 0.7)
    assert LC.DLCParams.from_dict(r.source) == p


def test_onboard_route_full_lap_and_checksum():
    import math
    from control_gui import nav as N
    # una vuelta rectangular de ~140 m: esquinas exactas y cabe en la STM32
    corners = [(0, 0), (40, 0), (40, 30), (0, 30), (0, 0)]
    dense = N.resample(corners, 0.05)
    wp, step = N.onboard_points(dense)
    assert len(wp) <= N.MAX_ONBOARD_POINTS and step <= 0.26
    for c in corners:
        assert min(math.hypot(x - c[0], y - c[1]) for x, y in wp) < 0.03
    gaps = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(wp, wp[1:])]
    assert max(gaps) <= step + 1e-6
    short, st = N.onboard_points([(0, 0), (1.08, 0)])
    assert st == 0.05 and abs(short[-1][0] - 1.08) < 1e-9
    assert P.path_checksum([(0.1, 0.2), (-0.05, 0.0)]) == 100 + 600 - 50
    assert P.cmd_path_run(0.5, 2, 650) == "W,R,0.5,2,650\n"
    assert P.parse_event("ERR ruta incompleta 597/600") == ("wincomplete", 597, 600)
