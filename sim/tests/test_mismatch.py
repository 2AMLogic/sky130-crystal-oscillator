"""Run 3 campaign: seeded decks, drawn devices and the per-draw verdicts. No PDK."""

import copy
import gzip
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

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


RECORD = Path(record.HERE) / "records" / "2027-01-02-02"


class CommittedRecordTests(unittest.TestCase):
    def test_regrading_the_record_gives_its_verdicts(self):
        units = record.load_cache([RECORD])
        kept = json.loads((RECORD / "summary.json").read_text())
        summary, _ = record.evaluate(units)
        for name in ("rows", "high_esr", "current_pairs", "failed_units"):
            self.assertEqual(json.loads(json.dumps(summary[name])), kept[name])


class MeasuredPairTests(unittest.TestCase):
    """Repeats added to, or withheld from, the measurements of the record."""

    @classmethod
    def setUpClass(cls):
        cls.all_units = record.load_cache([RECORD])

    def units(self, *draws):
        return copy.deepcopy({k: u for k, u in self.all_units.items() if u["draw"] in draws})

    def verdicts(self, units, name):
        """Of the drawn circuits; the nominal one occupies no row."""
        return {d: e["verdict"][name] for d, e in record.evaluate(units)[1].items()
                if d != mismatch.NOMINAL}

    def repeat(self, units, source, uid, **change):
        """``source`` again at half the step, as a run of its own would return it."""
        unit = copy.deepcopy(units[source])
        unit.update(uid=uid, div=2 * unit["div"], **change)
        unit["provenance"]["deck_sha256"] = hashlib.sha256(uid.encode()).hexdigest()
        if "clock" in unit:
            unit["clock"]["step_shift_ppm"] /= 4
            unit["clock"]["raw_error_ppm"] = (unit["clock"]["corrected_error_ppm"]
                                              + unit["clock"]["step_shift_ppm"])
        units[uid] = unit
        return unit

    def fine_grid(self, units, draw, crystal):
        for i in range(3):
            stem = f"d{draw:03d}_orbit_{crystal}_i{i}"
            unit = self.repeat(units, f"{stem}_t200", f"{stem}_t400")
            for key in ("vpp_v", "i_supply_a", "i_supply_a_before"):
                unit[key] *= 1.0002

    # DRIVE and I-ACT

    def test_an_estimated_step_error_is_not_a_measured_pair(self):
        units = self.units(0, 1, 2, 143)
        for draw, measured in ((2, True), (143, False)):
            solved = record.solver(draw, units)(mismatch.condition(draw, "H"), None, None)
            self.assertEqual(solved["pair"]["agrees"], measured)
            self.assertEqual(bool(solved.get("step_estimated")), not measured)

    def test_a_new_worst_draw_without_its_repeat_is_incomplete(self):
        names = ("DRIVE N", "DRIVE H", "I-ACT N", "I-ACT H")
        for name in names:
            self.assertEqual(set(self.verdicts(self.units(0, 1, 2), name).values()), {"pass"})
        units = self.units(0, 1, 2, 143)
        for name in names:
            self.assertEqual(self.verdicts(units, name),
                             {1: "pass", 2: "pass", 143: "incomplete"})
        self.fine_grid(units, 143, "H")
        for name in ("DRIVE H", "I-ACT H"):
            self.assertEqual(set(self.verdicts(units, name).values()), {"pass"})
        self.assertEqual(self.verdicts(units, "DRIVE N")[143], "incomplete")

    # Extending a record

    def test_a_record_is_timed_again_when_an_orbit_is_added(self):
        units = self.units(0, 1, 2, 143)
        uid = "d143_start_H_t100"
        before = units[uid]["startup_measurement"]
        self.fine_grid(units, 143, "H")
        self.assertEqual(self.verdicts(units, "START H")[143], "pass")
        self.assertEqual(self.verdicts(units, "DUTY / LEVEL H")[143], "pass")
        record.fold(units)
        after = units[uid]["startup_measurement"]
        self.assertEqual(len(after["orbit_inputs"]), 6)
        self.assertNotEqual(after["reference"], before["reference"])

    def test_times_against_another_orbit_are_refused(self):
        units = self.units(0, 1, 2, 143)
        self.fine_grid(units, 143, "H")
        del units["d143_start_H_t100"]["timing"]
        with self.assertRaisesRegex(ValueError, "another orbit"):
            record.evaluate(units)

    def test_an_orbit_beyond_the_kept_cycles_is_incomplete(self):
        units = self.units(0, 1, 2, 143)
        self.fine_grid(units, 143, "H")
        for span in units["d143_start_H_t100"]["timing"]["covers"].values():
            span[:] = [span[0], span[0]]
        entry = record.evaluate(units)[1][143]
        self.assertEqual(entry["verdict"]["START H"], "incomplete")
        self.assertIn("do not cover", entry["reasons"]["H"])

    # FREQ

    def frequency_units(self):
        """Repeats of N at the nominal circuit and at the furthest draw."""
        units = self.units(0, 1, 2, 110)
        for d in (0, 110):
            self.repeat(units, f"d{d:03d}_start_N_t200", f"d{d:03d}_start_N_t400")
        return units

    def test_measured_clock_repeats_cover_every_draw(self):
        self.assertEqual(set(self.verdicts(self.frequency_units(), "FREQ N").values()), {"pass"})

    def test_a_clock_repeat_has_to_be_the_same_run_at_half_the_step(self):
        def relabelled(u):  # the base run under the repeat's identifier
            u.update(div=200)

        def one_deck(u):
            u["provenance"]["deck_sha256"] = units["d110_start_N_t200"]["provenance"]["deck_sha256"]

        def coarse_steps(u):
            u["clock"]["step_shift_ppm"] *= 4

        def other_length(u):
            u["stop_s"] *= 2

        def other_devices(u):
            u["provenance"]["devices_sha256"] = "0" * 64

        def other_condition(u):
            u["condition"]["temp_c"] = 125

        for change in (relabelled, one_deck, coarse_steps, other_length, other_devices, other_condition):
            units = self.frequency_units()
            change(units["d110_start_N_t400"])
            with self.subTest(change.__name__):
                self.assertNotIn("pass", self.verdicts(units, "FREQ N").values())

    # I-OFF

    def standby_units(self):
        units = self.units(0, 1, 2)
        for d in (0, 1):
            self.repeat(units, f"d{d:03d}_standby_quiet", f"d{d:03d}_standby_quiet_t100",
                        max_step_s=1 / 24e6 / 100)
        return units

    def test_measured_standby_repeats_cover_every_draw(self):
        self.assertEqual(set(self.verdicts(self.standby_units(), "I-OFF quiet").values()), {"pass"})

    def test_both_standby_runs_have_to_be_settled_and_resolved(self):
        def no_evidence(u):
            del u["before_fall"]
            u["window_problems"] = {"before_fall": "gap exceeds the deck maximum timestep"}

        def reported_gap(u):
            u["window_problems"] = {"current": "gap exceeds the deck maximum timestep"}

        def late_first_cycle(u):
            u["before_fall"]["first_cycle_start_s"] += 1e-6

        for change in (no_evidence, reported_gap, late_first_cycle):
            for uid in ("d001_standby_quiet_t100", "d001_standby_quiet"):
                units = self.standby_units()
                change(units[uid])
                with self.subTest(change.__name__, uid=uid):
                    self.assertNotIn("pass", self.verdicts(units, "I-OFF quiet").values())
        for step in (None, 1 / 24e6 / 50):
            units = self.standby_units()
            units["d001_standby_quiet_t100"]["max_step_s"] = step
            with self.subTest(step=step):
                self.assertNotIn("pass", self.verdicts(units, "I-OFF quiet").values())

    # Missing and failed evidence

    def test_a_high_esr_run_without_the_ac_sweep_is_incomplete(self):
        units = self.units(0, 1, 2, 142)
        self.assertEqual(record.evaluate(units)[0]["high_esr"]["d142_esr_H"]["control"], "fails to start")
        del units["d142_ac"]
        summary, draws = record.evaluate(units)
        control = summary["high_esr"]["d142_esr_H"]
        self.assertEqual((control["control"], control["failed_to_start"]), ("incomplete", False))
        self.assertEqual(draws[142]["verdict"]["MARGIN H"], "incomplete")

    def test_a_failed_repeat_is_asked_for_again(self):
        units = self.units(0, 1, 2)
        uid = "d000_warm_H_t400"
        self.assertIn(uid, {u["uid"] for u in record.follow_up(units)})
        self.repeat(units, "d000_warm_H_t200", uid)
        self.assertNotIn(uid, {u["uid"] for u in record.follow_up(units)})
        units[uid]["error"] = "TimeoutExpired"
        self.assertIn(uid, {u["uid"] for u in record.follow_up(units)})


class TimingTests(unittest.TestCase):
    def test_kept_cycles_give_the_times_of_the_whole_record(self):
        rows = [[k / 24e6, 1 - 0.9 * 2.718281828 ** (-k / 900), 1 - 0.95 * 2.718281828 ** (-k / 900)]
                for k in range(1, 12001)]
        rows[5][1] = 2.0  # a swing spike at enable does not hold
        named = [dict(t_end=t, vpp=v, irms=i) for t, v, i in rows]
        kept = record.timing_evidence(named, {"vpp_v": [1.0, 1.0002], "irms_a": [0.9999, 1.0]})
        self.assertLess(len(kept["hold"]) + len(kept["settling"]), len(rows) / 4)
        for shift in (-0.0014, -0.0003, 0.0, 0.0007, 0.0012):
            solved = {"inputs": {}, "interval": {"vpp_v": [1 + shift, 1.0002 + shift],
                                                 "irms_a": [0.9999 + shift, 1.0 + shift]}}
            self.assertEqual(record.measure_start({"timing": kept}, solved),
                             record.measure_start({"cycles": rows}, solved))
        solved["interval"]["irms_a"] = [1.01, 1.01]
        self.assertIsNone(record.measure_start({"timing": kept}, solved))

    def test_a_record_that_never_settles_is_kept_whole(self):
        rows = [dict(t_end=k / 24e6, vpp=k / 1000, irms=k / 1000) for k in range(1, 950)]
        self.assertIsNone(record.timing_evidence(rows, {"vpp_v": [1, 1], "irms_a": [1, 1]}))


class PackTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def unit(self, uid="d003_ac", **change):
        """An AC reduction whose deck digest is that of its real deck."""
        deck = mismatch.build(PDK, 3, "ac", {}, NETLIST)
        row = {"status": "pass", "margin": 5.0, "r_neg_ohm": 300.0}
        return {"uid": uid, "draw": 3, "seed": 3, "kind": "ac", "rows": {"N": row, "H": row},
                "provenance": {
                    "job_id": "local", "deck_sha256": hashlib.sha256(deck.encode()).hexdigest(),
                    "netlist_sha256": hashlib.sha256(NETLIST.encode()).hexdigest(),
                    "devices_sha256": "a", "pdk_stamp": "p", "engine_version": "47"}, **change}

    def put(self, job, unit):
        path = self.root / "cache" / job / "files" / "mm-out" / f"{unit['uid']}.json.gz"
        path.parent.mkdir(parents=True)
        path.write_bytes(gzip.compress(json.dumps(unit).encode()))

    def failed(self):
        unit = self.unit(error="TimeoutExpired: 3300 s")
        del unit["provenance"]["devices_sha256"], unit["rows"]
        return unit

    def test_an_existing_record_is_not_packed_over(self):
        target = self.root / "record"
        target.mkdir()
        (target / "units.json.gz").write_bytes(b"measurements")
        self.put("rs-a/s00", self.unit())
        with self.assertRaisesRegex(ValueError, "new or empty"):
            record.pack(target, [self.root / "cache"], PDK)
        self.assertEqual([(p.name, p.read_bytes()) for p in target.iterdir()],
                         [("units.json.gz", b"measurements")])

    def test_nothing_is_published_from_an_empty_cache_or_a_wrong_deck(self):
        (self.root / "empty").mkdir()
        with self.assertRaisesRegex(ValueError, "no units"):
            record.pack(self.root / "record", [self.root / "empty"], PDK)
        unit = self.unit()
        unit["provenance"]["deck_sha256"] = "0" * 64
        self.put("rs-a/s00", unit)
        with self.assertRaisesRegex(ValueError, "do not give the simulated deck"):
            record.pack(self.root / "record", [self.root / "cache"], PDK)
        self.assertEqual({p.name for p in self.root.iterdir()}, {"empty", "cache"})

    def test_a_failed_attempt_stays_on_record_beside_its_retry(self):
        self.put("rs-a/s00", self.failed())
        self.put("rs-b/s00", self.unit())
        self.put("rs-c/s01", self.unit())
        target = self.root / "record"
        record.pack(target, [self.root / "cache"], PDK)
        manifest = json.loads((target / "fleet-jobs.json").read_text())
        self.assertEqual([(x["uid"], x["job"], x["problem"]) for x in manifest["failed_attempts"]],
                         [("d003_ac", "rs-a-s00", "TimeoutExpired: 3300 s")])
        self.assertEqual(manifest["repeated_units"]["d003_ac"]["jobs"], ["rs-b-s00", "rs-c-s01"])
        self.assertTrue(manifest["repeated_units"]["d003_ac"]["identical"])
        unit = record.load_cache([target])["d003_ac"]
        self.assertEqual(unit["provenance"]["job_id"], "rs-b-s00")
        # A later record built on this one keeps the manifest.
        self.assertEqual(record.evidence([target]), manifest)


class WorkerTests(unittest.TestCase):
    def test_a_standby_run_keeps_its_largest_solver_step(self):
        waves = {"fall.raw": {"time": [0.0, 1.0, 2.5]}, "window.raw": {"time": [9.0, 10.0]}}
        with mock.patch.object(mismatch.run, "read_raw", lambda path: waves[path.name]), \
                mock.patch.object(mismatch.pvt, "standby_unit", lambda unit, meta: {"i_off_a": 1e-9}):
            self.assertEqual(mismatch.reduce("standby", Path("."), {}),
                             {"i_off_a": 1e-9, "max_step_s": 1.5})

    def test_a_unit_asked_for_twice_runs_once(self):
        ran = []
        submit = mismatch.once(lambda draw, plan: ran.append(plan[0]) or len(ran))
        plan = ("d001_ac", "ac", {"removed": False})
        self.assertEqual(submit(1, plan), submit(1, plan))
        self.assertEqual(ran, ["d001_ac"])
        with self.assertRaises(ValueError):
            submit(1, ("d001_ac", "ac", {"removed": True}))


if __name__ == "__main__":
    unittest.main()
