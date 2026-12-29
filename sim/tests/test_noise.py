"""Known answers for the noise-qualification estimators. Hermetic."""

from __future__ import annotations

import array
import math
import random
import tempfile
import unittest
from pathlib import Path

import _fixture  # noqa: F401  (puts sim/ on the path)
from harness import noise


class RawFileTests(unittest.TestCase):
    def read(self, flags: str, values: list[float]) -> dict:
        header = (f"Title: t\nFlags: {flags}\nNo. Variables: 2\nNo. Points: 2\n"
                  "Variables:\n\t0\ttime\ttime\n\t1\tv(a)\tvoltage\nBinary:\n")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.raw"
            path.write_bytes(header.encode() + array.array("d", values).tobytes())
            return noise.read_raw(path)

    def test_real_and_complex(self):
        self.assertEqual(list(self.read("real", [0, 1, 2, 3])["v(a)"]), [1, 3])
        self.assertEqual(self.read("complex", [0, 0, 1, 2, 3, 0, 4, 5])["v(a)"], [1 + 2j, 4 + 5j])

    def test_truncated_file_is_refused(self):
        with self.assertRaises(ValueError):
            self.read("real", [0, 1, 2])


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
