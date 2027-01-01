"""Pure parts of ``sim/pierce/margin.py``: the run 1 grading rules. No PDK."""

import hashlib
import json
import math
import shutil
import struct
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pierce"))

import margin  # noqa: E402


def sweep(f_mhz, r_neg, reactance=-1000.0):
    lo, hi = margin.window(f_mhz)
    step = (hi - lo) / (margin.POINTS - 1)
    return [[lo + k * step, -r_neg, reactance] for k in range(margin.POINTS)]


AC_RECORD = margin.HERE / "records" / "2026-12-30-06"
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
        duplicate = [good[0], *good[:-2], good[-1]]
        for samples in (None, [], good[:-1], nan, duplicate, [*good[:-1], good[-1][:2]],
                        sweep(16, 500.0)):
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
        record = AC_RECORD
        summary = json.loads((record / "summary.json").read_text())
        for campaign, filename in (("margin", "margin.csv.gz"), ("gain_removed", "removed.csv.gz")):
            with self.subTest(campaign=campaign):
                rows = margin.read_csv(record / filename)
                counts = Counter(row["status"] for row in rows)
                self.assertEqual(len(rows), 33750)
                self.assertEqual(counts, Counter(summary[campaign]["counts"]))
                self.assertEqual(margin.overall(rows), summary[campaign]["verdict"])

    def test_unavailable_shard_keeps_misses_but_makes_campaign_incomplete(self):
        rows = margin.read_csv(AC_RECORD / "removed.csv.gz")
        self.assertEqual(margin.overall(rows), "miss")
        self.assertEqual(margin.overall(rows[1350:]), "incomplete")
        self.assertEqual(margin.overall([rows[-1], *rows[1:]]), "incomplete")
        for row in rows[:1350]:
            row.update(status="incomplete", margin=None)
        summary, _ = margin.summarize(rows)
        self.assertEqual(summary["verdict"], "incomplete")
        self.assertEqual(summary["counts"], {"incomplete": 1350, "miss": 32400, "pass": 0})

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


class TableTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.unit = Path(tmp.name)
        self.circuits = margin.CIRCUITS[:2]
        self.op = self.unit / "op.txt"
        self.op.write_text("1.62 0 0.0005 0.6 0.6\n1.62 1 0.0005 0.6 0.6\n")
        self.sweeps = [[f"{f} {tag} {re} {im}" for f, re, im in sweep(mhz, 300)]
                       for tag, mhz in enumerate(margin.FREQS_MHZ * 2)]

    def rows(self):
        lines = [line for group in self.sweeps for line in group]
        (self.unit / "ac.txt").write_text("\n".join(lines))
        rows, _ = margin.unit_rows(self.unit, "tt", "nom", "nom", self.circuits)
        return rows

    def test_invalid_bias_invalidates_only_its_five_frequencies(self):
        for bad in ("1.62 0 nan nan nan", "1.62 0 0.1 bad 1", "1.62 0 0.1 1",
                    "1.62 0.5 0.1 1 1", "1.62 nan 0.1 1 1", "1.62 -1 0.1 1 1",
                    "1.62 0 0.1 1 1\n1.62 0 0.1 1 1"):
            with self.subTest(op=bad):
                self.op.write_text(bad + "\n1.62 1 0.0005 0.6 0.6\n")
                rows = self.rows()
                self.assertEqual([r["status"] for r in rows], ["incomplete"] * 5 + ["pass"] * 5)
                self.assertTrue(all(r["i_vdd_a"] is None for r in rows[:5]))

    def test_broken_samples_leave_independent_sweeps_usable(self):
        self.sweeps[0][-1] = self.sweeps[0][-1].split()[0]  # truncated before tag
        self.sweeps[1][20] = "20000000 1 5"                 # short tagged row
        self.sweeps[2][20] = "24000000 2 bad 0"
        self.sweeps[3][20] = "28000000 3 -300 inf"
        self.sweeps[4][20] = "32000000 4.5 -300 -1000"      # must not alias tag 4
        self.sweeps[5][20] = self.sweeps[5][19]             # wrong interior frequency
        self.assertEqual([r["status"] for r in self.rows()], ["incomplete"] * 6 + ["pass"] * 4)


class ProvenanceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.netlist = self.tmp / "osc.spice"
        shutil.copyfile(margin.run.NETLIST, self.netlist)
        pdk = SimpleNamespace(path=self.tmp / "sky130A")
        for mock in (patch.object(margin.run, "NETLIST", self.netlist),
                     patch.object(margin, "find_pdk", return_value=pdk),
                     patch.object(margin.passives, "model_lines", return_value=[])):
            mock.start()
            self.addCleanup(mock.stop)

    def test_ac_collection_uses_generation_digest_and_rejects_mixed_netlists(self):
        ac, removed = self.tmp / "ac", self.tmp / "removed"
        digest = hashlib.sha256(self.netlist.read_bytes()).hexdigest()
        with patch.object(margin, "PROCESSES", ("tt",)), patch.object(
                margin, "PASSIVES", (("nom", "nom"),)):
            margin.write_decks("margin", ac)
            margin.write_decks("removed", removed)
            self.netlist.write_text(self.netlist.read_text().replace("m=80", "m=79"))
            record = self.tmp / "record"
            margin.collect(ac, removed, record)
            summary = json.loads((record / "summary.json").read_text())
            for name in ("margin", "gain_removed"):
                self.assertEqual(summary[name]["provenance"]["netlist_sha256"], digest)
            self.assertEqual(summary["margin"]["csv_sha256"],
                             hashlib.sha256((record / "margin.csv.gz").read_bytes()).hexdigest())

            newer = self.tmp / "newer-removed"
            margin.write_decks("removed", newer)
            with self.assertRaisesRegex(ValueError, "different netlists"):
                margin.collect(ac, newer, self.tmp / "mixed")
            self.assertFalse((self.tmp / "mixed").exists())
            (ac / "tt_rnom_cnom.spice").write_text("* changed AC deck")
            with self.assertRaisesRegex(ValueError, "decks differ"):
                margin.collect(ac, removed, self.tmp / "changed")

    def test_esr_generation_binds_the_seeded_decks_to_the_ac_archive(self):
        decks = self.tmp / "esr"
        margin.esr_decks(AC_RECORD, decks)
        inputs, cases = margin.esr_inputs(AC_RECORD)
        generated = json.loads((decks / "inputs.json").read_text())
        self.assertEqual(generated["margin_csv_sha256"], inputs["margin_csv_sha256"])
        self.assertEqual(len(cases), 10)
        for uid, case in cases.items():
            xtal = margin.fixture(case["crystal"], case["f_mhz"], case["cl_pf"])
            seeded, = margin.run.seeded_crystal(xtal.with_esr(2 * case["r_neg_ohm"]))
            self.assertIn(seeded, (decks / f"{uid}.spice").read_text())
        self.assertEqual(margin.run.I_SEED, 0.5e-9)

        self.netlist.write_text(self.netlist.read_text().replace("m=80", "m=79"))
        with self.assertRaisesRegex(ValueError, "checkout netlist differs"):
            margin.esr_decks(AC_RECORD, self.tmp / "wrong-netlist")
        # Collection uses the simulated inputs even after the checkout moves.
        output = self.tmp / "follow-up"
        margin.esr_collect(AC_RECORD, decks, output)
        collected = json.loads((output / "high-esr.json").read_text())
        self.assertEqual(collected["provenance"]["netlist_sha256"], inputs["netlist_sha256"])
        self.assertTrue(all(r["verdict"] == "incomplete" for r in collected["cases"].values()))

        (decks / "N_nominal.spice").write_text("* stale unseeded deck")
        with self.assertRaisesRegex(ValueError, "decks differ"):
            margin.esr_collect(AC_RECORD, decks, self.tmp / "wrong-decks")

    def test_esr_collection_checks_the_ac_csv_and_the_worker_deck(self):
        decks = self.tmp / "esr"
        margin.esr_decks(AC_RECORD, decks)
        record = self.tmp / "other-ac"
        record.mkdir()
        for name in ("summary.json", "margin.csv.gz", "SHA256SUMS"):
            shutil.copyfile(AC_RECORD / name, record / name)
        summary = json.loads((record / "summary.json").read_text())
        for campaign in ("margin", "gain_removed"):
            summary[campaign]["provenance"]["netlist_sha256"] = "a" * 64
        margin.run.dump(record / "summary.json", summary)
        margin.checksums(record)
        with self.assertRaisesRegex(ValueError, "transient inputs differ"):
            margin.esr_collect(record, decks, self.tmp / "result")
        with (record / "margin.csv.gz").open("ab") as handle:
            handle.write(b"edited")
        with self.assertRaisesRegex(ValueError, "differs from SHA256SUMS"):
            margin.esr_collect(record, decks, self.tmp / "result")

        unit = decks / "out" / "H_nominal"
        unit.mkdir(parents=True)
        (unit / "out.raw").touch()
        margin.run.dump(decks / "report.json", {"units": [
            {"id": unit.name, "deck_sha256": "0" * 64}]})
        with self.assertRaisesRegex(ValueError, "cannot match simulated deck"):
            margin.esr_collect(AC_RECORD, decks, self.tmp / "result")

    def test_esr_collector_grades_only_readable_waveforms(self):
        decks, result = self.tmp / "esr", self.tmp / "record"
        step = 1 / (24e6 * margin.ESR_EXPORT)
        with patch.object(margin, "ESR_STOP", 256 * step):
            margin.esr_decks(AC_RECORD, decks)
            for uid in ("N_nominal", "H_nominal", "H_nominal_half", "N_nominal_half"):
                unit = decks / "out" / uid
                unit.mkdir(parents=True)
                shutil.copyfile(decks / f"{uid}.spice", unit / f"{uid}.spice")
                header = ("Title: control\nNo. Variables: 4\nNo. Points: 257\nVariables:\n"
                          "0 time time\n1 vd voltage\n2 i(im) current\n3 v(clock) voltage\n")
                if uid == "H_nominal_half":
                    header = header.replace("v(clock)", "v(other)")
                body = b"".join(struct.pack("=4d", i * step, 0, math.exp(-i / 32) * 1e-6,
                                            math.nan if uid == "H_nominal" and i >= 192 else 0)
                                for i in range(257))
                if uid == "N_nominal_half":
                    body = body[:-1]
                (unit / "out.raw").write_bytes(header.encode() + b"Binary:\n" + body)
            margin.esr_collect(AC_RECORD, decks, result)
        cases = json.loads((result / "high-esr.json").read_text())["cases"]
        self.assertEqual(cases["N_nominal"]["verdict"], "fail")
        self.assertEqual(cases["H_nominal"]["reason"], "non-finite sample")
        for uid in ("H_nominal", "H_nominal_half", "N_nominal_half"):
            self.assertEqual(cases[uid]["verdict"], "incomplete")
            self.assertNotIn("clock_edges_last_quarter", cases[uid])

    def test_a_lengthened_window_is_recorded_apart_from_the_control(self):
        decks, result = self.tmp / "long", self.tmp / "record"
        for only, stop in ((["H_leastmargin"], margin.ESR_STOP), ([], 1e-3),
                           (["H_leastmargin"], margin.ESR_STOP / 2), (["H_other"], 1e-3)):
            with self.assertRaises(ValueError):
                margin.esr_decks(AC_RECORD, decks, only=only, stop=stop)
        margin.esr_decks(AC_RECORD, decks, only=["H_leastmargin"], stop=1e-3)
        self.assertEqual([p.stem for p in decks.glob("*.spice")], ["H_leastmargin"])
        self.assertIn(" 0.001 0 ", (decks / "H_leastmargin.spice").read_text())
        margin.esr_collect(AC_RECORD, decks, result)
        self.assertFalse((result / "high-esr.json").exists())
        cases = json.loads((result / "high-esr-window.json").read_text())["cases"]
        self.assertEqual(list(cases), ["H_leastmargin"])
        self.assertEqual(cases["H_leastmargin"]["stop_s"], 1e-3)
        self.assertEqual(cases["H_leastmargin"]["verdict"], "incomplete")


class DecayTests(unittest.TestCase):
    T = [i * 1e-7 for i in range(4001)]

    def test_decaying_current_and_idle_clock_is_the_required_failure(self):
        im = [1e-6 * math.exp(-t / 50e-6) for t in self.T]
        got = margin.decay(self.T, im, [0.0] * len(self.T), 1.8, 4e-4)
        self.assertEqual(got["verdict"], "fail")

    def test_sustained_current_is_not_shown(self):
        got = margin.decay(self.T, [1e-6] * len(self.T), [0.0] * len(self.T), 1.8, 4e-4)
        self.assertEqual(got["verdict"], "not shown")

    def test_a_peak_on_a_shared_edge_counts_in_both_windows(self):
        t = [i / 4 for i in range(33)]  # every window edge is an exact sample
        im = [10.0 ** -s for s in t]
        clk = [0.0] * len(t)
        self.assertEqual(margin.decay(t, im, clk, 1.8, 8.0)["verdict"], "fail")
        # Between the peaks of the sixth and seventh windows, on the edge the
        # seventh shares with the eighth: both read it, so they do not fall.
        spike = 5e-6
        im[t.index(7.0)] = -spike
        got = margin.decay(t, im, clk, 1.8, 8.0)
        self.assertEqual(got["im_peak_a_per_eighth"][6:], [spike, spike])
        self.assertEqual(got["verdict"], "not shown")

    def test_a_window_without_samples_is_incomplete(self):
        t = [0.0, 0.5, 8.0]
        got = margin.decay(t, [0.0] * 3, [0.0] * 3, 1.8, 8.0)
        self.assertEqual(got["reason"], "empty decay window")

    def test_gaps_and_nonmonotonic_time_are_incomplete(self):
        for t in (self.T[1:], [*self.T[:100], *self.T[101:]],
                  [*self.T[:100], *self.T[99:]], [*self.T[:-1], math.nan]):
            got = margin.decay(t, [0.0] * len(t), [0.0] * len(t), 1.8, 4e-4, export_step=1e-7)
            self.assertEqual(got["verdict"], "incomplete")

    def test_the_snapped_last_interval_is_not_a_gap(self):
        # The last interval as ngspice wrote it: 4 ppm over the export step.
        t = [*self.T[:-2], self.T[-2] - 4e-13, self.T[-1]]
        im = [1e-6 * math.exp(-x / 50e-6) for x in t]
        got = margin.decay(t, im, [0.0] * len(t), 1.8, 4e-4, export_step=1e-7)
        self.assertEqual(got["verdict"], "fail")

    def test_short_record_is_incomplete(self):
        got = margin.decay(self.T[:100], [0.0] * 100, [0.0] * 100, 1.8, 4e-4)
        self.assertEqual(got["verdict"], "incomplete")


if __name__ == "__main__":
    unittest.main()
