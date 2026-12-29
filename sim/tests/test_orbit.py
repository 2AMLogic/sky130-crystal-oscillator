"""Settled values: the periodic-orbit solver and the interval rules. No PDK."""

import cmath
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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

    def test_active_current_ceiling_at_typical_depends_on_the_fixture(self):
        orbit = {
            "harmonic_fraction": 0.0, "errors": {"x_port_ohm": 0.0},
            "frequency_hz": F, "x_port_ohm": 600.0, "current_a": 0.9e-3,
            "drive_w": 24.3e-6, "i_supply_a": 0.9e-3, "vpp_v": 1.4,
            "duty_min": 0.49, "duty_max": 0.51,
        }
        self.assertEqual(periodic.intervals("N", orbit, orbit)["verdict"]["i_act"], "fail")
        self.assertEqual(periodic.intervals("H", orbit, orbit)["verdict"]["i_act"], "pass")
        over = {**orbit, "i_supply_a": 1.3e-3}
        self.assertEqual(periodic.intervals("H", over, over)["verdict"]["i_act"], "fail")

    def test_uncertain_settling_stays_incomplete_past_the_deadline(self):
        reference = {"vpp_v": [1.0, 1.1], "irms_a": [1.0, 1.1]}
        rows = [{"t_end": t, "vpp": 1.05, "irms": 1.05} for t in (9e-3, 11e-3)]
        times = periodic.start_times(rows, reference)
        self.assertEqual(times["t_settled_earliest_s"], 9e-3)
        self.assertIsNone(times["t_settled_s"])
        self.assertEqual(periodic.grade_start("H", times), "incomplete")

    def test_possible_settling_requires_one_reference_for_the_suffix(self):
        reference = {"vpp_v": [1.0, 1.1], "irms_a": [1.0, 1.1]}
        rows = [{"t_end": 9e-3, "vpp": 1.0, "irms": 1.05},
                {"t_end": 11e-3, "vpp": 1.1, "irms": 1.05}]
        times = periodic.start_times(rows, reference)
        self.assertEqual(times["t_settled_earliest_s"], 11e-3)
        self.assertEqual(periodic.grade_start("H", times), "fail")

    def test_swing_needs_enough_cycles_after_the_deadline(self):
        reference = {"vpp_v": [1.0, 1.0], "irms_a": [1.0, 1.0]}
        rows = [{"t_end": t, "vpp": 0.8, "irms": 0.8} for t in (1e-3, 2e-3, 3e-3)]
        times = periodic.start_times(rows, reference, hold=2)
        self.assertEqual(periodic.grade_start("N", times), "incomplete")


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


class GridSelectionTests(unittest.TestCase):
    @staticmethod
    def units(resistances):
        return [{"current_a": float(k), "r_port_ohm": r} for k, r in enumerate(resistances)]

    def test_a_dense_grid_is_cut_to_the_points_about_the_root(self):
        units = self.units([90, 70, 50, 30, 10, 5, 1])
        picked = periodic.around_root(units[::-1], 20.0)
        self.assertEqual([u["current_a"] for u in picked], [2.0, 3.0, 4.0, 5.0])

    def test_the_selection_stays_inside_the_grid_ends(self):
        for resistances, first in (([30, 10, 8, 6, 4, 2], 0.0), ([90, 80, 70, 60, 30, 10], 2.0)):
            picked = periodic.around_root(self.units(resistances), 20.0)
            self.assertEqual((len(picked), picked[0]["current_a"]), (4, first))

    def test_a_grid_without_a_root_is_left_for_the_solver_to_reject(self):
        units = self.units([90, 80, 70, 60, 50])
        self.assertEqual(periodic.around_root(units, 20.0), units)


class TailClockTests(unittest.TestCase):
    @staticmethod
    def wave(f, duty, periods):
        """A clock with 10 ps edges, sampled at its corners."""
        t, y = [0.0], [0.0]
        for n in range(periods):
            rise, fall = (n + 0.25) / f, (n + 0.25 + duty) / f
            t += [rise - 5e-12, rise + 5e-12, fall - 5e-12, fall + 5e-12]
            y += [0.0, 1.8, 1.8, 0.0]
        return t, y

    def test_frequency_and_duty_of_the_last_256_periods(self):
        t, y = self.wave(F, 0.48, 300)
        got = periodic.tail_clock(t, y, 1.8, 200)
        self.assertEqual(got["periods"], 256)
        self.assertAlmostEqual(got["frequency_hz"], F, delta=0.1)
        self.assertAlmostEqual(got["duty_min"], 0.48, delta=1e-6)
        self.assertAlmostEqual(
            (got["frequency_step_corrected_hz"] / got["frequency_hz"] - 1) * 1e6, 82.2, delta=0.1)

    def test_a_short_record_is_reported_not_measured(self):
        got = periodic.tail_clock(*self.wave(F, 0.5, 100), 1.8, 200)
        self.assertNotIn("frequency_hz", got)
        self.assertIn("too few", got["error"])


class MergeTests(unittest.TestCase):
    def test_merged_request_holds_every_deck_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, uid in (("a", "u1"), ("b", "u2")):
                (root / name).mkdir()
                (root / name / f"{uid}.spice").write_text(uid)
                (root / name / "request.json").write_text(json.dumps(
                    {"options": {}, "decks": [{"id": uid, "deck": f"{uid}.spice"}]}))
            run.merge_requests(root / "all", [root / "a", root / "b"], 100)
            merged = json.loads((root / "all" / "request.json").read_text())
            self.assertEqual([(d["id"], d["timeout_s"]) for d in merged["decks"]],
                             [("u1", 100), ("u2", 100)])
            self.assertEqual((root / "all" / "u2.spice").read_text(), "u2")
            with self.assertRaises(ValueError):
                run.merge_requests(root / "dup", [root / "a", root / "a"], 100)


class DeckTests(unittest.TestCase):
    pdk = Pdk("sky130", Path("/pdk/sky130A"), "sky130A", "test", "models.spice")

    @staticmethod
    def crystal_esr(deck):
        subckt = next(line for line in deck.splitlines() if line.startswith(".subckt xtal "))
        return float(next(word[3:] for word in subckt.split() if word.startswith("rm=")))

    def test_the_seed_pulse_carries_the_flux_of_0_5_na(self):
        for fixture in fixtures.FIXTURES.values():
            card = run.seeded_crystal(fixture)[0]
            source = next(x for x in card.splitlines() if x.startswith("Vseed"))
            volts = float(source.split("pulse(0 ")[1].split()[0])
            flux = volts * (run.SEED_WIDTH + run.SEED_EDGE)
            self.assertAlmostEqual(flux / fixture.l_m, 0.5e-9, delta=1e-15)
            self.assertIn("\nLm s n1", card)

    def test_each_high_esr_transient_uses_twice_the_recorded_resistance(self):
        directory = SIM / "pierce" / "records"
        records = [directory / "2026-12-29-01" / "neg.json",
                   directory / "2026-12-29-02" / "neg-s.json"]
        measured = {
            row["crystal"]: row["r_neg_ohm"]
            for record in records for row in json.loads(record.read_text())["rows"]
            if (row["process"], row["temp_c"], row["vdd"]) == ("tt", 25, 1.8)
        }
        decks = run.units("tran-nfail,hfail,sfail", self.pdk)
        for name, fixture in fixtures.FIXTURES.items():
            with self.subTest(crystal=name):
                uid = f"{name.lower()}fail"
                self.assertEqual(run.R_NEG[name], measured[name])
                self.assertGreater(run.TRANSIENTS[uid][1], fixture.r_m)
                self.assertAlmostEqual(self.crystal_esr(decks[uid][0]), 2 * measured[name],
                                       places=5)

    def test_focused_s_sweep_matches_the_full_campaign(self):
        full = run.units("neg", self.pdk)
        focused = run.units("neg-s", self.pdk)
        uid = "neg_S_tt_25_1.8"
        self.assertEqual(focused, {uid: full[uid]})

    def test_clock_decks_use_the_seed_and_measured_tt_controls(self):
        record = SIM / "pierce" / "records" / "2026-12-29-01" / "neg.json"
        tt_rows = {r["crystal"]: r for r in json.loads(record.read_text())["rows"]
                   if (r["process"], r["temp_c"], r["vdd"]) == ("tt", 25, 1.8)}
        for group, (_, _, controls) in run.CLOCK.items():
            decks = run.units(f"clk-{group}", self.pdk)
            for uid, (deck, _, _) in decks.items():
                with self.subTest(group=group, unit=uid):
                    self.assertIn("\nVseed ", deck)
                    if uid in controls:
                        name = run.TRANSIENTS[uid][0]
                        self.assertAlmostEqual(self.crystal_esr(deck),
                                               2 * tt_rows[name]["r_neg_ohm"], places=5)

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

    def test_s_grid_produces_a_frequency_interval_from_both_steps(self):
        units = periodic.unit_ids("s")
        self.assertEqual({(name, step) for name, _, _, step in units.values()},
                         {("S", 200), ("S", 400)})

        def measure_unit(_wave, name, current, f):
            return {
                "current_a": current, "f_source_hz": f, "harmonic_fraction": 0,
                "r_port_ohm": 20.0 - 1e5 * (current - 0.9e-3),
                "r_port_ohm_before": 20.0 - 1e5 * (current - 0.9e-3),
                "x_port_ohm": 600.0, "x_port_ohm_before": 600.0,
                "i_supply_a": 500e-6, "i_supply_a_before": 500e-6,
                "vpp_v": 1.4, "duty_min": 0.49, "duty_max": 0.51,
            }

        with patch.object(run, "unit_dir", return_value=Path("mock-unit")), \
             patch.object(run, "read_raw"), \
             patch.object(periodic, "measure_unit", side_effect=measure_unit) as measure:
            entry = periodic.collect("s", Path("."))["crystals"]["S"]
            missing = next(iter(units))
            measure.side_effect = [ValueError("window is outside the record")] + [
                measure_unit(None, *args[:3]) for uid, args in units.items() if uid != missing
            ]
            short = periodic.collect("s", Path("."))
        self.assertTrue(entry["pair"]["agrees"])
        self.assertEqual(entry["verdict"], {"frequency": "pass"})
        self.assertIn("frequency_hz", entry["interval"])
        self.assertIn("outside the record", short["units"][missing]["error"])
        orbit = short["crystals"]["S"]["orbit"]
        self.assertIn(missing, orbit["T/200"]["error"])
        self.assertIn("frequency_hz", orbit["T/400"])
        self.assertNotIn("interval", short["crystals"]["S"])


if __name__ == "__main__":
    unittest.main()
