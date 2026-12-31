"""Run 2 campaign: case selection, graders and must-fail controls. No PDK."""

import hashlib
import json
import math
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pierce"))

import pvt
import pvt_record


class CaseTests(unittest.TestCase):
    def test_nominal_pads_cover_45_corners_per_fixture(self):
        cases = pvt.nominal_cases()
        self.assertEqual(len({pvt.key(c) for c in cases}), 135)

    def test_selected_cases_cover_both_frequencies_at_off_nominal_pads(self):
        cases = [c for c in pvt.startup_cases() if c["f_mhz"] != 24]
        self.assertEqual({(c["crystal"], c["f_mhz"], c["cl_pf"]) for c in cases},
                         {(x, f, cl) for x in "NH" for f in (16, 32) for cl in (8, 12)})
        self.assertEqual({(c["pad_xin"], c["pad_xout"]) for c in cases}, set(pvt.OFF_PADS))

    def test_every_passive_row_of_run_1_is_required(self):
        rows = pvt.passive_rows()
        self.assertEqual(len({pvt.key(c) for c in rows}), 4390)

    def test_two_millisecond_rule_at_all_nominal_pad_n24_passive_corners(self):
        qualifying = [c for c in pvt.passive_rows() if pvt_record.nominal_n(c)]
        self.assertEqual(len(qualifying), 77)
        self.assertEqual(sum(c["cl_pf"] == 10 for c in qualifying), 26)
        n = pvt.condition("N", res="high", cap="high", temp_c=-40, vdd=1.62)
        self.assertIn(n, qualifying)
        for change in ({"pad_xout": 3}, {"pad_xin": 1}, {"f_mhz": 16}, {"crystal": "H"}):
            self.assertFalse(pvt_record.nominal_n({**n, **change}), change)
        times = {"t90_s": [2.1e-3, 2.1e-3], "t90_observed_through_s": 3e-3,
                 "t_settled_s": 3e-3, "t_settled_earliest_s": 3e-3, "record_end_s": 4e-3}
        self.assertEqual(pvt.periodic.grade_start("N" if pvt_record.nominal_n(n) else "H", times),
                         "fail")


class GraderTests(unittest.TestCase):
    def test_synthetic_controls(self):
        for name, control in pvt_record.synthetic_controls().items():
            expected = ("pass" if "must pass" in name
                        else "incomplete" if name.startswith("coverage") else "fail")
            self.assertEqual(control["verdict"], expected, name)

    def test_standby_levels(self):
        good = {"record_problem": None, "clk_10_110us_max_v": 0.01,
                "xin_v": [-0.01, 0.01], "xout_v": [-0.01, 0.01]}
        self.assertEqual(pvt.grade_standby(good, 1.8, None), {"clock": "pass", "pins": "pass"})
        high = {**good, "clk_10_110us_max_v": 1.8}
        self.assertEqual(pvt.grade_standby(high, 1.8, None)["clock"], "fail")
        open_clamp = {**good, "xin_v": [0.6, 0.6]}
        self.assertEqual(pvt.grade_standby(open_clamp, 1.8, "xin")["pins"], "fail")
        # 0.3 V peak to peak is inside the level limit but not the quiet one.
        ringing = {**good, "xout_v": [-0.15, 0.15]}
        self.assertEqual(pvt.grade_standby(ringing, 1.8, None)["pins"], "fail")
        self.assertEqual(pvt.grade_standby(ringing, 1.8, "xin")["pins"], "pass")

    def test_halved_step_pair_counts_the_crossing_bounds(self):
        reading = {"complete": True, "f_step_corrected_hz": 24e6, "f_raw_hz": 24e6,
                   "f_uncertainty_ppm": 8.0}
        self.assertFalse(pvt_record.pair_agrees(reading, reading)["agrees"])
        fine = {**reading, "f_uncertainty_ppm": 4.0}
        self.assertTrue(pvt_record.pair_agrees(fine, fine)["agrees"])

    def test_a_row_passes_only_with_every_case(self):
        self.assertEqual(pvt_record.overall(["pass", "incomplete"]), "incomplete")
        self.assertEqual(pvt_record.overall(["incomplete", "fail"]), "fail")
        self.assertEqual(pvt_record.overall([]), "incomplete")


class ClockWindowTests(unittest.TestCase):
    def setUp(self):
        self.c = pvt.condition("H")
        self.uid = pvt.key(self.c)
        t = [i / (24e6 * 64) for i in range(300 * 64)]
        wave = [math.sin(2 * math.pi * x * 24e6 - 0.3) for x in t]
        clk = [1.8 if v > 0 else 0 for v in wave]
        self.clock = pvt.clock_reading({"time": t, "im": wave, "clock": clk, "vd": wave}, self.c, 64)
        amp = self.clock["window_amplitude"]
        self.interval = {k: amp[k] for k in ("irms_a", "vpp_v")}
        self.tail = {"reaches_end": True, "count": pvt.run.TAIL_CYCLES, "irms": amp["irms_a"],
                     "vpp": amp["vpp_v"], "clock": {}}

    def test_each_period_is_retained_and_matches_counted_window(self):
        periods = self.clock["periods_s"]
        self.assertEqual(len(periods), 256)
        for period in periods:
            self.assertAlmostEqual(period, 1 / 24e6, places=15)
        self.assertTrue(pvt_record.settled_clock({"clock": self.clock}, self.interval, True))
        for changes in ({"periods_s": periods[:-1]}, {"one_per_cycle": False},
                        {"toggles_once_per_period": False}, {"periods_s": [1e-6] * 256},
                        {"window_amplitude": {**self.interval, "window_s": [1, 2], "periods": 256}}):
            self.assertFalse(pvt_record.settled_clock({"clock": {**self.clock, **changes}},
                                                       self.interval, True), changes.keys())

    def test_settled_duty_requires_all_cycles_even_if_the_tail_is_perfect(self):
        clock = {**self.clock, "duty_uncertainty": 0.001}
        cycles = [{"t_end": i * 1e-6} for i in range(1, 11)]
        times = {"t_settled_s": 2e-6, "t_settled_earliest_s": 2e-6}
        late = {**clock, "window_s": [4e-6, 10e-6]}
        self.assertEqual(pvt_record.settled_duty(late, times, cycles, 1.8), "incomplete")
        self.assertEqual(pvt_record.settled_duty({**late, "duty_min": 0.4}, times, cycles, 1.8),
                         "fail")
        full = {**clock, "window_s": [0, 10e-6]}
        self.assertEqual(pvt_record.settled_duty(full, times, cycles, 1.8), "pass")

    def test_both_frequency_repeats_must_reach_the_orbit_and_track_it(self):
        ref = {"job_id": "one", "deck_sha256": "a" * 64}
        clock = {**self.clock, "f_uncertainty_ppm": 0.5}
        unit = {"condition": self.c, "div": 100, "stop_s": 1.7e-3, "clock": clock,
                "tail_cycles": self.tail, "provenance": ref}
        half = {**unit, "div": 200}
        case = {"settled_clock_window": True, "orbit": self.interval, "orbit_pair": {"agrees": True}}

        def pair(fine, base_case=case):
            return pvt_record.frequency_pair(self.c, base_case, {self.uid: unit, "half_" + self.uid: fine})

        self.assertTrue(pair(half)["agrees"])
        self.assertFalse(pair(half, {"settled_clock_window": False})["agrees"])
        for changes in ({"div": 100}, {"tail_problem": "truncated"}, {"tail_cycles": {}},
                        {"clock": {**clock, "one_per_cycle": False}},
                        {"clock": {**clock, "window_amplitude": {}}}):
            self.assertFalse(pair({**half, **changes})["agrees"], changes.keys())

    def test_frequency_gate_checks_the_case_even_when_shared_repeats_agree(self):
        off = {**self.c, "f_mhz": 16}
        slow = {**self.c, "process": "ss"}
        required = {pvt.key(c): c for c in (self.c, slow, off)}
        cases = {uid: {"clock": {**self.clock, "corrected_error_ppm": error, "f_uncertainty_ppm": 0.5},
                       "settled_clock_window": settled, "verdict": {"FREQ": "incomplete"}}
                 for uid, error, settled in zip(required, (5, 10, 99.8), (True, False, True))}
        with patch.object(pvt, "growth_rates", return_value={}), patch.object(pvt, "slowest", return_value=slow), \
             patch.object(pvt_record, "frequency_pair", side_effect=lambda c, *_: {"agrees": True, "condition": c}):
            pairs = pvt_record.grade_frequencies(required, cases, {})
        self.assertEqual(pairs["H_worst"]["condition"], off)
        self.assertEqual(cases[pvt.key(slow)]["verdict"]["FREQ"], "incomplete")
        self.assertEqual(cases[self.uid]["verdict"]["FREQ"], "pass")

    def test_s_has_only_frequency_even_with_a_measured_clock(self):
        c = pvt.condition("S")
        uid = pvt.key(c)
        unit = {"clock": self.clock, "condition": c, "tail_cycles": self.tail,
                "i_supply_tail_a": 1e-4, "provenance": {"job_id": "x", "deck_sha256": "f" * 64}}
        case = pvt_record.grade_case(c, {uid: unit})
        self.assertEqual(case["verdict"], {"FREQ": "incomplete"})
        self.assertTrue(case["clock"]["one_per_cycle"])


class StandbyWindowTests(unittest.TestCase):
    def test_good_amplitudes_before_a_gap_do_not_establish_continuity(self):
        c, off = pvt.condition("H"), 1.7e-3
        period = 1 / 24e6
        t = [off + i * period / 12 for i in range(-12 * 24 * 12, 112 * 24 * 12)]
        start = off + pvt.t_q(pvt.xtal(c))
        window = {"time": [start - 1e-6, start + 110e-6], "charge": [0, 0],
                  "vin": [0, 0], "vout": [0, 0]}
        meta = {"condition": c, "run": "quiet", "t_off_s": off, "div": 50,
                "provenance": {"job_id": "j", "deck_sha256": "a" * 64}}
        uid = "quiet_" + pvt.key(c)

        def figures(live):
            im = [math.sin((x - off) * 2 * math.pi / period + 0.4) if live(x) else 0 for x in t]
            return pvt.standby_figures({"time": t, "im": im, "vd": im, "clock": [0] * len(t),
                                         "charge": [0] * len(t)}, window, meta)

        good = figures(lambda x: True)
        ref = good["before_fall"]
        orbit = {"pair": {"agrees": True}, "inputs": {}, "interval": ref}
        cache = {pvt.key(c): orbit}

        def grade(fig):
            unit = {**meta, **fig, "verdict": pvt.grade_standby(fig, 1.8, None)}
            return pvt_record.grade_standby_case(uid, {uid: unit}, cache)

        self.assertEqual(grade(good)["verdict"], "pass")
        stopped = figures(lambda x: x < off - 4e-6)
        self.assertGreater(stopped["before_fall"]["cycles"], 100)
        self.assertFalse(grade(stopped)["settled_before_fall"])
        self.assertEqual(grade(stopped)["verdict"], "incomplete")
        gap = figures(lambda x: not off - 6e-6 < x < off - 4e-6)
        self.assertFalse(pvt_record.pre_fall_continuous(gap["before_fall"], meta))
        self.assertFalse(pvt_record.pre_fall_continuous({"cycles": 239}, meta))

    def test_standby_current_retains_typical_and_worst_quiet_without_a_repeat(self):
        c = pvt.condition("H")
        typical = "quiet_" + pvt.key(c)
        worst = "quiet_" + pvt.key({**c, "process": "ff", "temp_c": 125, "vdd": 1.98})
        result = pvt_record.standby_current_comparison(
            {typical: {"i_off_a": 1e-9}, worst: {"i_off_a": 2.158e-6}, "xin_disturbed": {"i_off_a": 10e-6}})
        self.assertEqual(result["typical"]["i_off_a"], 1e-9)
        self.assertEqual(result["worst"], {"unit": worst, "i_off_a": 2.158e-6})
        self.assertEqual(result["verdict"], "incomplete")

    def test_fault_changes_the_internal_enable_and_measures_the_external_pin(self):
        c = pvt.condition("H")
        with patch.object(pvt, "circuit", side_effect=lambda _, title, c, n: n.splitlines()):
            deck = pvt.standby_deck(None, c, (1e-3, 1.111e-3), pvt.run.NETLIST.read_text(),
                                    stuck_enabled=True)
        self.assertIn("EN_PIN CLK_OUT\nVstuck EN VSS pwl(0 0 10n 1.8)", deck)
        self.assertIn("Ven en 0 pwl(0 0 10n 1.8 0.001 1.8 0.00100001 0)", deck)
        self.assertIn("write fall.raw vd im clock vin vout charge en_pin", deck)
        self.assertEqual(pvt_record.stuck_enabled_check({"verdict": {"clock": "fail"}})["verdict"],
                         "incomplete")


class CollectionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.work = self.root / "work"
        self.c = pvt.condition("H")
        self.uid = pvt.key(self.c) + "_i0_t200"
        ac = json.loads((pvt.AC_RECORD / "summary.json").read_text())["margin"]["provenance"]
        self.common = {k: ac[k] for k in pvt.PROVENANCE}

    def job(self, name, deck, result):
        job = self.root / f"{name}-orbit"
        raw = job / "out" / self.uid / "out.raw"
        raw.parent.mkdir(parents=True)
        raw.write_text(result)
        (job / f"{self.uid}.spice").write_bytes(deck)
        digest = hashlib.sha256(deck).hexdigest()
        pvt.run.dump(job / "inputs.json", {"campaign": "orbit", "netlist_sha256": self.common["netlist_sha256"],
                                           "deck_sha256": {self.uid: digest}})
        pvt.run.dump(job / "meta.json", {self.uid: {"condition": self.c, "div": 200, "deck_sha256": digest}})
        env = {"remote": {"job_id": name, "worker_environment": {"pdk": {"stamp_text": self.common["pdk_stamp"]}}},
               "klt_version": self.common["klt_version"], "engine_version": self.common["engine_version"]}
        pvt.run.dump(job / "report.json", {"environment": env, "units": [{"id": self.uid, "deck_sha256": digest}]})
        return raw, {"job_id": name, "deck_sha256": digest}

    def test_same_id_different_inputs_are_isolated_and_a_failed_reduction_can_be_retried(self):
        _, first = self.job("one", b"first", "1")
        raw, second = self.job("two", b"second", "bad")
        selection = self.root / "selection.json"
        pvt.run.dump(selection, {self.uid: second})

        def read(unit, meta):
            return {"reading": int((unit / "out.raw").read_text())}

        with patch.dict(pvt.REDUCE, orbit=read), patch.object(pvt, "ProcessPoolExecutor", ThreadPoolExecutor):
            pvt.collect("orbit", self.root, self.work)
            self.assertEqual(len(list(self.work.glob("*.json"))), 2)
            with self.assertRaisesRegex(ValueError, "multiple reductions"):
                pvt.load_units(self.work)
            self.assertIn("error", pvt.load_units(self.work, selection)[self.uid])
            raw.write_text("2")
            pvt.collect("orbit", self.root, self.work)
        unit = pvt.load_units(self.work, selection)[self.uid]
        self.assertEqual((unit["reading"], pvt.input_ref(unit)), (2, second))
        pvt.run.dump(selection, {self.uid: first})
        self.assertEqual(pvt.load_units(self.work, selection)[self.uid]["reading"], 1)
        pvt.run.dump(selection, {self.uid: {**first, "deck_sha256": second["deck_sha256"]}})
        with self.assertRaisesRegex(ValueError, "selected inputs missing"):
            pvt.load_units(self.work, selection)

    def test_legacy_orbit_metadata_and_reported_waveform_match_the_deck(self):
        f, div, current = 24e6, 200, 0.001
        deck = self.root / "orbit.spice"
        raw = self.root / "out.raw"
        deck.write_text(f"Im xin xout sin(0 {current!r} {f!r})\ntran 1 2 0 {(1 / f) / div!r}\n")
        raw.write_bytes(b"waveform")
        digest = hashlib.sha256(raw.read_bytes()).hexdigest()
        meta = {"condition": self.c, "current_a": current, "div": div}
        pvt.verify_forced_input(deck, raw, meta, digest)
        for change in ({"current_a": 1.1 * current}, {"div": 400}):
            with self.assertRaisesRegex(ValueError, "metadata"):
                pvt.verify_forced_input(deck, raw, {**meta, **change}, digest)
        with self.assertRaisesRegex(ValueError, "waveform"):
            pvt.verify_forced_input(deck, raw, meta, "0" * 64)

    def test_record_rejects_mixed_or_unidentified_sources(self):
        self.work.mkdir()
        ref = {**self.common, "job_id": "j", "deck_sha256": "b" * 64}
        pvt.run.dump(self.work / "base.json", {"uid": "base", "provenance": ref})
        for changes in ({"netlist_sha256": "f" * 64}, {"pdk_stamp": "other"},
                        {"engine_version": "other"}, {"pdk_stamp": None}, {"deck_sha256": ""}):
            pvt.run.dump(self.work / "different.json", {"uid": "half", "provenance": {**ref, **changes}})
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                pvt_record.record(self.work, self.root / "record")

    def test_orbit_rejects_a_mixed_grid_and_records_selected_decks(self):
        c = self.c
        ref = {**self.common, "job_id": "j", "deck_sha256": "a" * 64}
        grid = [0.98, 1, 1.02]
        units = {f"{pvt.key(c)}_i{i}_t{div}": {
            "div": div, "current_a": current, "condition": c, "grid_a": grid, "provenance": ref}
            for i, current in enumerate(grid) for div in pvt.periodic.DIVS}
        with patch.object(pvt.periodic, "solve", return_value={}), \
             patch.object(pvt.periodic, "intervals", return_value={"ok": True}):
            result = pvt_record.orbit_of(c, units, None)
            self.assertTrue(result["ok"])
            self.assertEqual(set(result["inputs"]), set(units))
            self.assertTrue(all(value == pvt.input_ref(next(iter(units.values())))
                                for value in result["inputs"].values()))
            uid = f"{pvt.key(c)}_i1_t400"
            units[uid] = {**units[uid], "current_a": 1.01}
            self.assertIn("incompatible", pvt_record.orbit_of(c, units, None)["error"])



if __name__ == "__main__":
    unittest.main()
