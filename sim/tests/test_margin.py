"""Pure parts of ``sim/pierce/margin.py``: the run 1 grading rules. No PDK."""

import json
import math
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pierce"))

import margin  # noqa: E402


def sweep(f_mhz, r_neg, reactance=-1000.0):
    lo, hi = margin.window(f_mhz)
    step = (hi - lo) / (margin.POINTS - 1)
    return [[lo + k * step, -r_neg, reactance] for k in range(margin.POINTS)]


XTAL = margin.fixture("H", 24, 12).crystal()


class GradeTests(unittest.TestCase):
    def test_margin_is_against_sixty_ohm_for_both_crystals(self):
        for name in margin.CRYSTALS:
            xtal = margin.fixture(name, 24, 10).crystal()
            got = margin.grade(sweep(24, 240.0), 24, xtal)
            self.assertEqual(got["status"], "pass")
            self.assertAlmostEqual(got["margin"], 4.0)
            self.assertAlmostEqual(
                got["sigma_per_s"] / ((240.0 - xtal.r_m) / (2 * xtal.l_m)), 1.0, places=3)

    def test_below_three_is_a_miss(self):
        self.assertEqual(margin.grade(sweep(24, 179.0), 24, XTAL)["status"], "miss")

    def test_missing_root_is_a_miss(self):
        got = margin.grade(sweep(24, 500.0, reactance=1e6), 24, XTAL)
        self.assertEqual((got["status"], got["r_neg_ohm"]), ("miss", None))

    def test_no_usable_output_is_incomplete(self):
        good = sweep(24, 500.0)
        nan = [*good[:-1], [good[-1][0], math.nan, 0.0]]
        for samples in (None, [], good[:-1], nan, sweep(16, 500.0)):
            self.assertEqual(margin.grade(samples, 24, XTAL)["status"], "incomplete")

    def test_each_fixture_keeps_its_marked_frequency(self):
        for f in margin.FREQS_MHZ:
            x = margin.fixture("N", f, 8)
            loaded = x.f_s * math.sqrt(1 + x.c_m / (x.c_0 + x.c_load_rated))
            self.assertAlmostEqual(loaded, f * 1e6, places=3)


class CampaignTests(unittest.TestCase):
    def test_condition_count(self):
        units = len(margin.PROCESSES) * len(margin.PASSIVES)
        self.assertEqual(units * len(margin.CIRCUITS) * len(margin.FREQS_MHZ), 33750)

    def test_archived_sweep_matches_its_summary(self):
        record = Path(margin.__file__).parent / "records" / "2026-12-29-03"
        summary = json.loads((record / "summary.json").read_text())
        for campaign, filename in (("margin", "margin.csv.gz"), ("gain_removed", "removed.csv.gz")):
            with self.subTest(campaign=campaign):
                rows = margin.read_csv(record / filename)
                counts = Counter(row["status"] for row in rows)
                self.assertEqual(len(rows), 33750)
                self.assertEqual(counts, Counter(summary[campaign]["counts"]))

    def test_omitted_condition_is_incomplete_and_a_miss_wins(self):
        row = dict.fromkeys(margin.CONDITION_KEYS, 0) | {"status": "pass"}
        self.assertEqual(margin.overall([row] * 33750), "incomplete")
        self.assertEqual(margin.overall([row, {**row, "status": "miss"}]), "miss")

    def test_a_campaign_with_no_output_summarizes_as_incomplete(self):
        rows, _ = margin.unit_rows(Path("/nonexistent"), "tt", "nom", "nom")
        data, below = margin.summarize(rows)
        self.assertEqual((data["verdict"], data["counts"]["incomplete"], below),
                         ("incomplete", len(rows), []))

    def test_every_analysis_is_followed_by_destroy(self):
        lines = margin.control(margin.CIRCUITS[:2])
        for i, line in enumerate(lines):
            if line.startswith("wrdata"):
                self.assertEqual(lines[i + 1], "destroy all")

    def test_pins(self):
        self.assertAlmostEqual(margin.pin_capacitance(10, 2), 11.5e-12)


class DecayTests(unittest.TestCase):
    T = [i * 1e-7 for i in range(4001)]

    def test_decaying_current_and_idle_clock_is_the_required_failure(self):
        im = [1e-6 * math.exp(-t / 50e-6) for t in self.T]
        got = margin.decay(self.T, im, [0.0] * len(self.T), 1.8, 4e-4)
        self.assertEqual(got["verdict"], "fail")

    def test_sustained_current_is_not_shown(self):
        got = margin.decay(self.T, [1e-6] * len(self.T), [0.0] * len(self.T), 1.8, 4e-4)
        self.assertEqual(got["verdict"], "not shown")

    def test_short_record_is_incomplete(self):
        got = margin.decay(self.T[:100], [0.0] * 100, [0.0] * 100, 1.8, 4e-4)
        self.assertEqual(got["verdict"], "incomplete")


if __name__ == "__main__":
    unittest.main()
