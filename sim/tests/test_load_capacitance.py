"""The candidate netlist's on-chip load on each crystal pin (issue #40).

In ``sky130_fd_pr__cap_mim_m3_1``, ``m`` multiplies the capacitance and ``mf``
only averages the mismatch term. The netlist check needs no tools; the
capacitance measurement is skipped without ngspice and the PDK.
"""

import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(SIM / "pierce"))

import run  # noqa: E402
from harness import passives  # noqa: E402
from harness.pdk import PdkConfigError, PdkNotFound, find_pdk  # noqa: E402

PINS = {"XC1": "XIN", "XC2": "XOUT"}


def load_cards(text: str) -> dict[str, list[str]]:
    return {words[0]: words for words in map(str.split, text.splitlines())
            if words and words[0] in PINS}


class NetlistLoadTests(unittest.TestCase):
    def test_each_pin_multiplies_eight_units(self):
        cards = load_cards(run.netlist_text())
        self.assertEqual(cards.keys(), PINS.keys())
        for name, words in cards.items():
            self.assertEqual(words[1:4], [PINS[name], "VSS", "sky130_fd_pr__cap_mim_m3_1"])
            params = dict(w.split("=") for w in words[4:])
            self.assertEqual(params, {"w": "22.2", "l": "22.2", "mf": "8", "m": "8"}, name)


@unittest.skipUnless(shutil.which("ngspice"), "ngspice not installed")
class ModelLoadTests(unittest.TestCase):
    """AC measurement of the netlist's own instance parameters at 24 MHz."""

    FREQ = 24e6

    def setUp(self):
        try:
            self.pdk = find_pdk(SIM)
        except (PdkNotFound, PdkConfigError):
            self.skipTest("no sky130 PDK")

    def capacitance(self, params: list[str]) -> float:
        deck = "\n".join([
            "* load capacitance",
            *passives.model_lines(self.pdk, "tt"),
            "V1 a 0 dc 0 ac 1",
            " ".join(["XC", "a", "0", "sky130_fd_pr__cap_mim_m3_1", *params]),
            ".control", "set numdgt=10", f"ac lin 1 {self.FREQ} {self.FREQ}",
            "print imag(i(v1))", ".endc", ".end", "",
        ])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "c.spice").write_text(deck)
            shutil.copy(SIM / "spiceinit", Path(tmp) / ".spiceinit")
            done = subprocess.run(["ngspice", "-b", "c.spice"], cwd=tmp, text=True,
                                  env={**os.environ, "HOME": tmp}, capture_output=True,
                                  timeout=300, check=True)
        current = run.printed(done.stdout)["imag(i(v1))"]
        return -current / (math.tau * self.FREQ)

    def test_each_pin_is_eight_picofarads(self):
        for name, words in load_cards(run.netlist_text()).items():
            self.assertAlmostEqual(self.capacitance(words[4:]) * 1e12, 8.0, delta=0.1, msg=name)

    def test_mf_alone_leaves_one_unit(self):
        value = self.capacitance(["w=22.2", "l=22.2", "mf=8"])
        self.assertAlmostEqual(value * 1e12, 1.0, delta=0.05)


if __name__ == "__main__":
    unittest.main()
