"""Settled values: the periodic-orbit solver and the interval rules. No PDK."""

import cmath
import json
import math
import sys
import unittest
from pathlib import Path

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(SIM / "pierce"))

import periodic  # noqa: E402
import run  # noqa: E402

from harness import fixtures, verdicts  # noqa: E402
from harness import orbit as hb  # noqa: E402
from harness.pdk import Pdk  # noqa: E402

F = 24e6
T = 1.0 / F


def slow_trace(t_end_s: float) -> list[dict]:
    """Spec section 5's slow-settling trace, one row per 24 MHz cycle, as both
    swing and motional current. Its settled value is 1."""
    k = ((1 - 0.015 * math.exp(-1.5 / 30)) / 0.9 - 1) * math.exp(1.5 / 0.08)
    rows = []
    for n in range(1, int(t_end_s * F) + 1):
        ms = n * T * 1e3
        a = (1 - 0.015 * math.exp(-ms / 30)) / (1 + k * math.exp(-ms / 0.08))
        rows.append({"t_end": n * T, "vpp": a, "irms": a})
    return rows


class SlowSettlingTests(unittest.TestCase):
    """The trace crosses 90 % at 1.5 ms but is within 1 % only after 12 ms."""

    @classmethod
    def setUpClass(cls):
        cls.rows = slow_trace(30e-3)
        cls.t = [r["t_end"] for r in cls.rows]
        cls.y = [r["vpp"] for r in cls.rows]

    def upto(self, t_end):
        n = int(t_end * F)
        return self.t[:n], self.y[:n]

    def test_the_interval_contains_the_true_settled_value(self):
        for t_end in (10e-3, 20e-3, 30e-3):
            t, y = self.upto(t_end)
            # 40 ms: a declared slowest time constant above the true 30 ms.
            lo, hi = verdicts.tail_interval(t, y, 40e-3, 2e-3)
            self.assertLessEqual(lo, 1.0)
            self.assertGreaterEqual(hi, 1.0)
            self.assertGreater(hi - lo, 1.0 - y[-1])

    def test_too_small_a_time_constant_is_not_a_bound(self):
        t, y = self.upto(10e-3)
        self.assertLess(verdicts.tail_interval(t, y, 10e-3, 2e-3)[1], 1.0)

    def test_it_fails_the_10_ms_settled_check(self):
        references = {"vpp": [1.0, 1.0], "irms": [1.0, 1.0]}
        settled = verdicts.settled_time(self.rows, references, 0.01)
        self.assertAlmostEqual(settled, 12.2e-3, delta=0.2e-3)
        times = periodic.start_times(self.rows, {"vpp_v": [1.0, 1.0], "irms_a": [1.0, 1.0]})
        self.assertAlmostEqual(times["t90_s"][1], 1.5e-3, delta=1e-5)
        self.assertEqual(periodic.grade_start("H", times), "fail")
        self.assertEqual(periodic.grade_start("N", times), "pass")  # N: 90 % by 2 ms

    def test_it_still_fails_with_the_derived_interval(self):
        t, y = self.upto(30e-3)
        value = verdicts.tail_interval(t, y, 40e-3, 2e-3)
        times = periodic.start_times(self.rows, {"vpp_v": value, "irms_a": value})
        self.assertGreater(times["t_settled_s"], 10e-3)

    def test_a_record_that_ends_outside_the_band_has_no_settled_time(self):
        rows = self.rows[:int(10e-3 * F)]
        times = periodic.start_times(rows, {"vpp_v": [1.0, 1.0], "irms_a": [1.0, 1.0]})
        self.assertIsNone(times["t_settled_s"])
        self.assertEqual(periodic.grade_start("H", times), "incomplete")

    def test_the_drift_extrapolation_is_not_a_bound_on_it(self):
        """Why ``settling`` does not qualify under spec section 4."""
        _, y = self.upto(30e-3)
        result = verdicts.settling(y[-512:], 0.01)
        self.assertTrue(result["settled"])
        self.assertLess(result["remaining"], (1.0 - y[-1]) / 1000.0)


class IntervalGradingTests(unittest.TestCase):
    def test_frequency_offset_by_200_ppm_fails(self):
        f = F * (1 + 200e-6)
        error = verdicts.frequency_error_ppm([f - 1.0, f + 1.0], F)
        self.assertEqual(verdicts.grade_interval(error, floor=-100, ceiling=100), "fail")

    def test_an_interval_across_a_limit_is_incomplete(self):
        self.assertEqual(verdicts.grade_interval([99, 101], ceiling=100), "incomplete")
        self.assertEqual(verdicts.grade_interval([1, 2], floor=1, ceiling=2), "pass")
        self.assertEqual(verdicts.grade_interval([3, 4], ceiling=2), "fail")


class OrbitTests(unittest.TestCase):
    """Known answer: a port that is a negative resistance falling with current
    in series with a capacitance."""

    C_PORT = 8e-12

    def r_neg(self, current):
        return 100.0 * (1.0 - (current / 1e-3) ** 2)

    def test_the_solver_recovers_amplitude_and_frequency(self):
        fixture = fixtures.NOMINAL
        currents, resistances = [0.85e-3, 0.9e-3, 0.95e-3], []
        t = [k * T / 200 for k in range(200 * 40 + 1)]
        for current in currents:
            w = 2 * math.pi * F
            z = complex(-self.r_neg(current), -1.0 / (w * self.C_PORT))
            v = -z * hb.sine_phasor(current)  # the source drives the port
            y = [(v * cmath.exp(1j * w * x)).real + 0.05 * math.cos(2 * w * x) for x in t]
            zm = hb.port_impedance(hb.harmonic(t, y, F, 40 * T, 16), current)
            resistances.append(zm.real)
            self.assertAlmostEqual(zm.imag, 1.0 / (w * self.C_PORT), delta=0.2)
            self.assertAlmostEqual(abs(hb.harmonic(t, y, F, 40 * T, 16, 2)), 0.05, delta=1e-4)
        root = hb.solve_current(currents, resistances, fixture.r_m)
        self.assertAlmostEqual(root["current"], math.sqrt(0.8) * 1e-3, delta=2e-7)
        self.assertLess(root["slope"], 0)
        x = 1.0 / (2 * math.pi * F * self.C_PORT)
        f = hb.motional_frequency(x, fixture.l_m, fixture.c_m)
        wf = 2 * math.pi * f
        self.assertAlmostEqual(wf * fixture.l_m - 1 / (wf * fixture.c_m), x, delta=1e-3)

    def test_a_rising_resistance_has_no_stable_root(self):
        with self.assertRaises(ValueError):
            hb.solve_current([1.0, 2.0], [10.0, 30.0], 20.0)

    def test_harmonic_branch_current_is_small_through_a_high_q_branch(self):
        self.assertLess(hb.harmonic_fraction([0.1 + 0j], 1e-3, F, fixtures.NOMINAL), 1e-4)

    def test_the_interval_is_wide_enough_for_both_steps(self):
        self.assertEqual(hb.interval(10.0, 12.0, 0.5), [7.5, 12.5])


class DeckTests(unittest.TestCase):
    def test_the_seed_pulse_carries_the_flux_of_0_5_na(self):
        for fixture in fixtures.FIXTURES.values():
            card = run.seeded_crystal(fixture)[0]
            source = next(x for x in card.splitlines() if x.startswith("Vseed"))
            volts = float(source.split("pulse(0 ")[1].split()[0])
            flux = volts * (run.SEED_WIDTH + run.SEED_EDGE)
            self.assertAlmostEqual(flux / fixture.l_m, 0.5e-9, delta=1e-15)
            self.assertIn("\nLm s n1", card)

    def test_each_high_esr_crystal_has_twice_the_negative_resistance(self):
        for name, fixture in fixtures.FIXTURES.items():
            self.assertEqual(run.ESR_CONTROL[name], 2 * run.R_NEG[name])
            unit = run.TRANSIENTS[f"{name.lower()}fail"]
            self.assertEqual(unit[1], run.ESR_CONTROL[name])
            self.assertGreater(unit[1], fixture.r_m)

    def test_clock_decks_use_the_seed_and_measured_tt_controls(self):
        pdk = Pdk("sky130", Path("/pdk/sky130A"), "sky130A", "test", "models.spice")
        record = SIM / "pierce" / "records" / "2026-12-29-01" / "neg.json"
        tt_rows = {r["crystal"]: r for r in json.loads(record.read_text())["rows"]
                   if (r["process"], r["temp_c"], r["vdd"]) == ("tt", 25, 1.8)}
        for group, (_, _, controls) in run.CLOCK.items():
            decks = run.units(f"clk-{group}", pdk)
            for uid, (deck, _, _) in decks.items():
                with self.subTest(group=group, unit=uid):
                    self.assertIn("\nVseed ", deck)
                    if uid in controls:
                        name = run.TRANSIENTS[uid][0]
                        subckt = next(line for line in deck.splitlines()
                                      if line.startswith(".subckt xtal "))
                        esr = float(next(w[3:] for w in subckt.split() if w.startswith("rm=")))
                        self.assertAlmostEqual(esr, 2 * tt_rows[name]["r_neg_ohm"], places=5)

    def test_every_orbit_grid_runs_each_point_at_each_step(self):
        for grid in periodic.GRIDS:
            ids = periodic.unit_ids(grid)
            self.assertEqual(len(ids), sum(
                len(c) * len(d) for _, c, d in periodic.GRIDS[grid].values()))


class SensitiveFixtureTests(unittest.TestCase):
    def test_matches_the_spec_table(self):
        s = fixtures.SENSITIVE
        self.assertAlmostEqual(s.f_s, 23.989098e6, delta=1.0)
        self.assertAlmostEqual(s.l_m, 4.40162e-3, delta=1e-8)


if __name__ == "__main__":
    unittest.main()
