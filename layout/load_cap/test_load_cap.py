"""Regression tests for the load_cap checks.

    .venv/bin/python -m unittest discover -s layout/load_cap

Tests that draw geometry need the `klayout` package and are skipped without it.
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import freq  # noqa: E402
import run_load_cap as runner  # noqa: E402

try:
    import klayout.db as db
except ImportError:
    db = None

REL = {"low": 0.88245, "nom": 1.0, "high": 1.1245}
PIN_EXTRACT = HERE / "records/2026-12-28-01/pin_xin.extract.json"


class Trim(unittest.TestCase):
    def test_bank_covers_every_corner(self):
        out = freq.trim(REL, 7.99236, 0.051389)
        self.assertTrue(out["covers"])
        self.assertEqual(len(out["corners"]["high"]["code_ppm_at_pad"]["max"]), 16)
        # half a step at the high corner, where the step is largest
        self.assertLess(out["worst_residual_ppm"], 1.3)

    def test_board_only_has_no_on_chip_parasitic(self):
        out = freq.options(REL, {"nom": 7.99236}, 0.051389, 0.0016)
        self.assertEqual(out["board_only"]["c_per_pin_pf"], 17.0)


class PinDevices(unittest.TestCase):
    expected = runner.expected_pin_devices(4, 8, 8)

    def setUp(self):
        self.devices = json.loads(PIN_EXTRACT.read_text())["devices"]

    def test_recorded_pin_matches(self):
        self.assertEqual(runner.pin_devices(self.devices), self.expected)

    def mutated(self, device_class: str, terminal: str, net: str) -> dict:
        devices = copy.deepcopy(self.devices)
        next(d for d in devices if d["class"] == device_class)["nets"][terminal] = net
        return runner.pin_devices(devices)

    def test_floating_upper_clamp_is_seen(self):
        self.assertNotEqual(self.mutated("diode_pd2nw_05v5", "c", "\\$4"), self.expected)

    def test_reversed_clamp_and_loose_gate_are_seen(self):
        self.assertNotEqual(self.mutated("diode_pw2nd_05v5", "a", "XIN"), self.expected)
        self.assertNotEqual(self.mutated("nfet", "g", "\\$9"), self.expected)


class KltPin(unittest.TestCase):
    def test_other_build_is_rejected(self):
        runner.require_pinned({"git_commit": "a" * 40, "dirty": False}, "a" * 40)
        for build in ({"git_commit": "b" * 40}, {"git_commit": "a" * 40, "dirty": True}, {}):
            with self.assertRaises(SystemExit):
                runner.require_pinned(build, "a" * 40)


@unittest.skipIf(db is None, "klayout package not installed")
class Sidewall(unittest.TestCase):
    def check(self, *boxes):
        import antenna_sidewall

        layout = db.Layout()
        layout.dbu = 0.001
        top = layout.create_cell("t")
        for layer, box in boxes:
            top.shapes(layout.layer(*layer)).insert(db.DBox(*box))
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "t.gds")
            layout.write(path)
            return antenna_sidewall.check(path)

    def test_ratio_just_over_the_limit_violates(self):
        # poly: 2 (624.555 + 0.45) x 0.18 / (10 x 0.45) = 50.0004
        out = self.check(((66, 20), (0, 0, 624.555, 0.45)), ((65, 20), (0, -1, 10, 1)))
        self.assertEqual(out["levels"]["poly"]["verdict"], "violate")

    def test_no_gate_is_not_a_pass(self):
        out = self.check(((66, 20), (0, 0, 10, 0.45)))
        self.assertEqual(out["gate_area_um2"], 0)
        self.assertEqual({x["verdict"] for x in out["levels"].values()}, {"no_gate"})


if __name__ == "__main__":
    unittest.main()
