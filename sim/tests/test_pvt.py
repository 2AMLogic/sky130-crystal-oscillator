"""Run 2 campaign: case selection, graders and must-fail controls. No PDK."""

import sys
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

    def test_two_millisecond_rule_needs_the_whole_condition(self):
        self.assertTrue(pvt_record.nominal_n(pvt.condition("N")))
        for change in ({"pad_xin": 1}, {"f_mhz": 16}, {"res": "low"}):
            self.assertFalse(pvt_record.nominal_n({**pvt.condition("N"), **change}), change)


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


if __name__ == "__main__":
    unittest.main()
