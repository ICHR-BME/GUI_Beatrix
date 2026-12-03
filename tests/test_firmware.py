"""Compila el firmware en la PC (gcc) y lo compara con la GUI.

- nav.c contra control_gui/nav.py: mismas entradas -> mismas salidas, paso a paso.
- ctrl_link.c: comandos W,… de la ruta.
Se salta si no hay compilador de C.
"""
import math
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from control_gui import nav as N  # noqa: E402
from control_gui.sim import DemoPlant  # noqa: E402

CC = shutil.which("gcc") or shutil.which("cc")
pytestmark = pytest.mark.skipif(CC is None, reason="sin compilador de C")
FW = ROOT / "firmware" / "stm32"
STUB = ROOT / "tests" / "fw_stub"
STATE_C = {N.FOLLOW: 0, N.TURN: 1, N.SHIFT: 2, N.BESIDE: 3, N.DONE: 4, N.BLOCKED: 5}


def _build(tmp_path, name, sources):
    exe = tmp_path / name
    subprocess.run([CC, "-O2", "-Wall", "-Wextra", "-Werror", f"-I{STUB}", f"-I{FW}", "-o", str(exe),
                    *map(str, sources), "-lm"], check=True, capture_output=True, text=True)
    return exe


def _record(seed, route, v_cruise=0.5, seconds=40.0):
    """Corre el follower de Python en el simulador y guarda lo que vio y lo que respondió."""
    plant = DemoPlant()
    plant.command(f"SIM,TRACK,{seed}")
    wp = N.resample(route)
    g = plant.geom
    params = N.NavParams(v_cruise=v_cruise)
    f = N.PathFollower(wp, g.v_max, g.w_max, params)
    x0, y0, th0 = plant.px, plant.py, plant.pth
    plant.command("M,1")
    rows, dt = [], 0.02
    for _ in range(int(seconds / dt)):
        c, s = math.cos(-th0), math.sin(-th0)
        x = c * (plant.px - x0) - s * (plant.py - y0)
        y = s * (plant.px - x0) + c * (plant.py - y0)
        th = plant.pth - th0
        d = plant.distances()
        v, w = f.step(x, y, th, d, dt)
        rows.append(((x, y, th, *d, dt), (v, w, STATE_C[f.state], f.idx)))
        if f.state in (N.DONE, N.BLOCKED):
            break
        plant.command(f"D,{v:.4f},{w:.4f}")
        for _ in range(4):
            plant.step(dt / 4)
    return wp, g, params, rows


@pytest.mark.parametrize("seed,route", [
    (1, [(0, 0), (3.0, 0), (3.0, -1.6)]),
    (4, [(0, 0), (3.2, 0)]),
    (14, [(0, 0), (2.75, 0)]),
    (6, [(0, 0), (1.2, 0), (1.2, -1.2), (2.6, -1.2), (2.6, -2.0)]),
])
def test_nav_c_matches_python(tmp_path, seed, route):
    exe = _build(tmp_path, "nav_main", [STUB / "nav_main.c", FW / "nav.c"])
    wp, g, p, rows = _record(seed, route)
    assert any(r[1][2] == STATE_C[N.TURN] for r in rows) or seed == 4  # casi todas esquivan algo
    inp = [f"{len(wp)} {p.v_cruise} {p.d_stop} {p.d_slow} {g.v_max} {g.w_max}"]
    inp += [f"{x:.6f} {y:.6f}" for x, y in wp]
    inp += [" ".join(f"{v:.6f}" for v in r[0]) for r in rows]
    out = subprocess.run([str(exe)], input="\n".join(inp) + "\n", capture_output=True, text=True,
                         check=True).stdout.split("\n")
    out = [o.split() for o in out if o.strip()]
    assert len(out) == len(rows)
    bad = 0
    for (_, (v, w, st, idx)), o in zip(rows, out):
        vc, wc, sc, ic = float(o[0]), float(o[1]), int(o[2]), int(o[3])
        # idx ±1: con el robot justo a medio camino entre dos puntos, float32 y float64 desempatan distinto
        if sc != st or abs(ic - idx) > 1 or abs(vc - v) > 2e-3 or abs(wc - w) > 2e-3:
            bad += 1
    # float32 vs float64: se tolera alguna diferencia justo en un umbral, nada más
    assert bad <= max(2, len(rows) // 200), f"{bad} de {len(rows)} pasos distintos"


def test_ctrl_link_path_commands(tmp_path):
    exe = _build(tmp_path, "link_main", [STUB / "link_main.c"])
    script = "\n".join([
        "W,C", "W,A,0,0", "W,A,500,-250", "#path", "W,R,0.4", "#start", "#start", "#status",
        "S", "#abort", "W,R,2", "#start", "#end", "#end", "W,C", "W,R", "?",
    ]) + "\n"
    out = subprocess.run([str(exe)], input=script, capture_output=True, text=True, check=True).stdout
    lines = out.strip().splitlines()
    assert lines[:4] == ["OK ruta borrada", "n=2 last=0.5,-0.25 run=0", "OK ruta 2", "start=1 v=0.4"]
    assert "start=0 v=-1" in lines and "WS,12,2" in lines
    assert lines[lines.index("WS,12,2") + 1] == "WE,0" and "abort=1" in lines
    assert "start=1 v=1" in lines                       # v se limita a 1
    assert lines.count("WE,1") == 1                     # el segundo PathEnd no repite
    assert "ERR ruta vacia" in lines
    assert any(l.startswith("INFO,beatrix fw=2.2") for l in lines)


def test_heading_fusion(tmp_path):
    """heading.c: bias aprendido quieto, brújula corrige deriva, ignora campo deformado, calibra."""
    exe = _build(tmp_path, "heading_main", [STUB / "heading_main.c", FW / "heading.c"])
    out = subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout
    r = {k: float(v) for k, v in (ln.split() for ln in out.strip().splitlines())}
    assert abs(r["still_drift"]) < 1.0 and abs(r["still_bias"] - 1.0) < 0.05
    assert abs(r["err_gyro"]) > 20            # solo giroscopio con 3 % de error y bias: deriva
    assert abs(r["err_mag"]) < 2.0            # con brújula vuelve a la verdad
    assert r["disturbed_used"] == 0 and r["disturbed_yaw"] == 0
    assert r["cal_ok"] == 1 and r["cal_axes"] == 1 and r["cal_dir"] == -1
    assert abs(r["cal_ox"] - 300) < 20 and abs(r["cal_oy"] - 120) < 20
    assert abs(r["cal_rx"] - 1800) < 30 and abs(r["cal_ry"] - 1650) < 30
    assert r["cal_turns"] > 1.5
    assert r["half_ok"] == 0                  # media vuelta no alcanza


def _ident_exe(tmp_path):
    return _build(tmp_path, "ident_main", [STUB / "ident_main.c", FW / "ident.c"])


def test_ident_generator_matches_python(tmp_path):
    """El generador de la STM32 y el de la GUI dan exactamente la misma entrada."""
    from control_gui import ident as I
    exe = _ident_exe(tmp_path)
    cases = [
        I.IdentConfig(type=I.STEP, u0=0, x=55.5, pre_ms=500, hold_ms=2000, post_ms=700),
        I.IdentConfig(type=I.PRBS, u0=40, lo=30, hi=70, pre_ms=300, bit_ms=50, order=7, periods=2,
                      binary=False, seed=12345, post_ms=200),
        I.IdentConfig(type=I.PRBS, u0=0, lo=-20, hi=60, pre_ms=0, bit_ms=30, order=9, periods=1,
                      binary=True, seed=99, post_ms=0),
    ]
    for c in cases:
        args = [str(exe), "gen", str(c.type), f"{c.u0:g}", f"{c.x:g}", f"{c.lo:g}", f"{c.hi:g}",
                str(c.pre_ms), str(c.hold_ms), str(c.post_ms), str(c.bit_ms), str(c.order),
                str(c.periods), "1" if c.binary else "0", str(c.seed)]
        out = subprocess.run(args, capture_output=True, text=True, check=True).stdout.split()
        fw = [float(x) for x in out]
        py = I.generate(c)
        assert len(fw) == len(py) == c.total_ms() // 10
        assert max(abs(a - b) for a, b in zip(fw, py)) < 1e-4
        # misma semilla → misma secuencia siempre
        assert (I.generate(c) == py).all()


def test_ident_prbs_maximal_length():
    from control_gui import ident as I
    for order in range(5, 11):
        s, seen = 1, set()
        for _ in range((1 << order) - 1):
            seen.add(s)
            s, _ = I._lfsr_step(s, order)
        assert s == 1 and len(seen) == (1 << order) - 1     # recorre todos los estados


def test_ident_encode_roundtrip(tmp_path):
    from control_gui import ident as I
    exe = _ident_exe(tmp_path)
    out = subprocess.run([str(exe), "enc"], capture_output=True, text=True, check=True).stdout.split()
    l = [k * k - 3 * k for k in range(25)]
    r = [-7 * k + (k % 5) * 40 for k in range(25)]
    s, cs = I.encode(l, r)
    assert out[0] == s and int(out[1], 16) == cs
    d = I.decode(s)
    assert [a for a, _ in d] == [l[0]] + [l[k] - l[k - 1] for k in range(1, 25)]
