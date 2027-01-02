"""Run 3 campaign: seeded decks, drawn devices and the per-draw verdicts. No PDK."""

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pierce"))

import mismatch
import mismatch_record as record
import run

PDK = SimpleNamespace(path=Path("/pdk/sky130A"), version="stamp",
                      model_lib=Path("/pdk/sky130A/libs.tech/combined/sky130.lib.spice"))
NETLIST = run.NETLIST.read_text()
UNITS = {
    "ac": {},
    "start": {"crystal": "N", "div": 200, "stop_s": 1e-3},
    "warm": {"crystal": "S", "div": 200, "stop_s": 4e-4, "irms_a": 6e-4},
    "orbit": {"crystal": "H", "div": 400, "current_a": 1e-3},
    "standby": {"crystal": "H", "div": 50, "run": "xin", "irms_a": 8e-4,
                "t_off_s": 5e-4, "stop_s": 4e-3},
    "esr": {"crystal": "N", "div": 200, "stop_s": 4e-4, "esr_ohm": 2000.0},
}


class DeckTests(unittest.TestCase):
    def deck(self, draw, kind, **change):
        return mismatch.build(PDK, draw, kind, {**UNITS[kind], **change}, NETLIST)

    def test_every_deck_of_a_draw_has_its_seed_models_and_whole_netlist(self):
        for kind in UNITS:
            deck = self.deck(7, kind)
            lines = deck.splitlines()
            self.assertEqual([x for x in lines if "seed=" in x], [".option seed=7"], kind)
            self.assertEqual(sum(x.startswith(".lib") and x.endswith(" tt_mm") for x in lines), 1)
            self.assertIn(NETLIST, deck)
            self.assertEqual(lines.count("listing expand > devices.txt"), 1)

    def test_nominal_draw_has_no_mismatch_and_no_seed(self):
        for kind in UNITS:
            deck = self.deck(mismatch.NOMINAL, kind)
            self.assertNotIn("seed=", deck)
            self.assertNotIn("tt_mm", deck)

    def test_seeds_are_distinct(self):
        self.assertEqual(len({mismatch.seed_of(d) for d in mismatch.DRAWS}), 200)

    def test_cold_start_keeps_the_half_nanoamp_seed_and_a_warm_run_replaces_it(self):
        self.assertIn("Vseed s xin pulse(", self.deck(1, "start"))
        for kind in ("warm", "standby"):
            deck = self.deck(1, kind)
            self.assertIn("Vseed s xin sin(0 ", deck)
            self.assertNotIn("Vseed s xin pulse(", deck)

    def test_halved_standby_step(self):
        base, half = (self.deck(1, "standby", div=d) for d in (50, 100))
        step = [float(next(x for x in d.splitlines() if x.startswith("tran ")).split()[-1])
                for d in (base, half)]
        self.assertAlmostEqual(step[0], 2 * step[1])


class DeviceTests(unittest.TestCase):
    def listing(self, vth="1.0e-03", outside="1"):
        fets = [f"  {i} : m.x1.xm{i}.mfet d g s b x1.xm{i}:nch l= 0.5 delvto= {vth} m= 2"
                for i in range(40)]
        return "\n".join([
            "sky130 deck", *fets,
            " 50 : r.x1.xrd.x0.rend1 a b x1.xrd.x0:reshead r= 1.2e+02",
            " 51 : b.x1.xrd.x0.brbody a b i= v(a,b) / ( ( 2e5 * 1 * -0.95 / sqrt ( 1 ) ) )",
            " 52 : .model x1.xrs.x0:rbody_model r rsh= 3.1e+02 tc1= 5e-4",
            " 53 : c.x1.xca.c1 a b c= 2.4e-13 m= 1.0",
            " 54 : c.x1.xrd.x0.xc0.c0 a b c= 1e-15 m= 0.5",
            f" 55 : ce1 xin 0 {outside}"])

    def test_values_by_family(self):
        _, values = mismatch.devices(self.listing())
        self.assertEqual(values["xm3"], 1e-3)
        self.assertEqual(values["xrd.x0.rend1"], 120.0)
        self.assertEqual(values["xrd.x0.brbody"], -0.95)
        self.assertEqual(values["xrs.x0:rbody_model"], 310.0)
        self.assertEqual(values["xca.c1"], 2.4e-13)
        self.assertNotIn("xrd.x0.xc0.c0", values)

    def test_digest_follows_the_circuit_and_not_the_bench(self):
        digest = mismatch.devices(self.listing())[0]
        self.assertEqual(digest, mismatch.devices(self.listing(outside="2"))[0])
        self.assertNotEqual(digest, mismatch.devices(self.listing(vth="1.1e-03"))[0])

    def test_truncated_listing_is_refused(self):
        with self.assertRaises(ValueError):
            mismatch.devices("\n".join(self.listing().splitlines()[:20]))


def passing_draws():
    verdicts = {f"{row} {x}": "pass" for row, cases in record.ROWS.items() for x in cases}
    return {d: {"seed": d, "same": True, "devices_sha256": f"{d:064x}", "verdict": dict(verdicts)}
            for d in mismatch.DRAWS}


class RowTests(unittest.TestCase):
    def rows(self, draws):
        return record.summarize_rows(draws)

    def test_all_draws_pass(self):
        self.assertEqual({r["verdict"] for r in self.rows(passing_draws()).values()}, {"pass"})

    def test_one_miss_fails_only_its_row(self):
        draws = passing_draws()
        draws[9]["verdict"]["DRIVE H"] = "fail"
        rows = self.rows(draws)
        self.assertEqual((rows["DRIVE"]["verdict"], rows["DRIVE"]["missed_draws"]), ("miss", [9]))
        self.assertEqual(rows["START"]["verdict"], "pass")

    def test_omitted_draw_repeated_seed_and_changed_devices_are_incomplete(self):
        omitted = passing_draws()
        del omitted[200]
        repeated = passing_draws()
        repeated[3]["seed"] = 2
        copied = passing_draws()
        copied[3]["devices_sha256"] = copied[2]["devices_sha256"]
        differing = passing_draws()
        differing[3].update(same=False, devices_sha256=None)
        for draws, missing in ((omitted, [200]), (repeated, [2, 3]), (copied, [2, 3]),
                               (differing, [3])):
            for row in self.rows(draws).values():
                self.assertEqual((row["verdict"], row["incomplete_draws"]), ("incomplete", missing))

    def test_decks_of_one_draw_must_hold_the_same_devices(self):
        unit = {"draw": 4, "seed": 4, "kind": "ac", "provenance": {"devices_sha256": "a"}}
        units = {"x": unit, "y": {**unit, "kind": "start"}}
        self.assertTrue(record.same_devices(4, units)["same"])
        for change in ({"provenance": {"devices_sha256": "b"}}, {"seed": 5}, {"provenance": {}}):
            self.assertFalse(record.same_devices(4, {**units, "y": {**unit, **change}})["same"])

    def test_halved_step_repeats_cover_only_draws_reading_no_further_out(self):
        read = {0: -4.4, 1: -4.3, 2: -4.5, 3: -4.6}
        pairs = {"nominal": {"draw": 0, "repeated": True, "agrees": True},
                 "worst": {"draw": 3, "repeated": False, "agrees": False},
                 "draw 2": {"draw": 2, "repeated": True, "agrees": True}}
        self.assertEqual([record.covered(pairs, d, read) for d in read], [True, True, True, False])
        pairs["worst"].update(repeated=True)
        self.assertFalse(any(record.covered(pairs, d, read) for d in read))
        pairs["worst"].update(agrees=True)
        self.assertTrue(all(record.covered(pairs, d, read) for d in read))
        del pairs["nominal"]
        self.assertFalse(any(record.covered(pairs, d, read) for d in read))


class CommittedRecordTests(unittest.TestCase):
    def test_regrading_the_record_gives_its_verdicts(self):
        directory = Path(record.HERE) / "records" / "2027-01-02-01"
        units = mismatch.campaign.load(directory / "units.json.gz")
        kept = json.loads((directory / "summary.json").read_text())
        summary, _ = record.evaluate(units)
        for name in ("rows", "high_esr"):
            self.assertEqual(json.loads(json.dumps(summary[name])), kept[name])


if __name__ == "__main__":
    unittest.main()
