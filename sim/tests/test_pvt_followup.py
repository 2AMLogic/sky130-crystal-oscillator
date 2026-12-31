"""Regression tests for the run-2 full-cycle and halved-step evidence."""
import csv
import gzip
import hashlib
import json
import math
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

RECORD = Path(__file__).resolve().parents[1] / "pierce/records/2026-12-31-04"
sys.path.insert(0, str(RECORD))
import campaign
import collect
import regrade
from campaign import pvt


class SettledDutyTests(unittest.TestCase):
    def suffix(self, *, bad=None, missing=None):
        t = [i / 200 for i in range(200 * 30)]
        im = [math.sin(math.tau * (x - 0.1)) for x in t]
        clk = []
        for x in t:
            period = int(x)
            high = 0.25 < x % 1 < (0.9 if period == bad else 0.75)
            clk.append(1.8 if high and period != missing else 0.0)
        wave = pvt.verdicts.Waveforms(t, im, im, clk, None, 1.8, t[-1], 0.005)
        return collect.duty_suffix(wave, pvt.verdicts.cycles(wave))

    def test_early_settled_bad_pulse_survives_a_clean_tail(self):
        s = self.suffix(bad=10)
        measurement = {"times": {"t_settled_s": 8.0}, "earliest_cycle_start_s": 7.0}
        self.assertEqual(regrade.grade.duty_from_suffix(s, measurement), "fail")
        self.assertEqual(regrade.grade.duty_from_suffix(s, {**measurement, "times": {"t_settled_s": 12.0}}), "incomplete")
        self.assertEqual(regrade.grade.duty_from_suffix(s, {"times": {"t_settled_s": 14.0},
                                                  "earliest_cycle_start_s": 13.0}), "pass")

    def test_missing_pulse_breaks_coverage(self):
        measurement = {"times": {"t_settled_s": 8.0}, "earliest_cycle_start_s": 7.0}
        self.assertEqual(regrade.grade.duty_from_suffix(self.suffix(), measurement), "pass")
        self.assertEqual(regrade.grade.duty_from_suffix(self.suffix(missing=14), measurement), "incomplete")


class FleetTests(unittest.TestCase):
    """A group goes to the fleet as ``klt sim`` requests and comes back bound to its decks."""

    def plans(self, group):
        for i in range(20):
            yield f"u{i:02d}", f"* deck {i}\nwrite tail.raw vd im clock\n", {"div": 200}

    def test_long_groups_hold_one_unit_per_worker_and_never_run_here(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(campaign, "plans", self.plans), \
                mock.patch.object(campaign.subprocess, "run", side_effect=AssertionError("local run")):
            jobs = campaign.write_jobs("frequency", Path(tmp))
            requests = [campaign.load(j / "request.json") for j in jobs]
        self.assertEqual([len(r["decks"]) for r in requests], [10, 10])
        for r in requests:
            self.assertEqual((r["backend"], r["batch"]), ("batch", pvt.run.SIMLONG_BATCH))
            self.assertEqual(r["decks"][0]["outputs"], ["tail.raw"])

    def test_returned_job_is_reduced_only_when_it_matches_its_inputs(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(campaign, "plans", self.plans):
            work, cache = Path(tmp) / "work", Path(tmp) / "cache"
            job = campaign.write_jobs("frequency", work, ["u00", "u01"])[0]
            meta = campaign.load(job / "meta.json")
            units = []
            for uid, m in meta.items():
                (job / "out" / uid).mkdir(parents=True)
                (job / "out" / uid / "tail.raw").write_bytes(b"x")
                units.append({"id": uid, "deck_sha256": m["deck_sha256"], "exit_code": int(uid == "u01"),
                              "output_sha256": {"tail.raw": hashlib.sha256(b"x").hexdigest()}})
            report = {"units": units, "environment": {"engine_version": "47", "remote": {
                "job_id": "klt-sim-test", "worker_environment": {"pdk": {"stamp_text": "stamp"}}}}}
            (job / "report.json").write_text(json.dumps(report))
            with mock.patch.object(collect.pvt, "find_pdk", return_value=SimpleNamespace(version="stamp")), \
                    mock.patch.object(collect, "measure", lambda path, group, uid, m, info: info):
                collect.collect_fleet(work, cache, ["frequency"])
                self.assertEqual([p.name for p in cache.rglob("*.gz")], ["u00.json.gz"])
                self.assertEqual(campaign.load(cache / "frequency/u00.json.gz")["job_id"], "klt-sim-test")
                report["environment"]["engine_version"] = "46"
                (job / "report.json").write_text(json.dumps(report))
                with self.assertRaisesRegex(ValueError, "simulator mismatch"):
                    collect.collect_fleet(work, cache, ["frequency"])


class RecordTests(unittest.TestCase):
    def test_repeat_cannot_cross_a_load_or_pad_condition(self):
        units = regrade.load(RECORD / "measurements.json.gz")
        coarse, fine = (units[f"lc0_t{d}"] for d in (200, 400))
        c = coarse["condition"]
        for change in ({"cl_pf": 8}, {"pad_xout": 1}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "incompatible repeat"):
                regrade.frequency(c, coarse, {**fine, "condition": {**c, **change}}, {})

    def test_replay_preserves_denominators_and_rejects_the_offset_clock(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            regrade.regrade(output, RECORD / "measurements.json.gz")
            for name in ("summary.json", "coverage.csv.gz", "startup-cases.json.gz", "standby-cases.json.gz"):
                actual, expected = ((d / name).read_bytes() for d in (output, RECORD))
                if name.endswith(".gz"):
                    actual, expected = gzip.decompress(actual), gzip.decompress(expected)
                self.assertEqual(actual, expected, name)
            summary = regrade.load(output / "summary.json")
            with gzip.open(output / "coverage.csv.gz", "rt") as stream:
                rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 4526 + 135)
        self.assertEqual(Counter(r["issue54_group"] for r in rows if r["issue54_group"]),
                         {"unbracketed": 57, "non-arrival": 2, "standby-pre-fall": 57,
                          "previously-unrun-passive": 4359})
        for row, totals in summary["rows"].items():
            self.assertEqual(Counter(r[row] for r in rows if r[row]), totals["counts"])
        self.assertTrue(all(r["reason"] and r["FREQ"] == "incomplete" for r in rows if not r["evidence"]))
        self.assertEqual(summary["scope"]["previously_unrun_passive"], 4359)
        self.assertEqual(len(summary["scope"]["standby"]), 57)
        self.assertEqual(len(summary["scope"]["unbracketed"]), 57)
        self.assertEqual(len(summary["scope"]["non_arrivals"]), 2)
        self.assertEqual(summary["coverage"]["startup_conditions_required"], 4526)
        self.assertEqual(summary["coverage"]["standby_required"], 135)
        self.assertEqual(summary["controls"]["LC +0 ppm"]["verdict"], "pass")
        fault = summary["controls"]["LC +200 ppm"]
        self.assertTrue(fault["agrees"] and all(fault["settled_windows"]))
        self.assertGreater(fault["frequency_interval_ppm"][0], 100)
        self.assertEqual(fault["verdict"], "fail")

    def test_native_cycles_resolve_both_historical_non_arrivals(self):
        summary = regrade.load(RECORD / "summary.json")
        cases = regrade.load(RECORD / "startup-cases.json.gz")
        comparisons = summary["arrival_comparisons"]
        missed = summary["scope"]["non_arrivals"]
        self.assertEqual(set(comparisons), set(missed) | set(summary["export_envelope_misses"]))
        for uid in missed:
            result = comparisons[uid]
            with self.subTest(uid=uid):
                diagnostic = result["archived_reference_diagnostic"]
                self.assertFalse(diagnostic["linearized_tail"]["arrives"])
                self.assertTrue(diagnostic["tail_cycles"]["arrives"])
                self.assertTrue(result["local_reference"]["tail_cycles"]["arrives"])
                self.assertEqual([cases[uid]["verdict"][k] for k in ("DRIVE", "START", "DUTY / LEVEL")],
                                 ["pass", "pass", "pass"])

    def test_every_export_envelope_miss_is_disclosed_and_graded_on_native_cycles(self):
        summary = regrade.load(RECORD / "summary.json")
        units = regrade.load(RECORD / "measurements.json.gz")
        misses = summary["export_envelope_misses"]
        self.assertEqual([u.rsplit("_", 1)[1] for u in misses], ["p11", "p31"])
        for uid in misses:
            with self.subTest(uid=uid):
                local = summary["arrival_comparisons"][uid]["local_reference"]
                self.assertFalse(local["linearized_tail"]["arrives"])
                self.assertTrue(local["tail_cycles"]["arrives"])
                unit = units[uid]
                # The shared grader alone gives the recorded verdict.
                case = regrade.grade.grade_case(unit["condition"], units)
                self.assertEqual(case["verdict"]["START"], "pass")
                # Timing that does not end on the native cycles is refused.
                times = unit["startup_measurement"]["times"]
                moved = dict(times, record_end_s=unit["linearized_tail"]["last_cycle_end_s"])
                forged = dict(unit, startup_measurement=dict(unit["startup_measurement"], times=moved))
                with self.assertRaisesRegex(ValueError, "solver-point cycles"):
                    regrade.grade.grade_case(unit["condition"], {**units, uid: forged})

    def test_recentered_grids_bind_six_points_to_each_formerly_unbracketed_case(self):
        summary = regrade.load(RECORD / "summary.json")
        cases = regrade.load(RECORD / "startup-cases.json.gz")
        self.assertEqual(summary["unbracketed_followup"], {"agree": 57})
        for uid in summary["scope"]["unbracketed"]:
            case = cases[uid]
            with self.subTest(uid=uid):
                self.assertTrue(case["orbit_pair"]["agrees"])
                self.assertEqual(set(case["orbit_inputs"]),
                                 {f"{uid}_i{i}_t{div}" for i in range(3) for div in (200, 400)})
                if case["verdict"]["START"] == "incomplete":
                    self.assertTrue(case["reason"])

    def test_selected_clock_intervals_include_the_repeat_and_both_crossings(self):
        pairs = regrade.load(RECORD / "summary.json")["frequency_pairs"]
        self.assertEqual(set(pairs), {f"{x}_{where}" for x in "NHS" for where in ("typical", "worst")})
        for name, pair in pairs.items():
            with self.subTest(selection=name):
                self.assertEqual(pair["settled_windows"], [True, True])
                self.assertEqual(pair["verdict"], "pass")
                step = max(abs(v) for v in pair["difference_interval_ppm"])
                self.assertLessEqual(step, 10)
                minimum_widths = [(1e6 + e) * u / (1e6 + u)
                                  for e, u in zip(pair["corrected_ppm"], pair["crossing_bounds_ppm"])]
                self.assertGreaterEqual(step, sum(minimum_widths))
                lo, hi = pair["fine_bounds_ppm"]
                self.assertEqual(pair["frequency_interval_ppm"], [lo - step, hi + step])

    def test_unfinished_repeats_have_a_reason_and_supply_no_measurements(self):
        partial = regrade.load(RECORD / "partial-runs.json")["unfinished"]
        units = regrade.load(RECORD / "measurements.json.gz")
        self.assertTrue(partial.keys().isdisjoint(units))
        cases = {**regrade.load(RECORD / "startup-cases.json.gz"),
                 **regrade.load(RECORD / "standby-cases.json.gz")}
        for uid, attempt in partial.items():
            with self.subTest(uid=uid):
                self.assertEqual(cases[uid]["partial_run"], attempt)
                self.assertIn("cutoff", cases[uid]["reason"])


if __name__ == "__main__":
    unittest.main()
