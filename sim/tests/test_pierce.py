"""Pure parts of ``sim/pierce/run.py`` and the candidate netlist. No PDK."""

import math
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pierce"))

import run  # noqa: E402


class NetlistTests(unittest.TestCase):
    def test_six_pins(self):
        line = next(x for x in run.netlist_text().splitlines() if x.startswith(".subckt"))
        self.assertEqual(line.split()[2:], ["VDD", "VSS", "XIN", "XOUT", "EN", "CLK_OUT"])

    def test_no_library_cards(self):
        cards = [x.split()[0].lower() for x in run.netlist_text().splitlines() if x.strip()]
        self.assertFalse({".lib", ".include", ".model"} & set(cards))

    def test_both_pins_are_clamped_by_enb(self):
        rows = {x.split()[0]: x.split()[1:5] for x in run.netlist_text().splitlines()
                if x.startswith("XMCL")}
        self.assertEqual(rows["XMCLIN"], ["XIN", "enb", "VSS", "VSS"])
        self.assertEqual(rows["XMCLOUT"], ["XOUT", "enb", "VSS", "VSS"])

    def test_lvt_variant_swaps_every_pmos_and_no_nmos(self):
        base = run.devices(run.netlist_text())
        lvt = run.devices(run.netlist_text("lvt"))
        self.assertEqual(base.keys(), lvt.keys())
        for name, model in base.items():
            expected = model + "_lvt" if "pfet" in model else model
            self.assertEqual(lvt[name], expected, name)
        for line in run.netlist_text("lvt").splitlines():
            if "pfet_01v8_lvt" in line:
                self.assertNotIn("l=0.15", line)

    def test_every_branch_names_real_devices(self):
        devices = run.devices(run.netlist_text())
        for pair in run.BRANCHES.values():
            for name in pair:
                self.assertIn(name, devices)


class CampaignTests(unittest.TestCase):
    def test_twenty_five_points(self):
        self.assertEqual(len(run.POINTS), 25)
        self.assertEqual(len(set(run.POINTS)), 25)
        self.assertEqual(sum(1 for p in run.POINTS if p[1] == 25), 9)

    def test_each_start_run_has_a_halved_step_partner(self):
        for names in run.PAIRS.values():
            base, half = (run.TRANSIENTS[n] for n in names)
            self.assertEqual(half[2], 2 * base[2])
            self.assertEqual(base[:2] + base[3:], half[:2] + half[3:])

    def test_clock_sense_is_a_replica_of_its_bias_leg(self):
        rows = {x.split()[0]: x.split() for x in run.netlist_text().splitlines()
                if x.startswith("XM")}
        for sense, bias in (("XMSENSP", "XMPB3"), ("XMSENSN", "XMNB")):
            unit = [w for w in rows[bias][5:] if not w.startswith("m=")]
            self.assertEqual([w for w in rows[sense][5:] if not w.startswith("m=")], unit)
            self.assertIn("m=3", rows[sense])

    def test_clock_campaign_covers_every_point_and_carries_controls(self):
        points = [p for g in ("1", "2") for p in run.CLOCK[g][0]]
        self.assertEqual(points, run.POINTS)
        for points, _, controls in run.CLOCK.values():
            self.assertLessEqual(len(points) + len(controls), 16)
        for name in (c for g in run.CLOCK.values() for c in g[2]):
            self.assertIsNotNone(run.TRANSIENTS[name][1], name)

    def test_clock_figures_count_edges_per_crystal_cycle(self):
        n = 100
        t = [k / n for k in range(10 * n)]
        im = [math.sin(2 * math.pi * x) for x in t]
        clk = [1.8 if (x - 0.1) % 1 < 0.4 else 0.0 for x in t]
        out = run.clock_figures(t, im, clk, 1.8)
        self.assertTrue(out["one_per_cycle"])
        self.assertAlmostEqual(out["duty_mean"], 0.4, places=2)
        self.assertEqual((out["low_level_max_v"], out["high_level_min_v"]), (0.0, 1.8))
        dead = [0.0 if 4 < x < 5 else y for x, y in zip(t, clk)]
        self.assertFalse(run.clock_figures(t, im, dead, 1.8)["one_per_cycle"])

    def test_branch_slack_takes_the_worse_device(self):
        mos = {d: {"vds": -0.5, "vdsat": -0.1} for pair in run.BRANCHES.values() for d in pair}
        mos["xmsensp"] = {"vds": -0.1, "vdsat": -0.2}
        self.assertAlmostEqual(run.branch_slack(mos)["clock sense (sense)"], -0.1)

    def test_rawfile_names_are_unwrapped(self):
        header = ("Title: t\nNo. Variables: 3\nNo. Points: 2\nVariables:\n"
                  "\t0\ttime\ttime\n\t1\ti(im)\tcurrent\n\t2\tv(clock)\tvoltage\nBinary:\n")
        body = struct.pack("=6d", 0.0, 1.0, 2.0, 1.0, 3.0, 4.0)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.raw"
            path.write_bytes(header.encode() + body)
            data = run.read_raw(path)
        self.assertEqual(data, {"time": [0.0, 1.0], "im": [1.0, 3.0], "clock": [2.0, 4.0]})
        self.assertEqual({type(v) for v in data.values()}, {list})

    def test_rawfile_refusals(self):
        def read(second: str, values: int) -> None:
            header = ("No. Variables: 2\nNo. Points: 1\nVariables:\n"
                      f"\t0\ti(im)\tcurrent\n\t1\t{second}\tvoltage\nBinary:\n")
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "out.raw"
                path.write_bytes(header.encode() + bytes(8 * values))
                run.read_raw(path)

        for values in (1, 3):
            with self.assertRaisesRegex(ValueError, "dimensions disagree"):
                read("v(clock)", values)
        with self.assertRaisesRegex(ValueError, "duplicate vector name"):
            read("v(im)", 2)


if __name__ == "__main__":
    unittest.main()
