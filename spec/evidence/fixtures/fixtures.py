#!/usr/bin/env python3
"""Arithmetic behind spec/target-spec.md. Standard library only; no simulation.

Run from the repository root:  python3 spec/evidence/fixtures/fixtures.py
The committed fixtures.txt is its output.

Everything here is a lossless/linear estimate (ideal transconductor, equal
load legs C1 = C2 = 2*C_L), not a result on any circuit.
"""
from math import log, pi, sqrt

F_MARK = 24e6
# name: (R_m ohm, C0 F, C_m F, rated C_L F)
FIXTURES = {
    "N": (20.0, 1.2e-12, 3.4e-15, 10e-12),
    "H": (60.0, 5.0e-12, 3.4e-15, 12e-12),
    "S": (20.0, 3.0e-12, 10.0e-15, 8e-12),
}
ESR_MAX = 60.0


def motional(f_mark, c0, cm, cl):
    fs = f_mark / sqrt(1 + cm / (c0 + cl))
    lm = 1 / ((2 * pi * fs) ** 2 * cm)
    return fs, lm


def r_neg(gm, f, c0, cl):
    """Negative resistance of an ideal Pierce stage at the motional plane."""
    w, c = 2 * pi * f, 2 * cl
    return gm * c * c / ((gm * c0) ** 2 + w * w * (2 * c0 * c + c * c) ** 2)


def gm_for(target, f, c0, cl):
    """Smallest gm giving r_neg == target, or None if unreachable."""
    w, c = 2 * pi * f, 2 * cl
    a, b, k = target * c0 * c0, -c * c, target * w * w * (2 * c0 * c + c * c) ** 2
    disc = b * b - 4 * a * k
    return None if disc < 0 else (-b - sqrt(disc)) / (2 * a)


def r_neg_max(f, c0, cl):
    return 1 / (2 * 2 * pi * f * c0 * (1 + c0 / cl))


print("== fixtures at 24 MHz marked (loaded) frequency")
for name, (rm, c0, cm, cl) in FIXTURES.items():
    fs, lm = motional(F_MARK, c0, cm, cl)
    # recompute the loaded frequency from the rounded component values
    lr, fsr = round(lm * 1e3, 5) * 1e-3, None
    fsr = 1 / (2 * pi * sqrt(lr * cm))
    fl = fsr * sqrt(1 + cm / (c0 + cl))
    q = 2 * pi * fs * lm / rm
    pull = cm / (2 * (c0 + cl) ** 2) * 1e6 * 1e-12
    print(f"{name}: f_s={fs/1e6:.6f} MHz  L_m={lm*1e3:.5f} mH  Q={q:.0f}  "
          f"f_L from rounded values={fl:.2f} Hz  dF/F={-pull:.1f} ppm/pF  "
          f"C0/Cm={c0/cm:.0f}")

print("== gm (mA/V) for R_neg = 3x and 5x of 60 ohm, and max R_neg (ohm)")
for name in ("N", "H"):
    _, c0, _, cl = FIXTURES[name]
    for f in (16e6, 24e6, 32e6, 48e6):
        g3, g5 = (gm_for(k * ESR_MAX, f, c0, cl) for k in (3, 5))
        fmt = lambda g: "unreachable" if g is None else f"{g*1e3:.2f}"
        print(f"{name} {f/1e6:.0f} MHz: gm3={fmt(g3)}  gm5={fmt(g5)}  "
              f"R_neg_max={r_neg_max(f, c0, cl):.0f}")

_, c0h, _, clh = FIXTURES["H"]
gm_h = gm_for(3 * ESR_MAX, F_MARK, c0h, clh)
_, c0n, _, cln = FIXTURES["N"]
print(f"== N at the gm that just meets the H margin floor: "
      f"R_neg={r_neg(gm_h, F_MARK, c0n, cln):.0f} ohm")

print("== START: R_neg on N needed to reach 90% of a settled differential swing")
print("   within 2 ms from a 0.5 nA seed (constant growth rate, no compression)")
rm, c0, cm, cl = FIXTURES["N"]
_, lm = motional(F_MARK, c0, cm, cl)
w = 2 * pi * F_MARK
for vpp in (0.3, 1.0, 2.0):
    i_pk = w * (c0 + cl) * vpp / 2
    efolds = log(0.9 * i_pk / 0.5e-9)
    print(f"   {vpp} Vpp: I_m={i_pk*1e3:.3f} mA pk, {efolds:.1f} e-folds, "
          f"R_neg >= {rm + 2*lm*efolds/2e-3:.0f} ohm, "
          f"drive={(i_pk**2/2)*rm*1e6:.1f} uW")

print("== DRIVE: differential swing (Vpp) at the 100 uW ceiling")
for name, (rm, c0, cm, cl) in FIXTURES.items():
    i_pk = sqrt(2 * 100e-6 / rm)
    print(f"   {name}: {2*i_pk/(w*(c0+cl)):.2f} Vpp")
print("== DRIVE: H with the pins swinging rail to rail in antiphase (sine, motional current)")
for vdd in (1.98, 3.63):
    # pins in antiphase, rail to rail: V_diff,pk = vdd; motional branch current
    _, c0, _, cl = FIXTURES["H"]
    i_pk = w * (c0 + cl) * vdd
    print(f"   VDD={vdd} V: I_m={i_pk/sqrt(2)*1e3:.2f} mA rms, "
          f"{(i_pk**2/2)*60*1e6:.0f} uW")

print("== output-load dynamic current, C*V*f, 50 fF, 1.8 V, 24 MHz")
print(f"   {50e-15*1.8*F_MARK*1e6:.1f} uA")
