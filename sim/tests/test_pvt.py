"""Run 2 campaign: case selection, graders and must-fail controls. No PDK."""

import gzip
import hashlib
import json
import math
import runpy
import struct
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
        reading = {"complete": True, "corrected_error_ppm": 0, "raw_error_ppm": 0, "step_shift_ppm": -15,
                   "f_uncertainty_ppm": 8.0}
        self.assertFalse(pvt_record.pair_agrees(reading, reading)["agrees"])
        fine = {**reading, "f_uncertainty_ppm": 4.0}
        self.assertTrue(pvt_record.pair_agrees(fine, fine)["agrees"])

    def test_a_row_passes_only_with_every_case(self):
        self.assertEqual(pvt_record.overall(["pass", "incomplete"]), "incomplete")
        self.assertEqual(pvt_record.overall(["incomplete", "fail"]), "fail")
        self.assertEqual(pvt_record.overall([]), "incomplete")

    def test_coverage_uses_required_conditions_when_entire_results_are_absent(self):
        controls = pvt_record.coverage_controls()
        supply = controls["coverage without 1.62 V"]
        self.assertEqual((supply["required"], supply["not_run"], supply["counts"]),
                         (135, 45, {"pass": 90, "incomplete": 45}))
        required = {pvt.key(c): c for c in pvt.startup_cases() + pvt.passive_rows()}
        for f in (16, 32):
            with self.subTest(f=f):
                row = controls[f"coverage without {f} MHz"]
                missing = sum(c["f_mhz"] == f for c in required.values())
                self.assertEqual((row["required"], row["not_run"]), (4481, missing))
                self.assertEqual(row["counts"], {"pass": 4481 - missing, "incomplete": missing})

    def test_complete_supplied_coverage_passes_and_failures_take_precedence(self):
        c = pvt.condition("N")
        uid = pvt.key(c)
        cases = {uid: {"evidence": uid, "verdict": dict.fromkeys(pvt_record.startup_rows(c), "pass")}}
        standby = {key: {"evidence": key, "verdict": "pass"} for key in pvt.standby_cases()}
        rows = pvt_record.summarize({uid: c}, {}, cases, standby)["rows"]
        self.assertTrue(all(row["verdict"] == "pass" for row in rows.values()))
        failed = {uid: {**cases[uid], "record_problem": "failed simulator unit"}}
        self.assertEqual(pvt_record.summarize({uid: c}, {}, failed, standby)["rows"]["SUPPLY / EN"]["verdict"],
                         "incomplete")
        standby.popitem()
        next(iter(standby.values()))["verdict"] = "fail"
        supply = pvt_record.summarize({uid: c}, {}, cases, standby)["rows"]["SUPPLY / EN"]
        self.assertEqual(supply["verdict"], "fail")
        self.assertEqual(supply["counts"], {"pass": 133, "fail": 1, "incomplete": 1})

    def test_measured_steps_recover_the_out_of_spec_frequency(self):
        result = pvt_record.frequency_control(-120)
        self.assertEqual(result["settled_windows"], {"base": True, "half": True})
        self.assertAlmostEqual(result["base_corrected_ppm"], -120, delta=0.2)
        self.assertAlmostEqual(result["half_corrected_ppm"], -120, delta=0.01)
        self.assertEqual(result["verdict"], "fail")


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

    def test_native_arrival_and_unresolved_exported_timing(self):
        t = [i / (24e6 * 64) for i in range(300 * 64)]
        im = [math.sin(math.tau * x * 24e6 - 0.3) for x in t]
        native = {"time": t, "im": im, "vd": im, "clock": [1.8 if x > 0 else 0. for x in im],
                  "charge": [0.] * len(t)}
        exported = {**native, "vd": [1.02 * x for x in im]}
        meta = {"condition": self.c, "div": 64, "stop_s": t[-1], "esr_ohm": None}
        unit = pvt.start_unit(Path("."), meta, lambda path: native if path.name == "tail.raw" else exported)
        reference = {"irms_a": [math.sqrt(0.5)] * 2, "vpp_v": [2.] * 2,
                     "drive_w": [1e-6] * 2, "i_supply_a": [1e-4] * 2}
        self.assertTrue(pvt.periodic.arrives(pvt_record.trace_of(unit), reference))
        self.assertFalse(pvt.periodic.arrives(pvt_record.trace_of({"tail_cycles": unit["linearized_tail"]}), reference))
        orbit = {"inputs": {}, "pair": {"agrees": True}, "reached": {"arrives": True},
                 "interval": reference, "verdict": {"drive": "pass"}}
        unit.update(meta, provenance={"job_id": "synthetic", "deck_sha256": "0" * 64})
        with patch.object(pvt_record, "orbit_of", return_value=orbit):
            case = pvt_record.grade_case(self.c, {self.uid: unit})
        self.assertEqual(case["verdict"]["DRIVE"], "pass")
        self.assertEqual(case["verdict"]["START"], "incomplete")
        self.assertIn("linearized timing envelope", case["reason"])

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

    def test_missing_pulse_before_last_256_cycles_fails_crystal(self):
        t = [i / (24e6 * 64) for i in range(300 * 64)]
        im = [math.sin(2 * math.pi * x * 24e6 - 0.3) for x in t]
        clk = [1.8 if y > 0 and i // 64 != 20 else 0 for i, y in enumerate(im)]
        clock = pvt.clock_reading({"time": t, "im": im, "clock": clk}, self.c, 64)
        self.assertTrue(clock["one_per_cycle"])
        self.assertFalse(clock["window_one_per_cycle"])
        self.assertEqual(pvt_record.grade_crystal(clock), "fail")

    def test_short_clock_window_preserves_independent_start_and_drive(self):
        data = json.loads((pvt.AC_RECORD / "orbit.json").read_text())
        grid = data["crystals"]["H"]
        reference = grid["interval"]
        tail = {"reaches_end": True, "count": 300, "clock": None,
                "irms": reference["irms_a"], "vpp": reference["vpp_v"]}
        pairs = [grid["orbit"][f"T/{d}"] for d in pvt.periodic.DIVS]

        def solved(c, units, trace):
            return {**pvt.periodic.intervals("H", *pairs, trace), "inputs": {}}

        unit = {"condition": self.c, "tail_cycles": tail, "i_supply_tail_a": 0,
                "provenance": {"job_id": "j", "deck_sha256": "a" * 64},
                "cycles": [[i / 24e6, tail["vpp"][0], tail["irms"][0]] for i in range(1, 301)]}
        with patch.object(pvt_record, "orbit_of", side_effect=solved):
            for clock in ({"clock": {"periods": 200, "complete": False}}, {"tail_problem": "truncated tail"}):
                case = pvt_record.grade_case(self.c, {self.uid: {**unit, **clock}})
                self.assertEqual(case["verdict"], {"START": "pass", "DRIVE": "pass", "CRYSTAL": "incomplete",
                                                    "FREQ": "incomplete", "DUTY / LEVEL": "incomplete"})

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
             patch.object(pvt_record, "frequency_pair", side_effect=lambda c, *_: {
                 "agrees": True, "condition": c, "step_bound_ppm": 2}):
            pairs = pvt_record.grade_frequencies(required, cases, {})
        self.assertEqual(pairs["H_worst"]["condition"], off)
        self.assertEqual(cases[pvt.key(slow)]["verdict"]["FREQ"], "incomplete")
        self.assertEqual(cases[self.uid]["verdict"]["FREQ"], "pass")
        self.assertEqual(cases[pvt.key(off)]["verdict"]["FREQ"], "incomplete")

    def test_fine_frequency_and_repeat_bound_enter_the_spec_limit(self):
        base = pvt_record._frequency_unit(self.c, 96, 100, 108)
        half = pvt_record._frequency_unit(self.c, 104, 200, 299)
        interval = {"irms_a": [math.sqrt(0.5)] * 2, "vpp_v": [2.0] * 2}
        case = {"clock": base["clock"], "settled_clock_window": True, "verdict": {"FREQ": "incomplete"},
                "orbit": interval, "orbit_pair": {"agrees": True}}
        pairs = pvt_record.grade_frequencies({self.uid: self.c}, {self.uid: case},
                                             {self.uid: base, "half_" + self.uid: half})
        self.assertTrue(pairs["H_typical"]["agrees"])
        lo, hi = case["frequency_interval_ppm"]
        self.assertLess(lo, 100)
        self.assertGreater(hi, 104)
        self.assertEqual(case["verdict"]["FREQ"], "incomplete")

    def test_s_has_only_frequency_even_with_a_measured_clock(self):
        c = pvt.condition("S")
        uid = pvt.key(c)
        unit = {"clock": self.clock, "condition": c, "tail_cycles": self.tail,
                "i_supply_tail_a": 1e-4, "provenance": {"job_id": "x", "deck_sha256": "f" * 64}}
        case = pvt_record.grade_case(c, {uid: unit})
        self.assertEqual(case["verdict"], {"FREQ": "incomplete"})
        self.assertTrue(case["clock"]["one_per_cycle"])


class StandbyWindowTests(unittest.TestCase):
    def standby_traces(self):
        c, off = pvt.condition("H"), 1.7e-3
        period = 1 / 24e6
        step = period / pvt.STANDBY_DIV
        t = [off + i * step for i in range(-12 * 24 * pvt.STANDBY_DIV, 112 * 24 * pvt.STANDBY_DIV)]
        im = [math.sin((x - off) * 2 * math.pi / period + 0.4) for x in t]
        fall = {"time": t, "im": im, "vd": im, "clock": [0] * len(t), "charge": [0] * len(t)}
        start = off + pvt.t_q(pvt.xtal(c))
        w = [start + i * step for i in range(-pvt.STANDBY_DIV, 101 * 24 * pvt.STANDBY_DIV)]
        window = {"time": w, "charge": [0] * len(w), "vin": [0] * len(w), "vout": [0] * len(w)}
        meta = {"condition": c, "run": "quiet", "t_off_s": off, "div": pvt.STANDBY_DIV,
                "provenance": {"job_id": "j", "deck_sha256": "a" * 64}}
        return meta, fall, window

    def test_good_amplitudes_before_a_gap_do_not_establish_continuity(self):
        meta, fall, window = self.standby_traces()
        c, off = meta["condition"], meta["t_off_s"]
        uid = "quiet_" + pvt.key(c)

        def figures(live):
            im = [y if live(x) else 0 for x, y in zip(fall["time"], fall["im"])]
            return pvt.standby_figures({**fall, "im": im, "vd": im}, window, meta)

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

    def test_standby_gaps_and_invalid_samples_cannot_hide_violations(self):
        meta, fall, window = self.standby_traces()
        off = meta["t_off_s"]

        def checks(fall, window):
            return pvt.grade_standby(pvt.standby_figures(fall, window, meta), 1.8, None)

        def remove(w, a, b):
            return {k: [v for t, v in zip(w["time"], values) if not a < t < b]
                    for k, values in w.items()}

        fall["clock"][min(range(len(fall["time"])), key=lambda i: abs(fall["time"][i] - off - 55e-6))] = 1.8
        window["vin"][len(window["time"]) // 2] = 1.8
        self.assertEqual(checks(fall, window), {"clock": "fail", "pins": "fail"})
        missing = remove(fall, off + 30e-6, off + 90e-6)
        self.assertEqual(checks(missing, window), {"clock": "incomplete", "pins": "fail"})
        start = off + pvt.t_q(pvt.xtal(meta["condition"]))
        missing = remove(window, start + 30e-6, start + 90e-6)
        self.assertEqual(checks(fall, missing), {"clock": "fail", "pins": "incomplete"})
        window["vin"][len(window["time"]) // 2] = math.nan
        self.assertEqual(checks(fall, window)["pins"], "incomplete")
        fall["time"][100] = fall["time"][99]
        self.assertEqual(checks(fall, window)["clock"], "incomplete")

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

    def job(self, name, deck, outputs, *, kind="orbit", uid=None, meta=None, status="pass"):
        uid = uid or self.uid
        job = self.root / f"{name}-{kind}"
        unit = job / "out" / uid
        unit.mkdir(parents=True, exist_ok=True)
        for filename, data in outputs.items():
            (unit / filename).write_bytes(data)
        (job / f"{uid}.spice").write_bytes(deck)
        digest = hashlib.sha256(deck).hexdigest()
        pvt.run.dump(job / "inputs.json", {"campaign": kind, "netlist_sha256": self.common["netlist_sha256"],
                                           "deck_sha256": {uid: digest}})
        pvt.run.dump(job / "meta.json", {uid: {"condition": self.c, "div": 200, "deck_sha256": digest,
                                                **(meta or {})}})
        env = {"remote": {"job_id": name, "worker_environment": {"pdk": {"stamp_text": self.common["pdk_stamp"]}}},
               "klt_version": self.common["klt_version"], "engine_version": self.common["engine_version"]}
        result = {"id": uid, "deck_sha256": digest, "status": status,
                  "output_sha256": {k: hashlib.sha256(v).hexdigest() for k, v in outputs.items()}}
        pvt.run.dump(job / "report.json", {"environment": env, "units": [result]})
        return unit, {"job_id": name, "deck_sha256": digest}

    def test_same_id_different_inputs_are_isolated_and_a_failed_reduction_can_be_retried(self):
        _, first = self.job("one", b"first", {"out.raw": b"1"})
        second_dir, second = self.job("two", b"second", {"out.raw": b"2"})
        selection = self.root / "selection.json"
        pvt.run.dump(selection, {self.uid: second})

        def read(unit, meta, read_raw):
            return {"reading": int((unit / "out.raw").read_text())}

        with patch.dict(pvt.REDUCE, orbit=read), patch.object(pvt, "ProcessPoolExecutor", ThreadPoolExecutor):
            def interrupted(unit, meta, read_raw):
                if unit == second_dir:
                    raise ValueError("interrupted reduction")
                return read(unit, meta, read_raw)

            with patch.dict(pvt.REDUCE, orbit=interrupted):
                pvt.collect("orbit", self.root, self.work)
            self.assertEqual(len(list(self.work.glob("*.json"))), 2)
            with self.assertRaisesRegex(ValueError, "multiple reductions"):
                pvt.load_units(self.work)
            self.assertIn("error", pvt.load_units(self.work, selection)[self.uid])
            pvt.collect("orbit", self.root, self.work)
        unit = pvt.load_units(self.work, selection)[self.uid]
        self.assertEqual((unit["reading"], pvt.input_ref(unit)), (2, second))
        pvt.run.dump(selection, {self.uid: first})
        self.assertEqual(pvt.load_units(self.work, selection)[self.uid]["reading"], 1)
        pvt.run.dump(selection, {self.uid: {**first, "deck_sha256": second["deck_sha256"]}})
        with self.assertRaisesRegex(ValueError, "selected inputs missing"):
            pvt.load_units(self.work, selection)

    def test_legacy_orbit_metadata_matches_the_deck(self):
        f, div, current = 24e6, 200, 0.001
        deck = self.root / "orbit.spice"
        deck.write_text(f"Im xin xout sin(0 {current!r} {f!r})\ntran 1 2 0 {(1 / f) / div!r}\n")
        meta = {"condition": self.c, "current_a": current, "div": div}
        pvt.verify_forced_input(deck, meta)
        for change in ({"current_a": 1.1 * current}, {"div": 400}):
            with self.assertRaisesRegex(ValueError, "metadata"):
                pvt.verify_forced_input(deck, {**meta, **change})

    @staticmethod
    def raw(trace):
        names = list(trace)
        header = [f"No. Variables: {len(names)}", f"No. Points: {len(trace['time'])}", "Variables:"]
        header.extend(f"{i} {name} voltage" for i, name in enumerate(names))
        row = struct.Struct(f"={len(names)}d")
        return ("\n".join(header) + "\nBinary:\n").encode() + b"".join(
            row.pack(*point) for point in zip(*trace.values()))

    def test_startup_recollection_rejects_swapped_tail_and_failed_simulations(self):
        uid = pvt.key(self.c)
        t = [i / (24e6 * 32) for i in range(300 * 32)]
        im = [math.sin(2 * math.pi * x * 24e6 - 0.3) for x in t]
        clk = [1.8 if x > 0 else 0 for x in im]
        trace = {"time": t, "im": im, "vd": im, "clock": clk, "charge": [0] * len(t)}
        clean = self.raw(trace)
        bad_pulse = self.raw({**trace, "clock": [v if i // 32 != 20 else 0 for i, v in enumerate(clk)]})
        outputs = {"out.raw": clean, "tail.raw": bad_pulse}
        meta = {"stop_s": t[-1], "esr_ohm": None, "div": 32}
        unit, _ = self.job("startup", b"deck", outputs, kind="start", uid=uid, meta=meta)

        def collect():
            pvt.collect("start", self.root, self.work)
            return pvt.load_units(self.work)

        self.assertEqual(pvt_record.grade_case(self.c, collect())["verdict"]["CRYSTAL"], "fail")
        (unit / "tail.raw").write_bytes(clean)
        swapped = collect()
        self.assertIn("tail.raw: waveform differs", swapped[uid]["error"])
        self.assertEqual(pvt_record.grade_case(self.c, swapped)["verdict"]["CRYSTAL"], "incomplete")
        self.job("startup", b"deck", outputs, kind="start", uid=uid, meta=meta, status="fail")
        self.assertIn("unit status: fail", collect()[uid]["error"])

    def test_output_digest_required_for_every_standby_waveform(self):
        uid = "quiet_" + pvt.key(self.c)
        raw = self.raw({"time": [0, 1], "clock": [0, 1.8]})
        outputs = {"fall.raw": raw, "window.raw": raw}
        meta = {"run": "quiet", "pin": None, "t_off_s": 0.001}
        unit, _ = self.job("standby", b"deck", outputs, kind="standby", uid=uid, meta=meta)
        for name in outputs:
            with self.subTest(name=name):
                (unit / name).write_bytes(raw + b"modified")
                pvt.collect("standby", self.root, self.work)
                self.assertIn(f"{name}: waveform differs", pvt.load_units(self.work)[uid]["error"])
                (unit / name).write_bytes(raw)
        report = unit.parent.parent / "report.json"
        receipt = json.loads(report.read_text())
        del receipt["units"][0]["output_sha256"]["window.raw"]
        pvt.run.dump(report, receipt)
        pvt.collect("standby", self.root, self.work)
        self.assertIn("window.raw: missing waveform digest", pvt.load_units(self.work)[uid]["error"])

    def test_forced_orbit_and_scan_reduce_only_reported_bytes(self):
        for kind in ("orbit", "scan"):
            with self.subTest(kind=kind):
                work = self.root / ("reduced-" + kind)
                unit, _ = self.job("forced", b"deck", {"out.raw": b"recorded"}, kind=kind)
                (unit / "out.raw").write_bytes(b"replacement")
                pvt.collect(kind, self.root, work)
                self.assertIn("out.raw: waveform differs", pvt.load_units(work)[self.uid]["error"])

    def test_record_rejects_mixed_or_unidentified_sources(self):
        self.work.mkdir()
        ref = {**self.common, "job_id": "j", "deck_sha256": "b" * 64,
               "unit_status": "pass", "output_sha256": {"out.raw": "a" * 64}}
        pvt.run.dump(self.work / "base.json", {"uid": "base", "kind": "orbit", "provenance": ref})
        for changes in ({"netlist_sha256": "f" * 64}, {"pdk_stamp": "other"},
                        {"engine_version": "other"}, {"pdk_stamp": None}, {"deck_sha256": ""},
                        {"unit_status": None}, {"output_sha256": {}}):
            pvt.run.dump(self.work / "different.json", {"uid": "half", "kind": "orbit",
                                                        "provenance": {**ref, **changes}})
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

class ArchiveTests(unittest.TestCase):
    def test_archived_clock_observations_need_their_own_job_model_revision(self):
        record = pvt.AC_RECORD.parent / "2026-12-31-03"
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            runpy.run_path(str(record / "regrade.py"))["main"](output)
            with gzip.open(output / "startup-cases.json.gz", "rt") as f:
                cases = json.load(f)
            summary = json.loads((output / "summary.json").read_text())
        clocks = [c for c in cases.values() if "CRYSTAL" in c["verdict"]]
        self.assertEqual(len(clocks), 122)
        jobs = {c["input"]["job_id"] for c in clocks}
        self.assertEqual(len(jobs), 9)
        self.assertTrue(jobs.isdisjoint(summary["job_provenance"]))
        self.assertTrue(all(c["observed_crystal"] == "pass" and c["verdict"]["CRYSTAL"] == "incomplete"
                            for c in clocks))
        for row in ("DRIVE", "START"):
            verified = [c for c in clocks if c["verdict"][row] == "pass"]
            self.assertEqual(len(verified), 2)
            self.assertTrue(all(c["drive_start_input"]["job_id"] in summary["job_provenance"] for c in verified))


if __name__ == "__main__":
    unittest.main()
