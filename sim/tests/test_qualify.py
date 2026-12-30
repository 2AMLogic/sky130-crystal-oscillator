"""Known-answer tests of ``pierce/qualify.py``'s FREQ and DUTY grading."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pierce"))

import qualify  # noqa: E402


def reading(uid: str, error: float, **change) -> dict:
    return {"unit": uid, "complete": True, "one_per_cycle": True,
            "corrected_error_ppm": error, "raw_error_ppm": error - 80.0,
            "f_uncertainty_ppm": 15.0, "duty_min": 0.49, "duty_max": 0.50,
            "duty_uncertainty": 0.007, **change}


class Frequency(unittest.TestCase):
    def grade(self, coarse: float, fine: float, **change) -> str:
        return qualify.grade_freq(reading("a", coarse), reading("b", fine, **change))["verdict"]

    def test_a_clock_inside_the_limit_passes(self):
        self.assertEqual(self.grade(61.0, 60.0), "pass")

    def test_a_clock_offset_by_200_ppm_fails(self):
        self.assertEqual(self.grade(201.0, 200.0), "fail")

    def test_an_interval_across_the_limit_is_incomplete(self):
        self.assertEqual(self.grade(96.0, 95.0), "incomplete")

    def test_a_disagreeing_pair_is_incomplete(self):
        self.assertEqual(self.grade(30.0, 5.0), "incomplete")

    def test_an_unfinished_or_doubled_clock_is_incomplete(self):
        self.assertEqual(self.grade(60.0, 60.0, complete=False), "incomplete")
        self.assertEqual(self.grade(60.0, 60.0, one_per_cycle=False), "incomplete")


class Duty(unittest.TestCase):
    def test_uncertainty_is_added_to_the_extrema(self):
        self.assertEqual(qualify.grade_duty([reading("a", 0.0)])["verdict"], "pass")
        near = reading("a", 0.0, duty_max=0.546)
        self.assertEqual(qualify.grade_duty([near])["verdict"], "incomplete")
        bad = reading("a", 0.0, duty_min=0.60, duty_max=0.61)
        self.assertEqual(qualify.grade_duty([bad])["verdict"], "fail")


if __name__ == "__main__":
    unittest.main()
