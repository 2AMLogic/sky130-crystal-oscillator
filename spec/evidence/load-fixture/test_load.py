#!/usr/bin/env python3
"""load.py must reject a lost or invalid reading, not count it as a failed control.

Run from the repository root:  python3 spec/evidence/load-fixture/test_load.py
"""
import unittest
from math import pi

from load import F, applied_pf, vector

TAGS = ["8_nominal", "8_pad4", "8_c0twice"]


def line(tag, value=None):
    value = -1 / (2 * pi * F * 8e-12) if value is None else value
    return f"{vector(tag)} = {value}\n"


class AppliedPf(unittest.TestCase):
    def test_reads_by_name_not_order(self):
        out = "".join(line(t) for t in reversed(TAGS))
        got = applied_pf(out, TAGS)
        self.assertEqual(list(got), TAGS)
        for value in got.values():
            self.assertAlmostEqual(value, 8.0)

    def test_rejects_wrong_set_of_names(self):
        a, b, c = TAGS
        for tags in ([a, b, b], [a, b], [a, b, c, c], [a, b, c, "9_other"]):
            with self.subTest(tags=tags), self.assertRaises(ValueError):
                applied_pf("".join(line(t) for t in tags), TAGS)

    def test_rejects_invalid_value(self):
        for bad in ("nan", "-nan", "inf", "-inf", "0", "1000", "", "garbage"):
            out = line(TAGS[0]) + line(TAGS[1], bad) + line(TAGS[2])
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                applied_pf(out, TAGS)


if __name__ == "__main__":
    unittest.main()
