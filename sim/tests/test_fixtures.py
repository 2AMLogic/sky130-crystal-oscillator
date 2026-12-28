"""The block's crystals and the motional-plane negative resistance. Hermetic."""

from __future__ import annotations

import math
import unittest

import _fixture as fx
from harness import bvd, fixtures


def series_loaded_frequency(xtal: bvd.Bvd, c_load: float) -> float:
    """Zero reactance of the crystal in series with ``c_load``, by bisection
    between the crystal's own two resonances."""
    lo, hi = xtal.f_s * (1 + 1e-12), xtal.f_p * (1 - 1e-12)
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        x = xtal.impedance(1j * bvd.TAU * mid).imag - 1.0 / (bvd.TAU * mid * c_load)
        lo, hi = (lo, mid) if x > 0 else (mid, hi)
    return 0.5 * (lo + hi)


def vittoz_with_c0(g_m, c_1, c_2, c_0, w) -> float:
    """``R_neg`` of an ideal transconductor with ``C_0`` across the port."""
    return g_m * c_1 * c_2 / ((g_m * c_0) ** 2 + (w * (c_1 * c_2 + c_0 * (c_1 + c_2))) ** 2)


class CrystalFixtureTests(unittest.TestCase):
    def test_each_network_recovers_the_marked_frequency(self):
        for fixture in fixtures.FIXTURES.values():
            with self.subTest(fixture=fixture.name):
                f = series_loaded_frequency(fixture.crystal(), fixture.c_load_rated)
                # The mark is defined without loss; ESR moves the zero by about
                # 1 ppm on the worst-case crystal.
                self.assertAlmostEqual(f / 24e6, 1.0, delta=2e-6)

    def test_series_resonances_and_parameters(self):
        n, h = fixtures.NOMINAL, fixtures.WORST
        self.assertEqual((n.c_load_rated, n.r_m, n.c_0, n.c_m), (10e-12, 20.0, 1.2e-12, 3.4e-15))
        self.assertEqual((h.c_load_rated, h.r_m, h.c_0, h.c_m), (12e-12, 60.0, 5.0e-12, 3.4e-15))
        self.assertEqual((round(n.f_s), round(h.f_s)), (23996358, 23997600))
        self.assertAlmostEqual(n.crystal().f_s / n.f_s, 1.0, delta=1e-12)
        self.assertAlmostEqual(n.crystal().q, 97500, delta=200)

    def test_esr_control_keeps_the_resonance(self):
        high = fixtures.NOMINAL.with_esr(2000.0)
        self.assertEqual((high.r_m, high.f_s), (2000.0, fixtures.NOMINAL.f_s))


class MotionalPlaneTests(unittest.TestCase):
    def sweep(self, fixture, g_m):
        stage = bvd.PierceStage(g_m, 2 * fixture.c_load_rated, 2 * fixture.c_load_rated)
        freqs = [fixture.f_s + 6.0 * k for k in range(2001)]
        zs = [1.0 / (1.0 / stage.impedance(1j * bvd.TAU * f) + 1j * bvd.TAU * f * fixture.c_0)
              for f in freqs]
        return stage, freqs, zs

    def test_root_and_negative_resistance_match_the_closed_form(self):
        for fixture in fixtures.FIXTURES.values():
            stage, freqs, zs = self.sweep(fixture, 5e-3)
            result = fixtures.negative_resistance(freqs, zs, fixture, 3.0)
            w = bvd.TAU * result["f_root_hz"]
            expected = vittoz_with_c0(stage.g_m, stage.c_1, stage.c_2, fixture.c_0, w)
            self.assertAlmostEqual(result["r_neg_ohm"] / expected, 1.0, delta=1e-6)
            self.assertEqual(result["verdict"], "pass")

    def test_too_much_resistance_fails_and_a_rootless_sweep_is_incomplete(self):
        fixture = fixtures.NOMINAL
        _, freqs, zs = self.sweep(fixture, 5e-3)
        high = fixture.with_esr(5000.0)
        self.assertEqual(fixtures.negative_resistance(freqs, zs, high, 1.0)["verdict"], "fail")
        short = fixtures.negative_resistance(freqs[:2], zs[:2], fixture, 3.0)
        self.assertEqual(short["verdict"], "incomplete")
        self.assertFalse(math.isnan(fixture.l_m))

    def test_port_netlist_removes_only_the_series_branch(self):
        lines = fixtures.motional_port_netlist(fixtures.WORST, ["C1 xin 0 1p", "C2 xout 0 1p"])
        self.assertEqual(lines[:2], ["C1 xin 0 1p", "C2 xout 0 1p"])
        self.assertIn(f"C0 xin xout {fixtures.WORST.c_0!r}", lines)
        self.assertFalse([x for x in lines if x.startswith(("Lm", "Cm", "Rm"))])


if __name__ == "__main__":
    unittest.main()
