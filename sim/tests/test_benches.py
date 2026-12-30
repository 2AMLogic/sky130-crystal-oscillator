"""Simulator known-answer benches: behavioural circuits in ngspice, no PDK.

Skipped, with the reason printed by ``-v``, when ngspice is not on PATH;
``OSC_REQUIRE_NGSPICE=1`` turns that skip into an error. The bench set-up
follows ``sim/tests/test_benches.py`` in 2AMLogic/gf180-oscillator
(Apache-2.0) at commit bae034a9d32c5af6f27b270c9798ac831cbe4b53, cut down to
this block's claims and extended with the motional-plane and charge benches.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path

import _fixture as fx
from harness import bvd, fixtures, measure, spice, verdicts

HAVE_NGSPICE = shutil.which(spice.NGSPICE) is not None
REQUIRED = os.environ.get("OSC_REQUIRE_NGSPICE") == "1"
#: Stated tolerance of the ngspice negative resistance against closed form.
R_NEG_TOL = 0.001


def setUpModule():
    if not HAVE_NGSPICE:
        if REQUIRED:
            raise RuntimeError("OSC_REQUIRE_NGSPICE=1 but ngspice is not on PATH")
        raise unittest.SkipTest("SKIPPED simulator benches: ngspice is not on PATH")


class BenchCase(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="xtal-bench-")
        self.addCleanup(work.cleanup)
        self.work = work.name


class WaveformExportTest(BenchCase):
    def test_zero_exit_with_a_fresh_waveform_still_reports_a_failed_command(self):
        deck = ("* failed control command\nV1 a 0 1\nR1 a 0 1k\n.control\nop\n"
                f"wrdata {spice.OUT_NAME} v(a)\nunknown_command\nquit 0\n.endc\n.end\n")
        with self.assertRaisesRegex(spice.BenchError, "ngspice exit 0: unknown_command") as caught:
            spice.run_deck(deck, self.work)
        self.assertIn("no such command available", caught.exception.log)

    def test_successful_deck_must_replace_the_previous_waveform(self):
        out = Path(self.work) / spice.OUT_NAME
        out.write_text("0 42\n")
        deck = "* no waveform export\nV1 a 0 1\nR1 a 0 1k\n.control\nop\nquit 0\n.endc\n.end\n"
        with self.assertRaisesRegex(spice.BenchError, "no new wrdata output") as caught:
            spice.run_deck(deck, self.work)
        self.assertEqual(caught.exception.log, (out.parent / "bench.log").read_text())
        self.assertFalse(out.exists())


class MotionalPlaneBench(BenchCase):
    def test_ideal_amplifier_matches_the_closed_form_in_sign_and_value(self):
        g_m = 5e-3
        for fixture in fixtures.FIXTURES.values():
            with self.subTest(fixture=fixture.name):
                c = 2 * fixture.c_load_rated
                # 1 Gohm resistors are the DC path; their effect is below 1e-5.
                amp = bvd.PierceStage(g_m, c, c, r_f=1e9, r_o=1e9).netlist()
                freqs, zs = spice.sweep_impedance(
                    fixtures.motional_port_netlist(fixture, amp),
                    fixture.f_s, fixture.f_s + 21e3, 4201, self.work + "/" + fixture.name,
                )
                root = fixtures.motional_root(freqs, zs, fixture)
                self.assertIsNotNone(root)
                f, z = root
                w = bvd.TAU * f
                c_0 = fixture.c_0
                expected = -g_m * c * c / ((g_m * c_0) ** 2 + (w * (c * c + 2 * c_0 * c)) ** 2)
                self.assertLess(expected, 0.0)
                self.assertLess(z.real, 0.0)
                self.assertAlmostEqual(z.real / expected, 1.0, delta=R_NEG_TOL)


class HighResistanceBench(BenchCase):
    """The behavioural loop with the 10 MHz analytical fixture, whose low Q
    lets a transient finish quickly: a known-answer bench, not a claim about
    the block's crystal."""

    def status(self, xtal, cycles):
        t_l = fx.T_L
        netlist = spice.oscillator_netlist(xtal, fx.stage_at(fx.NOMINAL), seed=1e-3)
        cols = spice.run_transient(
            netlist, cycles * t_l, t_l / 40, t_l / 100,
            ["v(xin,xout)", "i(l.x1.lm)"], self.work + f"/r{xtal.r_m:g}",
        )
        t, vd, im = cols.scale, cols.vectors["v0"], cols.vectors["v1"]
        rows = verdicts.cycles(
            verdicts.Waveforms(t, vd, im, vd, None, 1.8, t[-1], t_l / 100)
        )
        settings = verdicts.Settings(min_irms_a=1e-6, amplitude_band=1e-3, period_band_ppm=1.0)
        return verdicts.oscillation_state(rows, settings), measure.growth_rate(
            t, im, t_start=0.05 * t[-1]
        )

    def test_nominal_grows_and_high_resistance_is_not_oscillating(self):
        state, sigma = self.status(fx.XTAL, 1500)
        self.assertEqual(state, "oscillating")
        self.assertGreater(sigma, 0.0)
        high = bvd.Bvd(20 * fx.R_M, fx.L_M, fx.C_M, fx.C_0, r_p=1e12)
        state, sigma = self.status(high, 1500)
        self.assertEqual(state, "not_oscillating")
        self.assertLess(sigma, 0.0)


class ChargeIntegratorBench(BenchCase):
    def test_pulses_between_export_samples_are_counted(self):
        period = 1.0 / 24e6
        step = period / 40
        base, high, edge, width = 1e-4, 4e-3, 10e-12, 0.5e-9
        netlist = [
            ".options interp",
            "VDD vdd 0 1",
            f"Ibase vdd 0 {base!r}",
            f"Ipulse vdd 0 PULSE(0 {high!r} 3.3n {edge!r} {edge!r} {width!r} {period!r})",
            *verdicts.charge_integrator_lines("VDD"),
        ]
        cols = spice.run_transient(
            netlist, 480 * period, step, step, ["v(qsupply)", "i(vdd)"], self.work, uic=False
        )
        t, q, i = cols.scale, cols.vectors["v0"], [-v for v in cols.vectors["v1"]]
        known = base + high * (width + edge) / period
        flat = [0.0] * len(t)
        w = verdicts.Waveforms(t, flat, flat, flat, q, 1.0, t[-1], step)
        got = verdicts.supply_current(w, 16 * period, t[-1])
        self.assertAlmostEqual(got["mean"] / known, 1.0, delta=0.005)
        # The planted fault: the exported current samples miss the pulses.
        self.assertLess(sum(i) / len(i), 0.8 * known)


if __name__ == "__main__":
    unittest.main()
