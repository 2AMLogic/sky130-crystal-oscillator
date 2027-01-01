"""Known answers for the settled clock windows. No PDK, no simulator."""

import hashlib
import json
import math
import random
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(SIM / "pierce"))

import window  # noqa: E402

from harness import measure  # noqa: E402

F = 24e6
W = 2.0 * math.pi * F
T = 1.0 / F


def uneven_times(end: float, hmax: float, seed: int = 1) -> list[float]:
    rng = random.Random(seed)
    t = [0.0]
    while t[-1] < end:
        t.append(t[-1] + hmax * rng.uniform(0.4, 1.0))
    return t


class CrossingBoundTests(unittest.TestCase):
    def test_bounds_the_true_error_of_a_clock_edge(self):
        rise, centre = 0.3e-9, 5e-9  # about the simulated edge
        for hmax in (T / 100, T / 200, T / 400):
            for seed in range(20):
                t = uneven_times(10e-9, hmax, seed)
                # Threshold off the inflexion, where the chord is worst.
                y = [0.9 + 0.9 * math.tanh((x - centre) / rise) for x in t]
                level = 1.3
                true = centre + rise * math.atanh(level / 0.9 - 1.0)
                (x,) = measure.crossings(t, y, level)
                self.assertLessEqual(abs(x - true), measure.crossing_bound(t, x))

    def test_bounds_an_edge_that_curves_only_between_samples(self):
        def volts(u: float) -> float:  # u in units of 100 ps; strictly rising
            return 0.45 + 0.30 * u + 0.04 * math.sin(math.pi * u)

        t = [u * 1e-10 for u in range(4)]
        (x,) = measure.crossings(t, [volts(u) for u in range(4)], 0.9)
        lo, hi = 1.0, 2.0
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            lo, hi = (mid, hi) if volts(mid) < 0.9 else (lo, mid)
        self.assertGreater(abs(x - lo * 1e-10), 1.2e-11)  # sampled curvature is zero
        self.assertLessEqual(abs(x - lo * 1e-10), measure.crossing_bound(t, x))


class StepShiftTests(unittest.TestCase):
    def test_matches_a_trapezoidal_oscillator_on_uneven_steps(self):
        t = uneven_times(400 * T, T / 100)
        x, v, out = 1.0, 0.0, []
        for a, b in zip(t, t[1:]):
            out.append(x)
            k = W * (b - a) / 2.0
            x, v = (((1 - k * k) * x + 2 * k * v) / (1 + k * k),
                    ((1 - k * k) * v - 2 * k * x) / (1 + k * k))
        rises = measure.crossings(t[:-1], out)
        f = (len(rises) - 1) / (rises[-1] - rises[0])
        shift = window.step_shift_ppm(t, rises[0], rises[-1], F)
        self.assertAlmostEqual((f / F - 1.0) * 1e6, shift, delta=1.0)
        # The maximum step alone overstates it: most steps are shorter.
        self.assertLess(abs(shift), 0.7 * (2 * math.pi / 100) ** 2 / 12 * 1e6)


def unit(div: int, error: float, **changes) -> dict:
    return {
        "unit": f"wn{div}", "crystal": "N", "max_step_periods": f"T/{div}",
        "periods": 256, "one_per_cycle": True, "toggles_once_per_period": True,
        "window_one_per_cycle": True, "duty_violations": [],
        "corrected_error_ppm": error, "nominal_corrected_error_ppm": error,
        "crossing_uncertainty_ppm": 1.0, "irms_a": [1.0, 1.001], "vpp_v": [1.0, 1.001],
        "duty_bounds": [0.49, 0.50], **changes,
    }


def graded(error: float = 0.0, orbit_error: float | None = None, **changes) -> dict:
    ref = error if orbit_error is None else orbit_error
    orbit = {"irms_a": [1.0, 1.001], "vpp_v": [1.0, 1.001],
             "frequency_error_ppm": [ref - 0.1, ref + 0.1]}
    return window.grade_crystal(unit(200, error), unit(400, error, **changes), orbit)


class GradeTests(unittest.TestCase):
    def test_a_settled_agreeing_pair_passes(self):
        out = graded()
        self.assertEqual((out["frequency"], out["duty"]), ("pass", "pass"))

    def test_a_clock_offset_by_200_ppm_fails(self):
        self.assertEqual(graded(200.0)["frequency"], "fail")

    def test_repeat_is_bounded_with_both_uncertainties(self):
        out = graded(corrected_error_ppm=9.0)  # 9 ppm apart, 11 with bounds
        self.assertEqual(out["repeat_fine_minus_coarse_ppm"], [7.0, 11.0])
        self.assertEqual(out["frequency"], "incomplete")

    def test_disagreement_with_the_orbit_is_incomplete(self):
        self.assertEqual(graded(orbit_error=20.0)["frequency"], "incomplete")

    def test_one_unsettled_period_is_incomplete(self):
        out = graded(irms_a=[0.98, 1.001])
        self.assertEqual((out["frequency"], out["duty"]), ("incomplete", "incomplete"))

    def test_a_60_percent_clock_fails_duty(self):
        orbit = {"irms_a": [1.0, 1.001], "vpp_v": [1.0, 1.001],
                 "frequency_error_ppm": [-0.1, 0.1]}
        bad = [{"period": 0, "duty_bounds": [0.595, 0.605]}]
        pair = [unit(d, 0.0, duty_bounds=[0.595, 0.605], duty_violations=bad)
                for d in (200, 400)]
        self.assertEqual(window.grade_crystal(*pair, orbit)["duty"], "fail")

    def test_one_definitely_failing_cycle_among_good_ones_fails_duty(self):
        rows = [{"period": k, "duty_lo": 0.499, "duty_hi": 0.501} for k in range(256)]
        rows[165] = {"period": 165, "duty_lo": 0.5982, "duty_hi": 0.6008}
        rows[7] = {"period": 7, "duty_lo": 0.549, "duty_hi": 0.551}  # only uncertain
        orbit = {"irms_a": [1.0, 1.001], "vpp_v": [1.0, 1.001],
                 "frequency_error_ppm": [-0.1, 0.1]}
        pair = [unit(d, 0.0, duty_bounds=[0.499, 0.6008],
                     duty_violations=window.duty_violations(rows)) for d in (200, 400)]
        out = window.grade_crystal(*pair, orbit)
        self.assertEqual(out["duty"], "fail")
        self.assertEqual([(v["unit"], v["period"]) for v in out["duty_failing_periods"]],
                         [("wn200", 165), ("wn400", 165)])


class WaveformDigestTests(unittest.TestCase):
    def test_rejects_a_rawfile_the_report_does_not_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            unit_dir = Path(tmp)
            (unit_dir / "out.raw").write_bytes(b"simulated")
            report = unit_dir / "report.json"
            digest = hashlib.sha256(b"simulated").hexdigest()
            report.write_text(json.dumps(
                {"units": [{"id": "wn200", "output_sha256": {"out.raw": digest}}]}))
            verified = {"wn200": unit_dir}
            digests = window.check_waveforms(report, verified, ["wn200"])
            self.assertEqual(digests, {"wn200": digest})
            (unit_dir / "out.raw").write_bytes(b"another, equally valid")
            with self.assertRaisesRegex(ValueError, "wn200: out.raw"):
                window.check_waveforms(report, verified, ["wn200"])
            # Replaced after that check: nothing is written for the unit.
            record = unit_dir / "record"
            record.mkdir()
            with self.assertRaisesRegex(ValueError, "waveform differs"):
                window.collect("wn200", unit_dir, ("N", None, 200, 1e-3, "freq"),
                               record, {}, digest=digests["wn200"])
            self.assertEqual(list(record.iterdir()), [])


class ArchivedGradeTests(unittest.TestCase):
    def test_reproduces_grades_with_the_matching_orbits(self):
        records = SIM / "pierce" / "records"
        archive = records / "2026-12-30-07"
        newer_orbits = [records / "2026-12-30-06" / name
                        for name in ("orbit.json", "orbit-s.json")]
        cases = (
            ("grade", "w", ["2026-12-30-04/orbit.json", "2026-12-30-04/orbit-s.json"]),
            ("grade-pre40", "f", ["2026-12-29-05/orbit.json", "2026-12-30-05/orbit-s.json"]),
        )
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            for grade, prefix, orbits in cases:
                with self.subTest(grade=grade):
                    units = []
                    for path in sorted(archive.glob(f"window-{prefix}*.json")):
                        shutil.copyfile(path, output / path.name)
                        units.append(path.stem.removeprefix("window-"))
                    window.grade(output, grade, units, [records / path for path in orbits])
                    self.assertEqual((output / f"{grade}.json").read_bytes(),
                                     (archive / f"{grade}.json").read_bytes())
                    with self.assertRaisesRegex(ValueError, "mixed netlists"):
                        window.grade(output, grade, units, newer_orbits)


class PeriodRowTests(unittest.TestCase):
    def test_reads_duty_swing_and_rms_of_each_period(self):
        t = uneven_times(8 * T, T / 400)
        im = [math.sin(W * x) for x in t]
        vd = [0.5 * math.cos(W * x) for x in t]
        clk = [0.9 + 0.9 * math.tanh(4.0 * math.sin(W * x)) for x in t]
        rows = window.period_rows(t, im, vd, clk, periods=4)
        self.assertEqual(len(rows), 4)
        for row in rows:
            self.assertLessEqual(row["duty_lo"], 0.5)
            self.assertGreaterEqual(row["duty_hi"], 0.5)
            self.assertAlmostEqual(row["vpp_v"], 1.0, places=3)
            self.assertAlmostEqual(row["irms_a"], math.sqrt(0.5), places=3)


if __name__ == "__main__":
    unittest.main()
