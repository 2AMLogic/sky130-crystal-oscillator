"""Periodic orbit of a crystal oscillator, solved independently of start-up.

BLOCK-SPECIFIC. Pure functions over sample lists.

**Method.** The series branch (``R_m``, ``L_m``, ``C_m``) is replaced by a
current source ``I*sin(2*pi*f*t)`` from XIN to XOUT; ``C_0`` and everything
else stay. The circuit then has no high-Q element, settles in microseconds,
and its fundamental voltage ``V1`` across the removed branch is measured. The
pair ``(I, f)`` is a periodic orbit of the whole oscillator when

    V1 / I  =  R_m + j*(2*pi*f*L_m - 1/(2*pi*f*C_m))

(harmonic balance with the fundamental only in the crystal current; the
harmonics of the branch current are bounded by :func:`harmonic_fraction`).
``L_m`` and ``C_m`` enter only through this algebra, so no integration error
of the simulator multiplies the crystal's Q: the step only affects the port
impedance, which the frequency is very insensitive to.

The orbit is the amplitude-stable one when the port's negative resistance
falls with current (``dR/dI < 0``). That it is the orbit *reached after
enable* is not shown here: a real-Q transient has to arrive at it.
"""

from __future__ import annotations

import cmath
import math
from bisect import bisect_left, bisect_right

TAU = 2.0 * math.pi


def window(t: list[float], y: list[float], t0: float, t1: float) -> tuple[list[float], list[float]]:
    """Samples of ``y`` on ``[t0, t1]`` with interpolated end points."""
    if not t[0] <= t0 < t1 <= t[-1] * (1.0 + 1e-12):
        raise ValueError(f"window [{t0:.9g}, {t1:.9g}] is outside the record")
    t1 = min(t1, t[-1])

    def at(x: float) -> float:
        k = max(1, bisect_left(t, x))
        return y[k - 1] + (y[k] - y[k - 1]) * (x - t[k - 1]) / (t[k] - t[k - 1])

    a, b = bisect_right(t, t0), bisect_left(t, t1)
    return [t0, *t[a:b], t1], [at(t0), *y[a:b], at(t1)]


def harmonic(t: list[float], y: list[float], f: float, t_end: float, cycles: int,
             order: int = 1) -> complex:
    """Phasor ``P`` (``y ~ Re(P*exp(j*w*t))``) of harmonic ``order`` of ``f``
    over the ``cycles`` whole periods ending at ``t_end``."""
    tw, yw = window(t, y, t_end - cycles / f, t_end)
    w = TAU * f * order
    prods = [v * cmath.exp(-1j * w * x) for x, v in zip(tw, yw)]
    total = sum((prods[k] + prods[k + 1]) * (tw[k + 1] - tw[k]) for k in range(len(tw) - 1))
    return total / (tw[-1] - tw[0])  # trapezoid: the 1/2 and the phasor's 2 cancel


def sine_phasor(current: float) -> complex:
    """Phasor of ``current*sin(w*t)``."""
    return -1j * current


def port_impedance(v1: complex, current: float) -> complex:
    """``V1/I``: what the branch impedance must equal on the orbit. Its real
    part is the circuit's negative resistance at this amplitude."""
    return v1 / sine_phasor(current)


def motional_frequency(x: float, l_m: float, c_m: float) -> float:
    """``f`` at which the series branch has reactance ``x``."""
    return (x + math.sqrt(x * x + 4.0 * l_m / c_m)) / (2.0 * TAU * l_m)


def harmonic_fraction(harmonics: list[complex], current: float, f: float, fixture) -> float:
    """Motional current the harmonics of the port voltage would drive, as a
    fraction of the fundamental: ``sum |V_h / Z_m(h*f)| / I``. ``harmonics``
    starts at order 2."""
    total = 0.0
    for order, v in enumerate(harmonics, start=2):
        w = TAU * f * order
        total += abs(v) / abs(complex(fixture.r_m, w * fixture.l_m - 1.0 / (w * fixture.c_m)))
    return total / current


def _interpolate(xs: list[float], ys: list[float], x: float) -> float:
    """Lagrange polynomial through the points."""
    total = 0.0
    for i, (xi, yi) in enumerate(zip(xs, ys)):
        term = yi
        for j, xj in enumerate(xs):
            if i != j:
                term *= (x - xj) / (xi - xj)
        total += term
    return total


def solve_current(currents: list[float], r_port: list[float], r_m: float) -> dict:
    """Current at which ``R_port(I) = R_m``, from samples that bracket it on a
    falling (stable) branch. ``error`` is the change between using the two
    bracketing samples only and all of them (curvature)."""
    pts = sorted(zip(currents, r_port))
    for (ia, ra), (ib, rb) in zip(pts, pts[1:]):
        if ra >= r_m > rb:
            linear = ia + (ra - r_m) * (ib - ia) / (ra - rb)
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            lo, hi = ia, ib
            for _ in range(60):
                mid = 0.5 * (lo + hi)
                lo, hi = (mid, hi) if _interpolate(xs, ys, mid) >= r_m else (lo, mid)
            return {"current": lo, "error": abs(lo - linear), "slope": (rb - ra) / (ib - ia)}
    raise ValueError("no stable root bracketed: R_port does not fall through R_m")


def at_current(currents: list[float], values: list[float], current: float) -> tuple[float, float]:
    """``(value, curvature error)`` of a sampled quantity at ``current``."""
    pts = sorted(zip(currents, values))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    k = min(max(1, bisect_left(xs, current)), len(xs) - 1)
    linear = ys[k - 1] + (ys[k] - ys[k - 1]) * (current - xs[k - 1]) / (xs[k] - xs[k - 1])
    value = _interpolate(xs, ys, current)
    return value, abs(value - linear)


def interval(fine: float, coarse: float, extra: float = 0.0) -> list[float]:
    """Settled-value interval about the finer-step value: half-width is the
    whole step-pair difference (three times the remaining error of a
    second-order rule) plus the other error terms."""
    half = abs(fine - coarse) + extra
    return [fine - half, fine + half]
