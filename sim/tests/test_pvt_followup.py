"""Regression tests for the run-2 full-cycle and halved-step evidence."""
import csv
import gzip
import hashlib
import io
import math
import sys
import tempfile
import unittest
from array import array
from collections import Counter
from contextlib import redirect_stderr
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


def returned_job(job, waveform, *, job_id="klt-sim-test", stamp="stamp"):
    """A passing fleet report with one valid, single-sample rawfile per unit."""
    raw = b"No. Variables: 1\nNo. Points: 1\nVariables:\n0 time time\nBinary:\n" + bytes(8)
    digest = hashlib.sha256(raw).hexdigest()
    units = []
    for uid, meta in campaign.load(job / "meta.json").items():
        path = job / "out" / uid / waveform
        path.parent.mkdir(parents=True)
        path.write_bytes(raw)
        units.append({"id": uid, "deck_sha256": meta["deck_sha256"], "status": "pass",
                      "exit_code": 0, "output_sha256": {waveform: digest}})
    return {"units": units, "environment": {"engine_version": "47", "remote": {
        "job_id": job_id, "worker_environment": {"pdk": {"stamp_text": stamp}}}}}


class FleetTests(unittest.TestCase):
    """A group goes to the fleet as ``klt sim`` requests and comes back bound to its decks."""

    def plans(self, group, work=None):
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
            report = returned_job(job, "tail.raw")
            report["units"][1]["exit_code"] = 1
            pvt.run.dump(job / "report.json", report)
            with mock.patch.object(collect.pvt, "find_pdk", return_value=SimpleNamespace(version="stamp")), \
                    mock.patch.object(collect, "clock_unit", return_value={"reading": 1}):
                collect.collect_fleet(work, cache, ["frequency"])
                self.assertEqual([p.name for p in cache.rglob("*.gz")], ["u00.json.gz"])
                info = campaign.load(cache / "frequency/u00.json.gz")["provenance"]
                self.assertEqual((info["job_id"], info["unit_status"]), ("klt-sim-test", "pass"))
                report["environment"]["engine_version"] = "46"
                pvt.run.dump(job / "report.json", report)
                with self.assertRaisesRegex(ValueError, "simulator mismatch"):
                    collect.collect_fleet(work, cache, ["frequency"])

    def test_short_waveform_preserves_the_unit_and_the_next_clock_reading(self):
        c = pvt.condition("H")
        period = 1 / (c["f_mhz"] * 1e6)
        ids = ["lc200_t200", "lc200_t400"]
        stamp = campaign.load(campaign.SOURCE / "summary.json")["provenance"]["pdk_stamp"]
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(pvt, "find_pdk", return_value=SimpleNamespace(version=stamp)):
            work = Path(tmp)
            cache = work / "reductions"
            job, = campaign.write_jobs("clock-control", work, ids)
            report = returned_job(job, "tail.raw", stamp=stamp)
            self.assertEqual([u["id"] for u in report["units"]], ids)
            for receipt, div, cycles in zip(report["units"], (200, 400), (250, 500)):
                samples = div + 1
                points = cycles * samples + 1
                values = array("d")
                for i in range(points):
                    t = i * period / samples
                    phase = (t / period * 1.0002) % 1
                    signal = math.sin(math.tau * phase)
                    clock = c["vdd"] if 0.25 < phase < 0.75 else 0.0
                    values.extend((t, signal, signal, clock))
                raw = (f"No. Variables: 4\nNo. Points: {points}\n"
                       "Variables:\n0 time time\n1 vd voltage\n2 im current\n3 clock voltage\n"
                       "Binary:\n").encode() + values.tobytes()
                (job / "out" / receipt["id"] / "tail.raw").write_bytes(raw)
                receipt["output_sha256"]["tail.raw"] = hashlib.sha256(raw).hexdigest()
            pvt.run.dump(job / "report.json", report)
            collect.collect_fleet(work, cache, ["clock-control"])

            output = work / "record"
            regrade.pack(cache, output)
            units = campaign.load(output / "measurements.json.gz")
            self.assertEqual(set(units), set(ids))
            short, complete = (units[uid] for uid in ids)
            self.assertIn("short of", short["record_problem"])
            self.assertEqual(short["provenance"]["output_sha256"], report["units"][0]["output_sha256"])
            self.assertNotIn("clock", short)
            self.assertTrue(complete["clock"]["complete"])
            self.assertAlmostEqual(complete["clock"]["corrected_error_ppm"], 200, delta=25)
            summary = campaign.load(output / "summary.json")
            self.assertEqual(summary["waveform_problems"][ids[0]], {
                "kind": "clock-control", "input": pvt.input_ref(short), "reason": short["record_problem"]})
            pair = summary["controls"]["LC +200 ppm"]
            self.assertEqual(pair["verdict"], "incomplete")
            self.assertIn(short["record_problem"], pair["reason"])
            self.assertEqual(pair["corrected_ppm"], [None, complete["clock"]["corrected_error_ppm"]])

    def test_failed_or_unverifiable_fleet_units_never_enter_the_cache(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(campaign, "plans", self.plans), \
                mock.patch.object(pvt, "find_pdk", return_value=SimpleNamespace(version="stamp")), \
                mock.patch.object(collect, "clock_unit") as measure:
            work, cache = Path(tmp) / "work", Path(tmp) / "cache"
            job = campaign.write_jobs("frequency", work, ["u00"])[0]
            report = returned_job(job, "tail.raw")
            good, = report["units"]
            for change in ({"status": "error"}, {"status": None}, {"timed_out": True},
                           {"output_sha256": {}}, {"output_sha256": {"tail.raw": None}},
                           {"output_sha256": {"tail.raw": "bad"}}):
                with self.subTest(change=change):
                    pvt.run.dump(job / "report.json", {**report, "units": [{**good, **change}]})
                    collect.collect_fleet(work, cache, ["frequency"])
                    measure.assert_not_called()
                    self.assertFalse(list(cache.rglob("*.gz")))
            (job / "out/u00/tail.raw").write_bytes(b"changed")
            pvt.run.dump(job / "report.json", report)
            with self.assertRaisesRegex(ValueError, "tail.raw: waveform differs"):
                collect.collect_fleet(work, cache, ["frequency"])
            measure.assert_not_called()
            self.assertFalse(list(cache.rglob("*.gz")))

    def test_recollecting_a_unit_never_overwrites_a_conflicting_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            first = {"uid": "u00", "kind": "clock-control", "reading": 1, "provenance": {
                "job_id": "klt-sim-first", "deck_sha256": "a" * 64, "output_sha256": {"tail.raw": "b" * 64}}}

            def store(unit):
                collect.store(cache, "clock-control", "u00", unit)

            store(first)
            target = cache / "clock-control/u00.json.gz"
            original = target.read_bytes()
            store(first)
            for change in ({"job_id": "klt-sim-next"}, {"deck_sha256": "c" * 64},
                           {"output_sha256": {"tail.raw": "d" * 64}}):
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, "conflicting reduction"):
                    store({**first, "reading": 2, "provenance": {**first["provenance"], **change}})
                self.assertEqual(target.read_bytes(), original)


class RecordTests(unittest.TestCase):
    def test_pack_requires_a_separate_output_and_a_nonempty_valid_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            cache = work / "reductions"
            out = work / "record"
            published = work / "published"
            published.mkdir()
            original = (RECORD / "measurements.json.gz").read_bytes()
            archive = published / "measurements.json.gz"
            archive.write_bytes(original)
            alias = work / "alias"
            alias.symlink_to(published, target_is_directory=True)

            def pack(*args):
                argv = ["regrade.py", "--pack", str(cache), *args]
                with mock.patch.object(sys, "argv", argv), redirect_stderr(io.StringIO()) as stderr, \
                        self.assertRaises(SystemExit) as exit_status:
                    regrade.main()
                self.assertNotEqual(exit_status.exception.code, 0)
                return stderr.getvalue()

            with mock.patch.object(regrade, "HERE", published):
                self.assertIn("--pack requires --out", pack())
                self.assertIn("separate", pack("--out", str(alias)))
            self.assertEqual(archive.read_bytes(), original)
            self.assertIn("cache is not a directory", pack("--out", str(out)))
            self.assertFalse(out.exists())
            cache.mkdir()
            self.assertIn("cache is empty", pack("--out", str(out)))
            self.assertFalse(out.exists())

            unit = campaign.load(RECORD / "measurements.json.gz")["lc200_t200"]
            unit["provenance"]["engine_version"] = "wrong-engine"
            pvt.run.dump(cache / "clock-control/lc200_t200.json.gz", unit)
            out.mkdir()
            self.assertIn("incompatible unit identity, condition or provenance", pack("--out", str(out)))
            self.assertEqual(list(out.iterdir()), [])
            self.assertEqual(list(work.glob(".pack-*")), [])

    def test_every_waveform_used_by_the_reducer_requires_its_own_digest(self):
        required = {"startup": ("out.raw", "tail.raw", "solver.raw"), "passive": ("out.raw", "tail.raw", "solver.raw"),
                    "standby": ("fall.raw", "window.raw"), "orbit": ("out.raw",), "passive-orbit": ("out.raw",),
                    "control": ("out.raw",), "frequency": ("tail.raw",), "clock-control": ("tail.raw",)}
        units = {u["kind"]: u for u in regrade.load(RECORD / "measurements.json.gz").values()}
        for kind, names in required.items():
            unit = units[kind]
            receipt = dict(unit["provenance"], job_id="klt-sim-repeat", unit_status="pass")
            for name in names:
                with self.subTest(group=kind, waveform=name), self.assertRaisesRegex(ValueError, name):
                    hashes = {**receipt["output_sha256"], name: None}
                    campaign.check_receipt(kind, unit, {**receipt, "output_sha256": hashes})
        clock = units["frequency"]
        clock["provenance"]["job_id"] = "klt-sim-old-cache"
        with self.assertRaisesRegex(ValueError, "unit status"):
            regrade.verify_measurements({clock["uid"]: clock})

    def test_fleet_passive_repeat_binds_the_generated_grid_to_its_own_trial(self):
        archive = regrade.load(RECORD / "measurements.json.gz")
        trials = {uid: u for uid, u in archive.items() if u["kind"] == "passive"}
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            cache = work / "reductions"
            for uid, trial in trials.items():
                trial["provenance"].update(job_id="klt-sim-trials", unit_status="pass")
                # A fresh measurement, including a slightly different search current.
                trial["provenance"]["output_sha256"]["tail.raw"] = "d" * 64
                amplitude = trial["clock"]["window_amplitude"]
                amplitude["irms_a"] = [i * 1.000001 for i in amplitude["irms_a"]]
                times = trial.pop("startup_measurement")["times"]
                trial["cycles"] = [[times["record_end_s"], times["tail_vpp_v"], times["tail_irms_a"]]]
                pvt.run.dump(cache / "passive" / (uid + ".json.gz"), trial)
            collect.passive_seeds(cache, work / "passive-seeds.json")
            pdk = SimpleNamespace(version=trial["provenance"]["pdk_stamp"])
            with mock.patch.object(pvt, "find_pdk", return_value=pdk), \
                    mock.patch.object(pvt, "circuit", return_value=["* test circuit"]):
                job, = campaign.write_jobs("passive-orbit", work)
            meta = campaign.load(job / "meta.json")
            self.assertEqual(len(meta), 24)
            for uid, point in meta.items():
                self.assertNotEqual(point["grid_a"], archive[uid]["grid_a"])
                self.assertIn(f"Im xin xout sin(0 {point['current_a']!r} ", (job / f"{uid}.spice").read_text())
            report = returned_job(job, "out.raw", job_id="klt-sim-orbits", stamp=pdk.version)
            pvt.run.dump(job / "report.json", report)
            # Supply the recorded port measurements while exercising the real job and cache paths.
            with mock.patch.object(pvt, "find_pdk", return_value=pdk), \
                    mock.patch.object(pvt, "orbit_unit", side_effect=lambda path, m, read: archive[path.name].copy()):
                collect.collect_fleet(work, cache, ["passive-orbit"])

            packed = work / "record/measurements.json.gz"
            regrade.pack(cache, packed.parent)
            cases = campaign.load(packed.parent / "startup-cases.json.gz")
            for key in trials:
                case = cases[key]
                self.assertEqual(case["input"]["job_id"], "klt-sim-trials")
                self.assertEqual({r["job_id"] for r in case["orbit_inputs"].values()}, {"klt-sim-orbits"})
                self.assertEqual(case["verdict"]["DRIVE"], "pass")

            units = campaign.load(packed)
            uid = next(iter(meta))
            point = units[uid]
            for change in ({"input": {**point["passive_seed"]["input"], "job_id": "klt-sim-other"}},
                           {"tail_sha256": "e" * 64}):
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, "real-Q input"):
                    foreign = {**point["passive_seed"], **change}
                    regrade.verify_measurements({**units, uid: {**point, "passive_seed": foreign}})
            with self.assertRaisesRegex(ValueError, "current or grid"):
                regrade.verify_measurements({**units, uid: {**point, "grid_a": archive[uid]["grid_a"]}})
            deck = job / f"{uid}.spice"
            deck.write_text(deck.read_text().replace("klt-sim-trials", "klt-sim-other"))
            with self.assertRaisesRegex(ValueError, "decks differ"):
                pvt.run.campaign_inputs(job, "passive-orbit", meta, ["out.raw"])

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
