"""Settled values: the periodic-orbit solver and the interval rules. No PDK."""

import cmath
import hashlib
import json
import math
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(SIM / "pierce"))

import periodic  # noqa: E402
import run  # noqa: E402

from harness import fixtures, verdicts  # noqa: E402
from harness import orbit as hb  # noqa: E402
from harness.pdk import Pdk  # noqa: E402

F = 24e6
T = 1.0 / F


def slow_trace(t_end_s: float) -> list[dict]:
    """Spec section 5's slow-settling trace, one row per 24 MHz cycle, as both
    swing and motional current. Its settled value is 1."""
    k = ((1 - 0.015 * math.exp(-1.5 / 30)) / 0.9 - 1) * math.exp(1.5 / 0.08)
    rows = []
    for n in range(1, int(t_end_s * F) + 1):
        ms = n * T * 1e3
        a = (1 - 0.015 * math.exp(-ms / 30)) / (1 + k * math.exp(-ms / 0.08))
        rows.append({"t_end": n * T, "vpp": a, "irms": a})
    return rows


class SlowSettlingTests(unittest.TestCase):
    """The trace crosses 90 % at 1.5 ms but is within 1 % only after 12 ms."""

    @classmethod
    def setUpClass(cls):
        cls.rows = slow_trace(30e-3)
        cls.t = [r["t_end"] for r in cls.rows]
        cls.y = [r["vpp"] for r in cls.rows]

    def upto(self, t_end):
        n = int(t_end * F)
        return self.t[:n], self.y[:n]

    def test_the_interval_contains_the_true_settled_value(self):
        for t_end in (10e-3, 20e-3, 30e-3):
            t, y = self.upto(t_end)
            # 40 ms: a declared slowest time constant above the true 30 ms.
            lo, hi = verdicts.tail_interval(t, y, 40e-3, 2e-3)
            self.assertLessEqual(lo, 1.0)
            self.assertGreaterEqual(hi, 1.0)
            self.assertGreater(hi - lo, 1.0 - y[-1])

    def test_too_small_a_time_constant_is_not_a_bound(self):
        t, y = self.upto(10e-3)
        self.assertLess(verdicts.tail_interval(t, y, 10e-3, 2e-3)[1], 1.0)

    def test_it_fails_the_10_ms_settled_check(self):
        references = {"vpp": [1.0, 1.0], "irms": [1.0, 1.0]}
        settled = verdicts.settled_time(self.rows, references, 0.01)
        self.assertAlmostEqual(settled, 12.2e-3, delta=0.2e-3)
        times = periodic.start_times(self.rows, {"vpp_v": [1.0, 1.0], "irms_a": [1.0, 1.0]})
        self.assertAlmostEqual(times["t90_s"][1], 1.5e-3, delta=1e-5)
        self.assertEqual(periodic.grade_start("H", times), "fail")
        self.assertEqual(periodic.grade_start("N", times), "pass")  # N: 90 % by 2 ms

    def test_it_still_fails_with_the_derived_interval(self):
        t, y = self.upto(30e-3)
        value = verdicts.tail_interval(t, y, 40e-3, 2e-3)
        times = periodic.start_times(self.rows, {"vpp_v": value, "irms_a": value})
        self.assertGreater(times["t_settled_s"], 10e-3)

    def test_a_record_that_ends_outside_the_band_has_no_settled_time(self):
        rows = self.rows[:int(10e-3 * F)]
        times = periodic.start_times(rows, {"vpp_v": [1.0, 1.0], "irms_a": [1.0, 1.0]})
        self.assertIsNone(times["t_settled_s"])
        self.assertEqual(periodic.grade_start("H", times), "incomplete")

    def test_the_drift_extrapolation_is_not_a_bound_on_it(self):
        """Why ``settling`` does not qualify under spec section 4."""
        _, y = self.upto(30e-3)
        result = verdicts.settling(y[-512:], 0.01)
        self.assertTrue(result["settled"])
        self.assertLess(result["remaining"], (1.0 - y[-1]) / 1000.0)


class IntervalGradingTests(unittest.TestCase):
    def test_frequency_offset_by_200_ppm_fails(self):
        f = F * (1 + 200e-6)
        error = verdicts.frequency_error_ppm([f - 1.0, f + 1.0], F)
        self.assertEqual(verdicts.grade_interval(error, floor=-100, ceiling=100), "fail")

    def test_an_interval_across_a_limit_is_incomplete(self):
        self.assertEqual(verdicts.grade_interval([99, 101], ceiling=100), "incomplete")
        self.assertEqual(verdicts.grade_interval([1, 2], floor=1, ceiling=2), "pass")
        self.assertEqual(verdicts.grade_interval([3, 4], ceiling=2), "fail")

    def test_active_current_ceiling_at_typical_depends_on_the_fixture(self):
        orbit = {
            "harmonic_fraction": 0.0, "errors": {"x_port_ohm": 0.0},
            "frequency_hz": F, "x_port_ohm": 600.0, "current_a": 0.9e-3,
            "drive_w": 24.3e-6, "i_supply_a": 0.9e-3, "vpp_v": 1.4,
            "duty_min": 0.49, "duty_max": 0.51,
        }
        trace = _trace(0.9e-3 / math.sqrt(2.0), 1.4)

        def i_act(name, o):
            return periodic.intervals(name, o, o, trace)["verdict"]["i_act"]

        self.assertEqual(i_act("N", orbit), "fail")
        self.assertEqual(i_act("H", orbit), "pass")
        self.assertEqual(i_act("H", {**orbit, "i_supply_a": 1.3e-3}), "fail")

    def test_orbit_rows_need_a_trace_that_arrives(self):
        orbit = {
            "harmonic_fraction": 0.0, "errors": {"x_port_ohm": 0.0},
            "frequency_hz": F, "x_port_ohm": 600.0, "current_a": 0.9e-3,
            "drive_w": 24.3e-6, "i_supply_a": 0.2e-3, "vpp_v": 1.4,
            "duty_min": 0.49, "duty_max": 0.51,
        }
        irms = 0.9e-3 / math.sqrt(2.0)
        near = _trace(irms, 1.4)
        # Alternate cycles 4 % either side average onto the orbit.
        ringing = _trace(irms, 1.4)
        ringing["tail_cycles"].update(irms_a=[irms * 0.96, irms * 1.04],
                                      vpp_v=[1.4 * 0.96, 1.4 * 1.04])
        for trace, grade in ((None, "incomplete"), (near, "pass"),
                             (_trace(irms, 1.3), "incomplete"), (ringing, "incomplete"),
                             ({**near, "record_ok": False}, "incomplete"),
                             ({**near, "tail_cycles": None}, "incomplete"),
                             ({**near, "tail_cycles": {**near["tail_cycles"], "count": 32}},
                              "incomplete")):
            verdict = periodic.intervals("H", orbit, orbit, trace)["verdict"]
            self.assertEqual({verdict[k] for k in ("drive", "duty", "i_act")}, {grade})
            # FREQ is a CLK_OUT count, which an orbit does not measure.
            self.assertEqual(verdict["frequency"], "incomplete")

    def test_duty_needs_the_traces_own_clock(self):
        orbit = {
            "harmonic_fraction": 0.0, "errors": {"x_port_ohm": 0.0},
            "frequency_hz": F, "x_port_ohm": 600.0, "current_a": 0.9e-3,
            "drive_w": 24.3e-6, "i_supply_a": 0.2e-3, "vpp_v": 1.4,
            "duty_min": 0.49, "duty_max": 0.51,
        }
        for clock in (None, {"one_per_cycle": False, "duty": None},
                      {"one_per_cycle": True, "duty": None},
                      {"one_per_cycle": True, "duty": [0.3, 0.5]}):
            trace = _trace(0.9e-3 / math.sqrt(2.0), 1.4)
            trace["tail_cycles"]["clock"] = clock
            verdict = periodic.intervals("H", orbit, orbit, trace)["verdict"]
            self.assertEqual((verdict["duty"], verdict["drive"]), ("incomplete", "pass"))

    def test_tail_values_need_one_common_reference(self):
        interval = {"irms_a": [467.48e-6, 467.90e-6], "vpp_v": [1.0, 1.0]}
        trace = _trace(467.7e-6, 1.0)
        self.assertTrue(periodic.arrives(trace, interval))
        trace["tail_cycles"]["irms_a"] = [462.832e-6, 472.560e-6]
        self.assertFalse(periodic.arrives(trace, interval))

    def test_an_oscillation_that_stops_is_not_at_the_end_of_the_record(self):
        t = [k * T / 32 for k in range(32 * 600 + 1)]
        alive = 32 * 300
        im = [math.sin(2 * math.pi * F * x) if k < alive else 0.0
              for k, x in enumerate(t)]
        clk = [1.8 if k < alive and (k % 32) < 16 else 0.0 for k in range(len(t))]
        rows = verdicts.cycles(SimpleNamespace(t=t, vd=im, im=im))
        tail = run.tail_cycles(rows, t, clk, 1.8)
        self.assertEqual(tail["count"], run.TAIL_CYCLES)
        self.assertFalse(tail["reaches_end"])
        whole = run.tail_cycles(rows, t[:alive], clk[:alive], 1.8)
        self.assertTrue(whole["reaches_end"] and whole["clock"]["one_per_cycle"])
        self.assertAlmostEqual(whole["clock"]["duty"][0], 0.5, delta=0.04)
        low = run.tail_cycles(rows, t[:alive], [0.0] * alive, 1.8)
        self.assertEqual(low["clock"], {"one_per_cycle": False, "duty": None})

    def test_startup_of_a_dead_or_flat_trace_and_of_s(self):
        t = [k * T / 32 for k in range(32 * 600 + 1)]
        sine = [math.sin(2 * math.pi * F * x) if k < 32 * 300 else 0.0
                for k, x in enumerate(t)]
        reference = {"vpp_v": [2.0, 2.0], "irms_a": [0.7071, 0.7071]}
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for name, crystal in (("orbit.json", "N"), ("orbit-s.json", "S")):
                (tmp / name).write_text(json.dumps({
                    "provenance": {"netlist_sha256": "abc"},
                    "crystals": {crystal: {"interval": reference}}}))
            for uid, im, grade in (("n200", sine, "incomplete"),
                                   ("n200", [0.0] * len(t), "incomplete"),
                                   ("s100", sine, "not_applicable")):
                w = SimpleNamespace(t=t, vd=im, im=im, clk=[0.0] * len(t), charge=None,
                                    vdd=1.8, t_end=t[-1], tmax=T / 32)
                with patch.object(run, "waveforms", return_value=w):
                    data = periodic.start(uid, tmp, tmp, "abc")
                self.assertEqual(data["verdict"], grade)
                self.assertIsNone(data["t_settled_s"])
                self.assertIsNotNone(data["record_problem"])

    def test_a_trace_must_be_of_the_same_netlist_and_crystal_esr(self):
        data = {"crystal": "H", "tail_irms_a": 1e-3, "tail_vpp_v": 1.0,
                "provenance": {"netlist_sha256": "abc"}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "start.json"
            path.write_text(json.dumps(data))
            self.assertEqual(periodic.read_trace(path, "abc")[0], "H")
            with self.assertRaisesRegex(ValueError, "netlist"):
                periodic.read_trace(path, "def")
            path.write_text(json.dumps({**data, "esr_ohm": 400.0}))
            with self.assertRaisesRegex(ValueError, "ESR"):
                periodic.read_trace(path, "abc")

    def test_a_short_transient_is_not_evidence_of_a_reached_orbit(self):
        t = [k * T / 32 for k in range(32 * 400 + 1)]
        sine = [math.sin(2 * math.pi * F * x) for x in t]
        w = {"time": t, "vd": sine, "im": sine, "clock": sine, "charge": t}
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(run, "read_raw", return_value=w), \
             patch.object(run, "unit_dir", return_value=Path(tmp)):
            data = run.collect_tran(Path(tmp), "n200")  # asks for 1 ms
            data["provenance"] = {"netlist_sha256": "abc"}
            path = Path(tmp) / "tran.json"
            path.write_text(json.dumps(data))
            trace = periodic.read_trace(path, "abc")[1]
        self.assertFalse(trace["record_ok"])
        interval = {"irms_a": [0.0, 10.0], "vpp_v": [0.0, 10.0]}
        self.assertFalse(periodic.arrives(trace, interval))

    def test_uncertain_settling_stays_incomplete_past_the_deadline(self):
        reference = {"vpp_v": [1.0, 1.1], "irms_a": [1.0, 1.1]}
        rows = [{"t_end": t, "vpp": 1.05, "irms": 1.05} for t in (9e-3, 11e-3)]
        times = periodic.start_times(rows, reference)
        self.assertEqual(times["t_settled_earliest_s"], 9e-3)
        self.assertIsNone(times["t_settled_s"])
        self.assertEqual(periodic.grade_start("H", times), "incomplete")

    def test_possible_settling_requires_one_reference_for_the_suffix(self):
        reference = {"vpp_v": [1.0, 1.1], "irms_a": [1.0, 1.1]}
        rows = [{"t_end": 9e-3, "vpp": 1.0, "irms": 1.05},
                {"t_end": 11e-3, "vpp": 1.1, "irms": 1.05}]
        times = periodic.start_times(rows, reference)
        self.assertEqual(times["t_settled_earliest_s"], 11e-3)
        self.assertEqual(periodic.grade_start("H", times), "fail")

    def test_swing_needs_enough_cycles_after_the_deadline(self):
        reference = {"vpp_v": [1.0, 1.0], "irms_a": [1.0, 1.0]}
        rows = [{"t_end": t, "vpp": 0.8, "irms": 0.8} for t in (1e-3, 2e-3, 3e-3)]
        times = periodic.start_times(rows, reference, hold=2)
        self.assertEqual(periodic.grade_start("N", times), "incomplete")


def _trace(irms, vpp):
    return {"record_ok": True, "tail_cycles": {
        "count": run.TAIL_CYCLES, "irms_a": [irms, irms], "vpp_v": [vpp, vpp],
        "clock": {"one_per_cycle": True, "duty": [0.5, 0.5]}}}


class CollectTranTests(unittest.TestCase):
    def test_one_cycle_extraction_feeds_analysis_envelope_and_tail(self):
        t = [k * T / 32 for k in range(32 * 700 + 1)]
        sine = [math.sin(2 * math.pi * F * x) for x in t]
        w = verdicts.Waveforms(t=t, vd=sine, im=sine, clk=[0.9 + 0.9 * y for y in sine],
                               charge=[1e-4 * x for x in t], vdd=1.8, t_end=t[-1],
                               tmax=T / 32)
        rows = verdicts.cycles(w)
        analysis = verdicts.analyze(w, fixtures.FIXTURES["N"], run.SETTINGS)
        self.assertEqual(analysis["status"], "ok")
        with patch.object(run, "waveforms", return_value=w), \
             patch.object(verdicts, "cycles", wraps=verdicts.cycles) as extract:
            data = run.collect_tran(Path("out"), "n200", Path("unit"))
        extract.assert_called_once_with(w)
        self.assertEqual(data["analysis"], analysis)
        self.assertEqual(data["envelope_t_irms_vpp"],
                         [[r["t_end"], r["irms"], r["vpp"]]
                          for r in rows[::len(rows) // 50] + rows[-1:]])
        self.assertEqual(data["tail_cycles"], run.tail_cycles(rows, w.t, w.clk, w.vdd))


class ProvenanceTests(unittest.TestCase):
    def test_collection_is_bound_to_the_netlist_the_decks_were_built_from(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            netlist = tmp / "pierce.spice"
            netlist.write_text("* generated from\n")
            digest = hashlib.sha256(netlist.read_bytes()).hexdigest()
            decks, record = tmp / "decks", tmp / "record"
            pdk = SimpleNamespace(path=tmp / "sky130A")
            with patch.object(run, "NETLIST", netlist), \
                 patch.object(run, "find_pdk", return_value=pdk), \
                 patch.object(run.passives, "model_lines", return_value=[]), \
                 patch.object(run, "collect_tran", return_value={}):
                run.write_decks("tran-n200", decks)
                unit = decks / "out" / "n200"
                unit.mkdir(parents=True)
                (unit / "out.raw").write_bytes(b"")
                shutil.copyfile(decks / "n200.spice", unit / "n200.spice")
                netlist.write_text("* checkout moved on\n")
                argv = ["run.py", "collect", "tran-n200", str(decks), str(record)]
                with patch.object(sys, "argv", argv):
                    self.assertEqual(run.main(), 0)
                    data = json.loads((record / "tran-n200.json").read_text())
                    self.assertEqual(data["provenance"]["netlist_sha256"], digest)
                    (unit / "n200.spice").write_text("* some other deck\n")
                    with self.assertRaisesRegex(ValueError, "cannot match"):
                        run.main()


    def test_one_transient_of_a_group_and_no_leftover_decks_or_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            decks, record = tmp / "decks", tmp / "record"
            decks.mkdir()
            (decks / "h100.spice").write_text("* left over from an earlier use\n")
            pdk = SimpleNamespace(path=tmp / "sky130A")
            with patch.object(run, "find_pdk", return_value=pdk), \
                 patch.object(run.passives, "model_lines", return_value=[]), \
                 patch.object(run, "collect_tran", return_value={}) as collected:
                run.write_decks("tran-n200,n400", decks)
                manifest = json.loads((decks / "inputs.json").read_text())
                self.assertEqual(set(manifest["deck_sha256"]), {"n200", "n400"})
                unit = decks / "out" / "n200"
                unit.mkdir(parents=True)
                (unit / "out.raw").write_bytes(b"")
                shutil.copyfile(decks / "n200.spice", unit / "n200.spice")
                argv = ["run.py", "collect", "tran-n200", str(decks), str(record)]
                with patch.object(sys, "argv", argv):
                    self.assertEqual(run.main(), 0)
                self.assertEqual(collected.call_args.args[1:], ("n200", unit))
                # n400 has no output; h100 was never generated here.
                for name in ("n400", "h100"):
                    argv[2] = f"tran-{name}"
                    with patch.object(sys, "argv", argv), self.assertRaises(ValueError):
                        run.main()
                argv = ["periodic.py", "start", "h100", str(decks), str(record)]
                with patch.object(sys, "argv", argv), \
                     self.assertRaisesRegex(ValueError, "no verified output"):
                    periodic.main()


class ClockTailTests(unittest.TestCase):
    """Known answer: a 40 % clock at 24 MHz, sampled 200 times a period."""

    def test_frequency_duty_and_cycle_count_over_the_last_periods(self):
        t = [k * T / 200 for k in range(200 * 300 + 1)]
        clk = [1.8 if (k % 200) < 80 else 0.0 for k in range(len(t))]
        # Cycle boundaries a quarter period clear of the clock edges.
        im = [math.cos(2 * math.pi * k / 200) for k in range(len(t))]
        tail = periodic.freq_reading(t, im, clk, 1.8, 200, solver_points=False)
        self.assertTrue(tail["complete"] and tail["toggles_once_per_period"])
        self.assertAlmostEqual(tail["f_raw_hz"], F, delta=1.0)
        self.assertAlmostEqual(tail["duty_min"], 0.4, delta=0.006)
        self.assertAlmostEqual(tail["xtal_cycles"], 256, delta=1e-6)
        self.assertAlmostEqual(periodic.trap_shift_ppm(200), -82.25, delta=0.01)
        self.assertTrue(tail["one_per_cycle"])
        # One pulse moved into the cycle before: same count, frequency and duty.
        moved = list(clk)
        base = 200 * 150
        moved[base:base + 80] = [0.0] * 80
        moved[base - 100:base - 20] = [1.8] * 80
        bad = periodic.freq_reading(t, im, moved, 1.8, 200, solver_points=False)
        self.assertAlmostEqual(bad["f_raw_hz"], F, delta=1.0)
        self.assertEqual(bad["xtal_cycles"], 256)
        self.assertFalse(bad["one_per_cycle"])
        short = periodic.freq_reading(t[:2001], im[:2001], clk[:2001], 1.8, 200, solver_points=False)
        self.assertFalse(short["complete"])


class OrbitTests(unittest.TestCase):
    """Known answer: a port that is a negative resistance falling with current
    in series with a capacitance."""

    C_PORT = 8e-12

    def r_neg(self, current):
        return 100.0 * (1.0 - (current / 1e-3) ** 2)

    def test_the_solver_recovers_amplitude_and_frequency(self):
        fixture = fixtures.NOMINAL
        currents, resistances = [0.85e-3, 0.9e-3, 0.95e-3], []
        t = [k * T / 200 for k in range(200 * 40 + 1)]
        for current in currents:
            w = 2 * math.pi * F
            z = complex(-self.r_neg(current), -1.0 / (w * self.C_PORT))
            v = -z * hb.sine_phasor(current)  # the source drives the port
            y = [(v * cmath.exp(1j * w * x)).real + 0.05 * math.cos(2 * w * x) for x in t]
            zm = hb.port_impedance(hb.harmonic(t, y, F, 40 * T, 16), current)
            resistances.append(zm.real)
            self.assertAlmostEqual(zm.imag, 1.0 / (w * self.C_PORT), delta=0.2)
            self.assertAlmostEqual(abs(hb.harmonic(t, y, F, 40 * T, 16, 2)), 0.05, delta=1e-4)
        root = hb.solve_current(currents, resistances, fixture.r_m)
        self.assertAlmostEqual(root["current"], math.sqrt(0.8) * 1e-3, delta=2e-7)
        self.assertLess(root["slope"], 0)
        x = 1.0 / (2 * math.pi * F * self.C_PORT)
        f = hb.motional_frequency(x, fixture.l_m, fixture.c_m)
        wf = 2 * math.pi * f
        self.assertAlmostEqual(wf * fixture.l_m - 1 / (wf * fixture.c_m), x, delta=1e-3)

    def test_a_rising_resistance_has_no_stable_root(self):
        with self.assertRaises(ValueError):
            hb.solve_current([1.0, 2.0], [10.0, 30.0], 20.0)

    def test_harmonic_branch_current_is_small_through_a_high_q_branch(self):
        self.assertLess(hb.harmonic_fraction([0.1 + 0j], 1e-3, F, fixtures.NOMINAL), 1e-4)

    def test_the_interval_is_wide_enough_for_both_steps(self):
        self.assertEqual(hb.interval(10.0, 12.0, 0.5), [7.5, 12.5])


class FreqReadingTests(unittest.TestCase):
    """Known answer: a 40 % clock at 24 MHz with a sinusoidal crystal current."""

    def trace(self, n: int = 200):
        t = [k * T / n for k in range(n * 300 + 1)]
        clk = [1.8 if (k % n) < 2 * n // 5 else 0.0 for k in range(len(t))]
        # Current crosses zero a quarter period clear of the clock edges.
        im = [math.sin(2.0 * math.pi * (k / n + 0.25)) for k in range(len(t))]
        return t, im, clk

    def test_frequency_and_its_bounds(self):
        out = periodic.freq_reading(*self.trace(), 1.8, 200)
        self.assertTrue(out["complete"] and out["one_per_cycle"] and out["window_one_per_cycle"])
        self.assertAlmostEqual(out["f_raw_hz"], F, delta=1.0)
        self.assertAlmostEqual(out["half_difference_ppm"], 0.0, delta=1e-3)
        # One sample spacing at each end of 256 periods; three in one period.
        self.assertAlmostEqual(out["f_uncertainty_ppm"], 2 / (200 * 256) * 1e6, delta=1e-3)
        self.assertAlmostEqual(out["duty_uncertainty"], 3 / 200, delta=1e-9)

    def test_a_clock_offset_by_200_ppm_is_read_as_such(self):
        t, im, clk = self.trace()
        out = periodic.freq_reading([x / 1.0002 for x in t], im, clk, 1.8, 200)
        self.assertAlmostEqual((out["f_raw_hz"] / F - 1.0) * 1e6, 200.0, delta=0.01)

    def read_unit(self, t, im, clk):
        """``periodic.freq`` of a synthetic record that ends at the stop time
        of ``fn200``."""
        shift = run.TRANSIENTS["fn200"][3] - t[-1]
        w = {"time": [x + shift for x in t], "vd": list(im), "im": im,
             "clock": clk, "charge": list(t)}
        with patch.object(run, "read_raw", return_value=w):
            return periodic.freq("fn200", Path("unit"))

    def assert_no_reading(self, out):
        self.assertFalse(out["complete"])
        for key in ("f_raw_hz", "duty_min", "raw_error_ppm", "corrected_error_ppm"):
            self.assertNotIn(key, out)

    def test_a_full_record_is_read(self):
        out = self.read_unit(*self.trace())
        self.assertTrue(out["complete"] and out["record_problem"] is None)
        self.assertEqual(out["window_amplitude"]["periods"], 256)
        self.assertEqual(out["window_amplitude"]["window_s"], out["window_s"])

    def test_current_and_swing_cover_each_of_the_measured_clock_periods(self):
        t, sine, clk = self.crystal_after_clock(0.85, lag=0)
        # The measured cycles are 44..299. Include a smaller first cycle, a
        # larger last cycle, and different current and voltage amplitudes.
        current = {15: 7, 44: 0.5, 299: 1.5, 300: 7}
        voltage = {15: 8, 44: 2, 299: 0.25, 300: 8}
        im = [v * current.get(k // 200, 1) for k, v in enumerate(sine)]
        vd = [v * voltage.get(k // 200, 1) for k, v in enumerate(sine)]
        out = periodic.freq_reading(t, im, clk, 1.8, 200, vd=vd)
        amplitude = out["window_amplitude"]
        self.assertEqual(amplitude["periods"], 256)
        self.assertEqual(amplitude["window_s"], out["window_s"])
        self.assertAlmostEqual(amplitude["irms_a"][0], 0.5 / math.sqrt(2), delta=1e-4)
        self.assertAlmostEqual(amplitude["irms_a"][1], 1.5 / math.sqrt(2), delta=1e-4)
        self.assertEqual(amplitude["vpp_v"], [0.5, 4.0])

    def test_a_clock_or_crystal_that_stops_has_no_reading(self):
        t, im, clk = self.trace()
        keep = 200 * 280  # 20 quiet periods, with over 256 before them
        quiet = [0.0] * (len(t) - keep)
        for stopped_im, stopped_clk in ((im[:keep] + quiet, clk[:keep] + quiet),
                                        (im, clk[:keep] + quiet),
                                        (im[:keep] + quiet, clk)):
            self.assert_no_reading(self.read_unit(t, stopped_im, stopped_clk))

    def crystal_after_clock(self, end: float, lag: float = 0.2, n: int = 200):
        """A crystal rising ``lag`` periods after each clock rise, in a record
        that ends ``end`` periods after a clock rise."""
        samples = range(n * 300 + round(n * end) + 1)
        t = [k * T / n for k in samples]
        clk = [1.8 if (k % n) < 2 * n // 5 else 0.0 for k in samples]
        im = [math.sin(2.0 * math.pi * (k / n - lag)) for k in samples]
        return t, im, clk

    def test_the_count_does_not_depend_on_where_the_record_ends(self):
        for lag in (0.0025, 0.2, 0.5, 0.9975):
            for end in (0.05, 0.25, 0.7, 0.999):
                with self.subTest(lag=lag, end=end):
                    out = self.read_unit(*self.crystal_after_clock(end, lag))
                    self.assertEqual(out["xtal_cycles"], 256)
                    self.assertTrue(out["one_per_cycle"])

    def test_delaying_a_pulse_across_a_crystal_crossing_breaks_one_per_cycle(self):
        t, im, clk = self.crystal_after_clock(0.85, lag=0.03)
        for cycle in (15, 150):
            with self.subTest(cycle=cycle):
                moved = clk.copy()
                i = cycle * 200
                moved[i:i + 92] = [0.0] * 12 + [1.8] * 80  # delay by 0.06 T
                out = self.read_unit(t, im, moved)
                self.assertEqual(out["xtal_cycles"], 256)
                self.assertTrue(out["complete"] and out["toggles_once_per_period"])
                self.assertEqual(out["one_per_cycle"], cycle == 15)
                self.assertFalse(out["window_one_per_cycle"])
                self.assertEqual(out["saved_window_s"], [run.TRANSIENTS["fn200"][3] - t[-1], run.TRANSIENTS["fn200"][3]])

    def test_a_larger_delay_within_one_crystal_cycle_preserves_the_count(self):
        t, im, clk = self.crystal_after_clock(0.85, lag=0.6)
        i = 150 * 200
        clk[i:i + 140] = [0.0] * 60 + [1.8] * 80  # delay by 0.3 T
        out = self.read_unit(t, im, clk)
        self.assertEqual(out["xtal_cycles"], 256)
        self.assertTrue(out["one_per_cycle"] and out["window_one_per_cycle"])

    def test_one_missing_final_rise_is_a_stopped_trace(self):
        t, im, clk = self.crystal_after_clock(0.2525, lag=0.9025)
        for k in range(200 * 300 - 100, len(t)):  # the rises at period 300 are gone
            clk[k] = 0.0
        for k in range(round(200 * 299.9025) - 50, len(t)):
            im[k] = -1.0
        self.assert_no_reading(self.read_unit(t, im, clk))
        # The crystal alone, then the clock alone.
        whole = self.crystal_after_clock(0.2525, lag=0.9025)
        self.assert_no_reading(self.read_unit(t, im, whole[2]))
        self.assert_no_reading(self.read_unit(t, whole[1], clk))

    def test_one_missing_final_fall_is_a_stopped_trace(self):
        t, im, clk = self.crystal_after_clock(0.85, lag=0.03)
        self.assertTrue(self.read_unit(t, im, clk)["complete"])
        i = 200 * 300 + 20  # both signals have risen and are still high
        held_clk = clk[:i] + [clk[i]] * (len(t) - i)
        held_im = im[:i] + [im[i]] * (len(t) - i)
        self.assert_no_reading(self.read_unit(t, im, held_clk))
        self.assert_no_reading(self.read_unit(t, held_im, clk))

    def test_level_limits_and_extrema_use_the_same_periods_as_duty(self):
        t, im, clk = self.crystal_after_clock(0.85)
        # Distort the prefix and the partial cycle after the final measured rise.
        for cycle in (15, 300):
            i = cycle * 200
            clk[i:i + 80] = [1.0] * 80
            clk[i + 80:i + 160] = [0.6] * 80
            clk[i + 5], clk[i + 90] = 2.4, -0.4
        out = self.read_unit(t, im, clk)
        self.assertEqual((out["high_level_min_v"], out["low_level_max_v"]), (1.8, 0.0))
        self.assertEqual((out["clk_max_v"], out["clk_min_v"]), (1.8, 0.0))
        # Both the first (44) and last (299) whole clock periods contribute.
        clk[44 * 200:44 * 200 + 80] = [1.4] * 80
        clk[299 * 200 + 80:300 * 200] = [0.2] * 120
        clk[44 * 200 + 5], clk[299 * 200 + 90] = 2.1, -0.2
        out = self.read_unit(t, im, clk)
        self.assertEqual((out["high_level_min_v"], out["low_level_max_v"]), (1.4, 0.2))
        self.assertEqual((out["clk_max_v"], out["clk_min_v"]), (2.1, -0.2))

    def test_a_gap_inside_the_record_has_no_reading(self):
        t, im, clk = self.trace()
        self.assertIsNone(self.read_unit(t, im, clk)["record_problem"])
        at = 200 * 150
        out = self.read_unit(*(w[:at] + w[at + 200:] for w in (t, im, clk)))
        self.assertIn("maximum step", out["record_problem"])
        self.assert_no_reading(out)

    def test_a_damaged_or_short_record_has_no_reading(self):
        t, im, clk = self.trace()
        nan = list(clk)
        nan[len(nan) // 2] = math.nan
        back = list(t)
        back[1000] = back[999]
        for bad in ((t, im, nan), (back, im, clk)):
            out = self.read_unit(*bad)
            self.assertIsNotNone(out["record_problem"])
            self.assert_no_reading(out)
        w = {"time": t, "vd": im, "im": im, "clock": clk, "charge": t}
        with patch.object(run, "read_raw", return_value=w):  # ends long before 1 ms
            out = periodic.freq("fn200", Path("unit"))
        self.assertIn("short of", out["record_problem"])
        self.assert_no_reading(out)

    def test_a_tail_only_unit_gives_no_startup_times(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "inputs.json").write_text(json.dumps(
                {"campaign": "tran-fn200", "deck_sha256": {"fn200": "x"}}))
            argv = ["periodic.py", "start", "fn200", str(tmp), str(tmp)]
            verified = ({"netlist_sha256": "abc"}, {"fn200": tmp})
            with patch.object(sys, "argv", argv), \
                 patch.object(run, "campaign_inputs", return_value=verified), \
                 self.assertRaisesRegex(ValueError, "not a startup unit"):
                periodic.main()
            self.assertFalse((tmp / "start-fn200.json").exists())
            with self.assertRaisesRegex(ValueError, "periodic.py freq"):
                run.collect_tran(tmp, "fn200", tmp)

    def test_a_tail_deck_differs_only_in_what_it_keeps(self):
        pdk = DeckTests.pdk
        for name in ("n200", "n400", "h100", "h200", "s100", "s200"):
            full = run.tran_deck(pdk, name).splitlines()[1:]
            tail = run.tran_deck(pdk, f"f{name}").splitlines()[1:]
            changed = [a for a, b in zip(full, tail) if a != b]
            self.assertEqual(len(full), len(tail))
            self.assertEqual([line.split()[0] for line in changed], [".options", "tran"])


class DeckTests(unittest.TestCase):
    pdk = Pdk("sky130", Path("/pdk/sky130A"), "sky130A", "test", "models.spice")

    @staticmethod
    def crystal_esr(deck):
        subckt = next(line for line in deck.splitlines() if line.startswith(".subckt xtal "))
        return float(next(word[3:] for word in subckt.split() if word.startswith("rm=")))

    def test_the_seed_pulse_carries_the_flux_of_0_5_na(self):
        for fixture in fixtures.FIXTURES.values():
            card = run.seeded_crystal(fixture)[0]
            source = next(x for x in card.splitlines() if x.startswith("Vseed"))
            volts = float(source.split("pulse(0 ")[1].split()[0])
            flux = volts * (run.SEED_WIDTH + run.SEED_EDGE)
            self.assertAlmostEqual(flux / fixture.l_m, 0.5e-9, delta=1e-15)
            self.assertIn("\nLm s n1", card)

    def test_each_high_esr_transient_uses_twice_the_recorded_resistance(self):
        record = SIM / "pierce" / "records" / "2026-12-30-06" / "neg.json"
        measured = {
            row["crystal"]: row["r_neg_ohm"] for row in json.loads(record.read_text())["rows"]
            if (row["process"], row["temp_c"], row["vdd"]) == ("tt", 25, 1.8)
        }
        decks = run.units("tran-nfail,hfail,sfail", self.pdk)
        for name, fixture in fixtures.FIXTURES.items():
            with self.subTest(crystal=name):
                uid = f"{name.lower()}fail"
                self.assertEqual(run.R_NEG[name], measured[name])
                self.assertGreater(run.TRANSIENTS[uid][1], fixture.r_m)
                self.assertAlmostEqual(self.crystal_esr(decks[uid][0]), 2 * measured[name],
                                       places=5)

    def test_focused_s_sweep_matches_the_full_campaign(self):
        full = run.units("neg", self.pdk)
        focused = run.units("neg-s", self.pdk)
        uid = "neg_S_tt_25_1.8"
        self.assertEqual(focused, {uid: full[uid]})

    def test_clock_decks_use_the_seed_and_measured_tt_controls(self):
        record = SIM / "pierce" / "records" / "2026-12-30-06" / "neg.json"
        tt_rows = {r["crystal"]: r for r in json.loads(record.read_text())["rows"]
                   if (r["process"], r["temp_c"], r["vdd"]) == ("tt", 25, 1.8)}
        for group, (_, _, controls) in run.CLOCK.items():
            decks = run.units(f"clk-{group}", self.pdk)
            for uid, (deck, _, _) in decks.items():
                with self.subTest(group=group, unit=uid):
                    self.assertIn("\nVseed ", deck)
                    if uid in controls:
                        name = run.TRANSIENTS[uid][0]
                        self.assertAlmostEqual(self.crystal_esr(deck),
                                               2 * tt_rows[name]["r_neg_ohm"], places=5)

    def test_every_orbit_grid_runs_each_point_at_each_step(self):
        for grid in periodic.GRIDS:
            ids = periodic.unit_ids(grid)
            self.assertEqual(len(ids), sum(
                len(c) * len(d) for _, c, d in periodic.GRIDS[grid].values()))


class SensitiveFixtureTests(unittest.TestCase):
    def test_matches_the_spec_table(self):
        s = fixtures.SENSITIVE
        self.assertAlmostEqual(s.f_s, 23.989098e6, delta=1.0)
        self.assertAlmostEqual(s.l_m, 4.40162e-3, delta=1e-8)

    def test_s_grid_produces_a_frequency_interval_from_both_steps(self):
        units = periodic.unit_ids("s")
        self.assertEqual({(name, step) for name, _, _, step in units.values()},
                         {("S", 200), ("S", 400)})

        currents = periodic.GRIDS["s"]["S"][1]
        root = sum(currents) / len(currents)

        def measure_unit(_wave, name, current, f):
            return {
                "current_a": current, "f_source_hz": f, "harmonic_fraction": 0,
                "r_port_ohm": 20.0 - 1e5 * (current - root),
                "r_port_ohm_before": 20.0 - 1e5 * (current - root),
                "x_port_ohm": 600.0, "x_port_ohm_before": 600.0,
                "i_supply_a": 500e-6, "i_supply_a_before": 500e-6,
                "vpp_v": 1.4, "duty_min": 0.49, "duty_max": 0.51,
            }

        verified = dict.fromkeys(units, Path("mock-unit"))
        with patch.object(run, "read_raw"), \
             patch.object(periodic, "measure_unit", side_effect=measure_unit) as measure:
            entry = periodic.collect("s", verified)["crystals"]["S"]
            missing = next(iter(units))
            measure.side_effect = [ValueError("window is outside the record")] + [
                measure_unit(None, *args[:3]) for uid, args in units.items() if uid != missing
            ]
            short = periodic.collect("s", verified)
        self.assertTrue(entry["pair"]["agrees"])
        self.assertEqual(entry["verdict"], {"frequency": "incomplete"})
        self.assertIn("frequency_hz", entry["interval"])
        self.assertIn("outside the record", short["units"][missing]["error"])
        orbit = short["crystals"]["S"]["orbit"]
        self.assertIn(missing, orbit["T/200"]["error"])
        self.assertIn("frequency_hz", orbit["T/400"])
        self.assertNotIn("interval", short["crystals"]["S"])


if __name__ == "__main__":
    unittest.main()
