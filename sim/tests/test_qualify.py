"""Bounds and evidence required to grade the typical-corner qualification."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pierce"))

import qualify  # noqa: E402

RECORD = qualify.RECORDS / "2026-12-30-05"
LOAD_CORRECTION_RECORD = qualify.RECORDS / "2026-12-30-04"


def reading(error: float, **change) -> dict:
    return {"complete": True, "settled_window": True, "corrected_error_ppm": error, "raw_error_ppm": error - 80.0,
            "f_uncertainty_ppm": 0.1, "duty_min": 0.49, "duty_max": 0.50,
            "duty_uncertainty": 0.007, **change}


class Frequency(unittest.TestCase):
    def test_row_uses_the_bounded_fine_reading_and_repeat_difference(self):
        for coarse, fine, expected in ((61, 60, "pass"), (201, 200, "fail"),
                                       (103, 99, "incomplete"), (30, 5, "incomplete")):
            with self.subTest(coarse=coarse, fine=fine):
                result = qualify.grade_freq(reading(coarse), reading(fine), [fine, fine])
                self.assertEqual(result["verdict"], expected)
        # Only the coarse crossing is uncertain. Its bound must propagate all
        # the way into the final row even though the repeat fits within 10 ppm.
        result = qualify.grade_freq(reading(98, f_uncertainty_ppm=4), reading(97), [97, 97])
        self.assertGreater(result["error_interval_ppm"][1], 100)
        self.assertEqual(result["verdict"], "incomplete")

    def test_step_agreement_includes_both_crossing_bounds(self):
        coarse = reading(63, f_uncertainty_ppm=8)
        fine = reading(60)
        result = qualify.grade_freq(coarse, fine, [60, 60])
        lo, hi = result["corrected_pair_interval_ppm"]
        self.assertAlmostEqual(lo, -11.1, places=2)
        self.assertAlmostEqual(hi, 5.1, places=2)
        self.assertEqual(result["verdict"], "incomplete")

    def test_correction_must_independently_agree_with_the_orbit(self):
        for orbit in ([60, 60], [60, 150], [149.95, 150.35]):
            with self.subTest(orbit=orbit):
                result = qualify.grade_freq(reading(150), reading(150), orbit)
                self.assertEqual(result["verdict"], "incomplete")

    def test_an_unfinished_repeat_has_no_frequency_verdict(self):
        result = qualify.grade_freq(reading(60), reading(60, complete=False), [60, 60])
        self.assertEqual(result["verdict"], "incomplete")


class Duty(unittest.TestCase):
    def test_single_cycle_violations_at_either_step(self):
        for uid in ("fn200", "fn400"):
            for change in ({"duty_max": 0.60}, {"duty_min": 0.40}):
                with self.subTest(uid=uid, change=change):
                    # Another extreme straddles the limit.
                    pair = {u: reading(0, duty_max=0.546) for u in ("fn200", "fn400")}
                    pair[uid].update(change)
                    self.assertEqual(qualify.grade_duty(pair)["verdict"], "fail")

    def test_only_a_settled_cycle_can_establish_a_violation(self):
        pair = {"fn200": reading(0, settled_window=False),
                "fn400": reading(0, duty_max=0.60)}
        self.assertEqual(qualify.grade_duty(pair)["verdict"], "fail")
        pair["fn400"]["settled_window"] = False
        self.assertEqual(qualify.grade_duty(pair)["verdict"], "incomplete")

    def test_uncertainty_is_added_to_each_extreme(self):
        readings = {"fn200": reading(0), "fn400": reading(0)}
        result = qualify.grade_duty(readings)
        self.assertEqual(result["verdict"], "pass")
        self.assertEqual(result["extrema_intervals"]["fn200"]["maximum"], [0.493, 0.507])
        readings["fn400"]["duty_max"] = 0.546
        self.assertEqual(qualify.grade_duty(readings)["verdict"], "incomplete")


class QualificationRecord(unittest.TestCase):
    """Exercise the same input selection, validation and grading path as the CLI."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.record = Path(tmp.name)
        for filename in ("orbit-s.json", "freq-fh400.json", "freq-fs400.json"):
            shutil.copy(RECORD / filename, self.record)
        self.orbits = {}
        for path in (qualify.SOURCES["orbit_nh"], self.record / "orbit-s.json"):
            self.orbits.update(json.loads(path.read_text())["crystals"])

    def unit(self, filename):
        path = self.record / filename
        if not path.is_file():
            path = qualify.SOURCES["fleet"] / filename
        return json.loads(path.read_text())

    def save(self, filename, data):
        (self.record / filename).write_text(json.dumps(data))

    def settled_pair(self, crystal):
        # Add synthetic exact-window amplitudes and narrow edge brackets. All
        # gates must pass before removing or substituting one piece of evidence.
        interval = self.orbits[crystal]["interval"]
        for uid in qualify.FREQ_PAIR[crystal]:
            filename = f"freq-{uid}.json"
            data = self.unit(filename)
            amplitude = {k: [sum(interval[k]) / 2] * 2 for k in ("irms_a", "vpp_v")}
            data.update(corrected_error_ppm=sum(interval["frequency_error_ppm"]) / 2,
                        f_uncertainty_ppm=0.1,
                        window_amplitude={**amplitude, "window_s": data["window_s"], "periods": 256})
            self.save(filename, data)

    def crystal(self, name):
        return qualify.qualify(self.record)["crystals"][name]

    def test_existing_clock_readings_are_diagnostic(self):
        subprocess.run([sys.executable, qualify.__file__, self.record], check=True)
        output = (self.record / "qualification.json").read_bytes()
        self.assertEqual(output, (RECORD / "qualification.json").read_bytes())
        results = json.loads(output)["crystals"]
        for name, entry in results.items():
            self.assertEqual(entry["verdict"]["frequency"], "incomplete")
            self.assertLess(entry["freq"]["corrected_pair_interval_ppm"][0], -10)
            if name != "S":
                self.assertEqual(entry["verdict"]["duty"], "incomplete")
                self.assertEqual(entry["verdict"]["drive"], "pass")

    def test_archive_rejects_the_8pf_orbit(self):
        shutil.copy(LOAD_CORRECTION_RECORD / "orbit-s.json", self.record)
        with self.assertRaisesRegex(ValueError, r"orbit-s\.json: different netlist"):
            qualify.qualify(self.record)

    def test_clock_window_requires_its_own_arrival_evidence(self):
        self.settled_pair("H")
        self.assertEqual(self.crystal("H")["verdict"]["duty"], "pass")
        unit = self.unit("freq-fh400.json")
        amp = unit["window_amplitude"]
        for change in ({"window_amplitude": None},
                       {"window_amplitude": {**amp, "periods": 255}},
                       {"window_amplitude": {**amp, "window_s": [0, unit["window_s"][1]]}},
                       {"window_amplitude": {**amp, "irms_a": [1e-9, 1e-9]}},
                       {"window_amplitude": {**amp, "vpp_v": [0.2, 0.3]}},
                       {"one_per_cycle": False}, {"toggles_once_per_period": False},
                       {"periods": 255}):
            with self.subTest(change=change):
                self.save("freq-fh400.json", {**unit, **change})
                verdict = self.crystal("H")["verdict"]
                self.assertEqual((verdict["frequency"], verdict["duty"]), ("incomplete", "incomplete"))

    def test_superseded_s_orbit_cannot_grade_the_clock(self):
        self.settled_pair("S")
        self.assertEqual(self.crystal("S")["verdict"]["frequency"], "fail")
        shutil.copy(qualify.SOURCES["fleet"] / "orbit-s.json", self.record)
        entry = self.crystal("S")
        self.assertFalse(any(t["arrives"] for t in entry["traces"].values()))
        self.assertEqual(entry["verdict"]["frequency"], "incomplete")

    def test_missing_or_misidentified_repeat_is_incomplete(self):
        self.settled_pair("H")
        self.assertEqual(self.crystal("H")["verdict"]["frequency"], "pass")
        fine, coarse = self.unit("freq-fh400.json"), self.unit("freq-fh200.json")
        for data in (coarse, {**fine, "unit": "fh200"}, {**fine, "crystal": "S"},
                     {**fine, "max_step_periods": "T/200"}, None):
            with self.subTest(identity=data and (data["unit"], data["crystal"], data["max_step_periods"])):
                if data is None:
                    (self.record / "freq-fh400.json").unlink()
                else:
                    self.save("freq-fh400.json", data)
                entry = self.crystal("H")
                self.assertEqual(entry["verdict"]["frequency"], "incomplete")
                self.assertEqual(entry["verdict"]["duty"], "incomplete")
                self.assertTrue(entry["freq"]["readings"]["fh400"]["record_problem"])
                self.assertNotIn("corrected_pair_ppm", entry["freq"])

    def test_an_unfinished_trace_preserves_independent_rows(self):
        self.settled_pair("N")
        self.settled_pair("H")
        start = self.unit("start-n400.json")
        start["tail_cycles"]["reaches_end"] = False
        self.save("start-n400.json", start)
        report = qualify.qualify(self.record)
        n = report["crystals"]["N"]
        self.assertFalse(n["traces"]["n400"]["arrives"])
        self.assertIsNone(n["traces"]["n400"]["max_deviation"])
        self.assertEqual(set(n["verdict"].values()), {"incomplete"})
        self.assertEqual(set(report["crystals"]["H"]["verdict"].values()), {"pass"})
        self.assertEqual(set(report["high_esr"]), {"N", "H", "S"})


if __name__ == "__main__":
    unittest.main()
