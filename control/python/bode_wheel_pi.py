"""Bode del lazo abierto L = C·G de cada rueda (modelo ARX identificado + PI SIMC).

Uso:  python control/python/bode_wheel_pi.py <escalon/todas.csv> <prbs/todas.csv>
      (los CSV de Documents/Beatrix/identificacion/<prueba>/todas.csv)

Ajusta un ARX(3,3), d = 1, T = 10 ms por rueda con ambas pruebas, simula un escalón en lazo
cerrado y guarda control/figures/bode_wheel_pi.png. El PI corre a 20 Hz: se modela con
medio periodo de retardo (25 ms).
"""
import csv, sys, pathlib
import numpy as np
from scipy import signal
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

T, TS = 0.01, 0.05
GAINS = {"l": (0.5806, 1.7822, "#d4a070", "Left wheel"),
         "r": (0.5309, 1.6930, "#7da8e0", "Right wheel")}


def reps(path):
    rows = list(csv.DictReader(open(path)))
    return [[r for r in rows if r["rep"] == k] for k in sorted({r["rep"] for r in rows})]


def arx(U, Y, na=3, nb=3, d=1):
    X, t = [], []
    for u, y in zip(U, Y):
        for n in range(max(na, d + nb - 1), len(y)):
            X.append([-y[n - i] for i in range(1, na + 1)] + [u[n - d - j] for j in range(nb)])
            t.append(y[n])
    th = np.linalg.lstsq(np.array(X), np.array(t), rcond=None)[0]
    return np.r_[np.zeros(d), th[na:]], np.r_[1, th[:na]]


def step_cl(b, a, kp, ki, ref=200.0, tend=5.0, sat=100.0):
    n = int(tend / T); y = np.zeros(n); zi = np.zeros(len(a) - 1); integ = uc = 0.0
    for k in range(n):
        if k % int(TS / T) == 0:
            e = ref - (y[k - 1] if k else 0.0)
            nxt = integ + ki * e * TS; u = kp * e + nxt
            if -sat <= u <= sat or (u > sat and e < 0) or (u < -sat and e > 0):
                integ = nxt
            uc = float(np.clip(kp * e + integ, -sat, sat))
        yk, zi = signal.lfilter(b, a, [uc], zi=zi); y[k] = yk[0]
    out = np.where(abs(y - ref) > 0.02 * ref)[0]
    return (max(0, (y.max() - ref) / ref * 100), (np.argmax(y >= 0.9 * ref) - np.argmax(y >= 0.1 * ref)) * T,
            (out[-1] + 1) * T if len(out) else 0.0)


def main(files):
    w = np.logspace(-1, np.log10(250), 3000); z = np.exp(1j * w * T)
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(13.2, 7.15), dpi=150, sharex=True)
    for s, (kp, ki, c, lab) in GAINS.items():
        U, Y = [], []
        for f in files:
            for rep in reps(f):
                u = np.array([float(r[f"pwm_{s}_pct"]) for r in rep])
                y = np.array([float(r[f"vel_{s}_mm_s"]) for r in rep])
                U.append(u - u[0]); Y.append(y - y[0])
        b, a = arx(U, Y)
        G = np.polyval(b[::-1], 1 / z) / np.polyval(a[::-1], 1 / z)
        L = (kp + ki / (1j * w)) * G * np.exp(-1j * w * TS / 2)
        mag, ph = 20 * np.log10(abs(L)), np.degrees(np.unwrap(np.angle(L)))
        i = np.argmin(abs(mag))
        Mp, tr, ts = step_cl(b, a, kp, ki)
        print(f"{lab}: K={b.sum()/a.sum():.2f} mm/s/%  wc={w[i]:.1f} rad/s  PM={180+ph[i]:.0f} deg  "
              f"step 200 mm/s: Mp={Mp:.1f}% tr={tr:.2f}s ts={ts:.2f}s")
        a1.semilogx(w, mag, color=c, lw=2.4, label=lab); a2.semilogx(w, ph, color=c, lw=2.4)
    a1.axhline(0, color="grey"); a2.axhline(-180, color="grey", ls="--")
    a1.set_ylabel("|L| [dB]"); a2.set_ylabel("∠L [deg]"); a2.set_xlabel("ω [rad/s]"); a1.legend()
    out = pathlib.Path(__file__).resolve().parents[1] / "figures" / "bode_wheel_pi_check.png"
    fig.tight_layout(); fig.savefig(out); print("->", out)


if __name__ == "__main__":
    main(sys.argv[1:] or sys.exit(__doc__))
