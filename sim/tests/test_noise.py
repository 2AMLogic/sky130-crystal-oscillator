"""Known answers for the noise-qualification estimators. Hermetic."""

from __future__ import annotations

import array
import contextlib
import importlib.util
import io
import math
import random
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _fixture  # noqa: F401  (puts sim/ on the path)
from harness import noise

# ``pierce`` also has a ``run.py``, so this one is loaded by path.
_spec = importlib.util.spec_from_file_location(
    "noise_run", Path(__file__).resolve().parents[1] / "noise" / "run.py")
run = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run)


class RawFileTests(unittest.TestCase):
    def read(self, flags: str, values: list[float], trailing: bytes = b"") -> dict:
        header = (f"Title: t\nFlags: {flags}\nNo. Variables: 2\nNo. Points: 2\n"
                  "Variables:\n\t0\ttime\ttime\n\t1\tv(a)\tvoltage\nBinary:\n")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.raw"
            path.write_bytes(header.encode() + array.array("d", values).tobytes() + trailing)
            return noise.read_raw(path)

    def test_real_and_complex(self):
        self.assertEqual(list(self.read("real", [0, 1, 2, 3])["v(a)"]), [1, 3])
        self.assertEqual(self.read("complex", [0, 0, 1, 2, 3, 0, 4, 5])["v(a)"], [1 + 2j, 4 + 5j])

    def test_real_columns_are_arrays(self):
        self.assertIsInstance(self.read("real", [0, 1, 2, 3])["v(a)"], array.array)
        self.assertIsInstance(self.read("complex", [0] * 8)["v(a)"], list)

    def test_only_the_first_plot_is_read(self):
        second = b"Title: u\nNo. Variables: 9\nBinary:\n\x00"
        data = self.read("real", [0, 1, 2, 3], trailing=second)
        self.assertEqual(list(data["v(a)"]), [1, 3])

    def test_truncated_file_is_refused(self):
        with self.assertRaises(ValueError):
            self.read("real", [0, 1, 2])


class StopTimeTests(unittest.TestCase):
    def test_partial_transient_is_refused(self):
        noise.require_stop({"time": [0.0, 0.5, 1.0]}, 1.0, "full")
        for times in ([0.0, 0.25, 0.5], [0.0], []):
            with self.assertRaises(ValueError):
                noise.require_stop({"time": times}, 1.0, "partial")


class SpectrumTests(unittest.TestCase):
    def test_welch_reads_a_white_sequence(self):
        rng = random.Random(1)
        dt = 1e-6
        freqs, psd, _ = noise.welch([rng.gauss(0, 1) for _ in range(1 << 15)], dt, 256)
        self.assertAlmostEqual(noise.band_mean(freqs, psd, 5e4, 4e5) / (2 * dt), 1.0, delta=0.05)

    def test_hold_compensation(self):
        nt, f = 4e-9, 24e6
        na = noise.held_amplitude(1e-18, nt, f)
        self.assertAlmostEqual(2 * na * na * nt * noise.sinc(f * nt) ** 2 / 1e-18, 1.0)

    def test_record_past_the_engine_turn_count_is_refused(self):
        with self.assertRaises(ValueError):
            noise.held(1e-9, 0, 2.0)

    def test_carrier_offset_is_signal_minus_reference(self):
        # Mixed as the deck does it: I = i cos(w_ref t), Q = i sin(w_ref t),
        # low-passed, for a signal 5 kHz below the reference.
        dt, detune = 1e-6, -5e3
        t = [k * dt for k in range(4000)]
        i4 = [0.5 * math.sin(2 * math.pi * detune * x) for x in t]
        q4 = [0.5 * math.cos(2 * math.pi * detune * x) for x in t]
        reading = noise.phase_reading({"time": t, "v(i4)": i4, "v(q4)": q4})
        self.assertAlmostEqual(reading["carrier_offset_hz"], detune, delta=1.0)

    def test_phase_reading_of_a_planted_one_over_f2_phase(self):
        # Random-walk phase with S_phi(10 kHz) = 2e-12: step variance is
        # 2 pi^2 c dt for S_phi = c/f^2.
        rng = random.Random(2)
        dt, c = 1e-6, 2e-12 * 1e4 ** 2
        t, i4, q4, phase = [], [], [], 0.0
        for k in range(30000):
            phase += rng.gauss(0, math.sqrt(2 * math.pi ** 2 * c * dt))
            t.append(k * dt)
            i4.append(math.cos(phase))
            q4.append(math.sin(phase))
        reading = noise.phase_reading({"time": t, "v(i4)": i4, "v(q4)": q4})
        self.assertAlmostEqual(reading["l_dbc_hz"], -120.0, delta=1.0)


class JitterTests(unittest.TestCase):
    def test_alternating_periods(self):
        t, y, edge = [], [], 0.0
        for k in range(200):
            period = 100.0 + (1.0 if k % 2 else -1.0)
            t += [edge - 1.0, edge + 1.0, edge + period / 2]
            y += [-1.0, 1.0, 1.0]
            edge += period
        periods = noise.rising_periods(t, y)
        self.assertEqual(len(periods), 199)
        self.assertAlmostEqual(noise.rms_jitter(periods), 1.0, delta=0.01)


    def test_a_touch_at_zero_is_not_an_edge(self):
        t = [float(k) for k in range(9)]
        y = [-1.0, 1.0, -1.0, 0.0, -1.0, 1.0, -1.0, 1.0, 1.0]
        self.assertEqual(noise.rising_periods(t, y), [4.0, 2.0])


class RunnerTests(unittest.TestCase):
    """The campaign runner's refusals, with ngspice and its rawfiles faked."""

    def test_failed_write_does_not_pass_off_the_previous_export(self):
        def silent(*args, **kwargs):
            return subprocess.CompletedProcess(args, 0, "", "")

        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "tran.raw").write_bytes(b"previous run")
            with mock.patch.object(run.spice.subprocess, "run", silent), self.assertRaises(SystemExit):
                run.ngspice("* deck\n", Path(tmp), "fine", ["tran.raw"])

    def test_short_jitter_record_writes_nothing(self):
        f_s = noise.crystal()[0]
        t = [k / (8 * f_s) for k in range(int(run.T_JITTER * 8 * f_s) + 2)]
        y = [math.sin(2 * math.pi * f_s * x + 0.1) if x < 15 / f_s else -1.0 for x in t]
        with mock.patch.object(run, "raw_of", lambda d, unit: unit), \
                mock.patch.object(run.noise, "read_raw", lambda p: {"time": t, "i(vsense)": y}), \
                mock.patch.object(run, "save") as save, self.assertRaisesRegex(SystemExit, "complete periods"):
            run.read_jitter(Path("unused"))
        save.assert_not_called()

    def test_a_rerun_leaves_the_record_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            here, out = Path(tmp), Path(tmp) / "out"
            out.mkdir()
            (here / "r.json").write_text('{"a": 1}')
            with mock.patch.object(run, "HERE", here), contextlib.redirect_stdout(io.StringIO()):
                run.save(out, "r.json", {"a": 2})
            self.assertEqual((here / "r.json").read_text(), '{"a": 1}')
            self.assertIn('"a": 2', (out / "r.json").read_text())


class DeckTests(unittest.TestCase):
    def test_quiet_deck_has_no_source(self):
        self.assertNotIn("floor(time/", noise.crystal_deck(step_div=100, t_end=1e-3, source=None))

    def test_limiter_fundamental_holds_the_amplitude(self):
        va = noise.limiter_amplitude(20.0, 100.0, 1e-3)
        n = 4000
        fundamental = 2 / n * sum(
            va * math.tanh(100 * 1e-3 * math.sin(2 * math.pi * k / n) / va) * math.sin(2 * math.pi * k / n)
            for k in range(n))
        self.assertAlmostEqual(fundamental, 20e-3, delta=1e-6)


if __name__ == "__main__":
    unittest.main()
