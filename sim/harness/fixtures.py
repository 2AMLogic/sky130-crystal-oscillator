"""The block's crystal fixtures and the negative-resistance measurement.

BLOCK-SPECIFIC. A crystal is marked with a frequency at a rated load, so
each fixture is built from those two numbers: the motional series resonance
is ``f_s = f_mark / sqrt(1 + C_m/(C_0 + C_L))``, which puts the network
"crystal in series with C_L" at exactly ``f_mark``.

The negative-resistance measurement is taken in the *motional plane*: only
the series branch (``R_m``, ``L_m``, ``C_m``) is removed from the circuit.
``C_0``, the load capacitors and everything else on XIN / XOUT stay, the test
current of ``spice.TEST_CURRENT`` takes the branch's place, and
``R_neg = -Re(Z)`` is read where the removed branch would cancel the port's
reactance: ``Im(Z) + w*L_m - 1/(w*C_m) = 0``. There it compares directly
with ``R_m``.

``motional_root`` follows ``sim/harness/dut.py`` and the fixture values
follow its ``FIXTURES`` in 2AMLogic/gf180-oscillator (Apache-2.0) at commit
bae034a9d32c5af6f27b270c9798ac831cbe4b53.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from . import measure
from .bvd import TAU, Bvd
from .spice import TEST_CURRENT

#: Marked frequency of the block's crystal, Hz.
F_MARK = 24e6


@dataclass(frozen=True)
class Fixture:
    """A crystal as its data sheet gives it: rated load, ESR, ``C_0``, ``C_m``
    and the frequency it is marked with at that load."""

    name: str
    c_load_rated: float
    r_m: float
    c_0: float
    c_m: float
    f_mark: float = F_MARK

    @property
    def f_s(self) -> float:
        """Motional series resonance, Hz."""
        return self.f_mark / math.sqrt(1.0 + self.c_m / (self.c_0 + self.c_load_rated))

    @property
    def l_m(self) -> float:
        return 1.0 / ((TAU * self.f_s) ** 2 * self.c_m)

    def crystal(self, r_p: float | None = None) -> Bvd:
        return Bvd(r_m=self.r_m, l_m=self.l_m, c_m=self.c_m, c_0=self.c_0, r_p=r_p)

    def with_esr(self, r_m: float) -> Fixture:
        """The same crystal with another ESR (``f_s`` does not move): how a
        campaign builds its must-fail-to-start control."""
        return replace(self, name=f"{self.name}_esr{r_m:g}", r_m=r_m)


#: Nominal and worst-case crystals.
NOMINAL = Fixture("N", c_load_rated=10e-12, r_m=20.0, c_0=1.2e-12, c_m=3.4e-15)
WORST = Fixture("H", c_load_rated=12e-12, r_m=60.0, c_0=5.0e-12, c_m=3.4e-15)
#: Pulling-sensitive crystal, used for frequency only.
SENSITIVE = Fixture("S", c_load_rated=8e-12, r_m=20.0, c_0=3.0e-12, c_m=10e-15)
FIXTURES = {f.name: f for f in (NOMINAL, WORST, SENSITIVE)}


def motional_port_netlist(fixture, active: list[str]) -> list[str]:
    """``active`` (the sustaining circuit on nodes ``xin`` / ``xout``,
    including its load capacitors) with the crystal's ``C_0`` kept, its series
    branch removed and the test current applied. ``fixture`` is a
    :class:`Fixture` or a ``bvd.Bvd``."""
    return [*active, f"C0 xin xout {fixture.c_0!r}", TEST_CURRENT]


def motional_root(freqs: list[float], zs: list[complex], crystal) -> tuple[float, complex] | None:
    """``(f, Z_port)`` at the first rising zero of
    ``Im(Z_port) + w*L_m - 1/(w*C_m)``, or ``None`` if the sweep has none."""

    def g(k: int) -> float:
        w = TAU * freqs[k]
        return zs[k].imag + w * crystal.l_m - 1.0 / (w * crystal.c_m)

    if freqs and g(0) == 0:
        return freqs[0], zs[0]
    for k in range(1, len(freqs)):
        if g(k - 1) < 0.0 <= g(k):
            fraction = -g(k - 1) / (g(k) - g(k - 1))
            f = freqs[k - 1] + fraction * (freqs[k] - freqs[k - 1])
            return f, measure.interpolate(freqs, zs, f)
    return None


def negative_resistance(
    freqs: list[float], zs: list[complex], crystal, required_ratio: float
) -> dict:
    """Grade a motional-plane sweep: pass when ``R_neg`` is at least
    ``required_ratio`` times ``R_m``. A sweep without the root is
    ``incomplete``: it has not measured anything."""
    root = motional_root(freqs, zs, crystal)
    if root is None:
        return {"verdict": "incomplete", "reason": "no motional-plane root in the sweep",
                "f_root_hz": None, "r_neg_ohm": None, "ratio": None}
    f, z = root
    r_neg = measure.neg_resistance(z)
    ratio = r_neg / crystal.r_m
    return {"verdict": "pass" if ratio >= required_ratio else "fail", "reason": "",
            "f_root_hz": f, "r_neg_ohm": r_neg, "ratio": ratio}
