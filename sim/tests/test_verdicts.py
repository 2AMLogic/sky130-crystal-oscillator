"""Known answers and planted faults for the transient verdicts. Hermetic."""

from __future__ import annotations

import dataclasses
import math
import unittest
from functools import lru_cache

import _fixture  # noqa: F401  (puts sim/ on sys.path)
from harness import fixtures, verdicts
from harness.bvd import TAU

F = 24e6
T = 1.0 / F
VDD = 1.8
FIXTURE = fixtures.NOMINAL
I_PEAK = 1e-3
V_PEAK = 0.5
I_MEAN = 400e-6
TAU_START = 100 * T

LIMITS = verdicts.Limits(
    t_start_max_s=20e-6, p_xtal_max_w=20e-6, duty_min=0.45, duty_max=0.55,
    f_target_hz=F, pull_ppm_max=50.0, i_supply_max_a=500e-6,
)
BOUNDS = verdicts.StepBounds(
    t_start_rel=0.02, p_xtal_rel=0.01, duty_abs=0.005, frequency_ppm=5.0, i_supply_rel=0.01
)
SETTINGS = verdicts.Settings(min_irms_a=50e-6, amplitude_band=1e-3, period_band_ppm=1.0)


@lru_cache(maxsize=None)
def synth(
    cycles=1000, per_cycle=40, f=F, i_peak=I_PEAK, duty=0.5, i_mean=I_MEAN,
    tau_start=TAU_START, drift=0.0, tau_drift=2000 * T, spike=0.0,
) -> verdicts.Waveforms:
    """A start-up ``1 - exp(-t/tau_start)``, optionally with a slow remaining
    drift, a clock of the given duty and a feed current of known mean. A
    ``spike`` is extra mean current drawn in pulses between export samples:
    it is in the charge and invisible in any exported current sample."""
    step = 1.0 / (f * per_cycle)
    t, vd, im, clk, charge = [], [], [], [], []
    for k in range(cycles * per_cycle + 1):
        tk = k * step
        env = (1.0 - math.exp(-tk / tau_start)) * (1.0 - drift * math.exp(-tk / tau_drift))
        phase = f * tk + 0.0123
        t.append(tk)
        im.append(env * i_peak * math.sin(TAU * phase))
        vd.append(env * V_PEAK * math.cos(TAU * phase))
        clk.append(VDD / 2 + VDD / 2 * math.tanh(
            (math.cos(TAU * (phase - duty / 2)) - math.cos(math.pi * duty)) / 0.05))
        charge.append((i_mean + spike) * tk + 1e-4 * math.sin(TAU * 2 * phase) / (TAU * 2 * f))
    return verdicts.Waveforms(t, vd, im, clk, charge, VDD, t[-1], step)


def pair(**kwargs):
    run = synth(per_cycle=40, **kwargs)
    return run, synth(per_cycle=80, **kwargs)


def evaluate(run, half, fixture=FIXTURE, limits=LIMITS):
    return verdicts.evaluate(run, half, fixture, limits, BOUNDS, SETTINGS)


def row_verdicts(result):
    return {name: row["verdict"] for name, row in result["rows"].items()}


ALL_PASS = dict.fromkeys(verdicts.ROWS, "pass")
NONE_PASS = dict.fromkeys(verdicts.ROWS, "incomplete")


class KnownAnswerTests(unittest.TestCase):
    def test_every_row_passes_with_the_known_value(self):
        result = evaluate(*pair())
        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(row_verdicts(result), ALL_PASS, result["rows"])
        value = {name: row["value"] for name, row in result["rows"].items()}
        # 90 % of 1 - exp(-t/tau) is reached at tau*ln(10).
        self.assertAlmostEqual(value["startup"] / (TAU_START * math.log(10)), 1.0, delta=0.01)
        self.assertAlmostEqual(value["drive"] / (I_PEAK**2 / 2 * FIXTURE.r_m), 1.0, delta=0.01)
        self.assertAlmostEqual(value["duty"], 0.5, delta=0.002)
        self.assertAlmostEqual(value["frequency"] / F, 1.0, delta=1e-6)
        self.assertAlmostEqual(value["supply_current"] / I_MEAN, 1.0, delta=1e-4)

    def test_one_planted_fault_per_row(self):
        for row, fault in (
            ("startup", {"tau_start": 300 * T, "cycles": 6000}),
            ("drive", {"i_peak": 2e-3}),
            ("duty", {"duty": 0.6}),
            ("frequency", {"f": F * (1 + 200e-6)}),
            ("supply_current", {"i_mean": 600e-6}),
        ):
            with self.subTest(row=row):
                limits = LIMITS
                if row == "startup":
                    limits = dataclasses.replace(LIMITS, t_start_max_s=15e-6)
                result = evaluate(*pair(**fault), limits=limits)
                self.assertEqual(row_verdicts(result), {**ALL_PASS, row: "fail"}, result["rows"])


class NotOscillatingTests(unittest.TestCase):
    def decaying(self, per_cycle):
        step = T / per_cycle
        t = [k * step for k in range(1000 * per_cycle + 1)]
        env = [math.exp(-tk / (80 * T)) for tk in t]
        im = [e * 2e-4 * math.sin(TAU * F * tk + 0.1) for e, tk in zip(env, t)]
        vd = [e * 0.05 * math.cos(TAU * F * tk + 0.1) for e, tk in zip(env, t)]
        flat = [0.0] * len(t)
        return verdicts.Waveforms(t, vd, im, flat, flat, VDD, t[-1], step)

    def test_decay_is_reported_as_not_oscillating(self):
        result = evaluate(self.decaying(40), self.decaying(80), FIXTURE.with_esr(5000.0))
        self.assertEqual(result["status"], "not_oscillating")
        self.assertEqual(row_verdicts(result), {**NONE_PASS, "startup": "fail"})

    def test_a_dead_trace_is_not_oscillating(self):
        t = [k * T / 40 for k in range(4001)]
        flat = [0.0] * len(t)
        dead = verdicts.Waveforms(t, flat, flat, flat, flat, VDD, t[-1], T / 40)
        self.assertEqual(evaluate(dead, dead)["status"], "not_oscillating")

    def test_small_but_growing_is_incomplete_not_dead(self):
        result = evaluate(*pair(i_peak=2e-5, tau_start=5000 * T))
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(row_verdicts(result), NONE_PASS)


class SettlingTests(unittest.TestCase):
    def test_slow_drift_is_incomplete_although_adjacent_windows_agree(self):
        run, half = pair(cycles=2000, drift=0.01, tau_drift=20e-3)
        rms = [c["irms"] for c in verdicts.cycles(run)][-256:]
        adjacent = sum(rms[128:]) / sum(rms[:128]) - 1.0
        self.assertLess(abs(adjacent), 1e-5)  # looks settled to a two-window check
        result = evaluate(run, half)
        self.assertEqual(row_verdicts(result), NONE_PASS)
        self.assertIn("not settled", result["rows"]["drive"]["reason"])

    def test_the_drift_rule(self):
        def series(tau, size):
            return [1.0 - size * math.exp(-k / tau) for k in range(512)]

        self.assertTrue(verdicts.settling([2.0] * 512, 1e-3)["settled"])
        self.assertTrue(verdicts.settling(series(60, 0.01), 1e-3)["settled"])
        self.assertFalse(verdicts.settling(series(1000, 0.01), 1e-3)["settled"])
        # A dead fast transient must not make a slow one look like it decays.
        mixed = [s - 1e-4 * math.exp(-k / 60) for k, s in enumerate(series(20000, 0.01))]
        self.assertFalse(verdicts.settling(mixed, 1e-3)["settled"])
        self.assertFalse(verdicts.settling(series(1e6, 0.5), 1e-3)["settled"])
        self.assertFalse(verdicts.settling([1.0 + 1e-5 * k for k in range(512)], 1e-3)["settled"])
        self.assertFalse(verdicts.settling([1.0, 1.0], 1e-3)["settled"])

    def test_clipped_export_is_incomplete(self):
        run, half = pair()
        clipped = dataclasses.replace(run, t_end=run.t_end * 1.5)
        result = evaluate(clipped, half)
        self.assertEqual(row_verdicts(result), NONE_PASS)


class HalvedStepTests(unittest.TestCase):
    def test_missing_comparison_is_incomplete(self):
        result = evaluate(synth(), None)
        self.assertEqual(row_verdicts(result), NONE_PASS)
        self.assertEqual(result["rows"]["frequency"]["reason"], "no halved-step comparison")

    def test_the_same_step_twice_is_not_a_comparison(self):
        result = evaluate(synth(), synth())
        self.assertEqual(row_verdicts(result), NONE_PASS)

    def test_a_change_outside_the_bound_is_incomplete(self):
        # The sibling saw about 2000 ppm from the step alone.
        for row, moved in (
            ("frequency", {"f": F * (1 + 20e-6)}),
            ("drive", {"i_peak": 1.02 * I_PEAK}),
            ("duty", {"duty": 0.51}),
            ("supply_current", {"i_mean": 1.05 * I_MEAN}),
        ):
            with self.subTest(row=row):
                result = evaluate(synth(), synth(per_cycle=80, **moved))
                self.assertEqual(row_verdicts(result), {**ALL_PASS, row: "incomplete"})
                self.assertIn("halved step changes it", result["rows"][row]["reason"])

    def test_startup_outside_the_bound_is_incomplete(self):
        result = evaluate(synth(), synth(per_cycle=80, tau_start=110 * T))
        self.assertEqual(result["rows"]["startup"]["verdict"], "incomplete")


class SupplyCurrentTests(unittest.TestCase):
    def test_structure_finer_than_the_export_grid_is_in_the_mean(self):
        # The exported samples would read I_MEAN; the true mean is 2 x that.
        result = evaluate(*pair(spike=I_MEAN))
        row = result["rows"]["supply_current"]
        self.assertAlmostEqual(row["value"] / (2 * I_MEAN), 1.0, delta=1e-4)
        self.assertEqual(row["verdict"], "fail")

    def test_without_solver_charge_the_row_cannot_pass(self):
        run, half = pair()
        result = evaluate(dataclasses.replace(run, charge=None),
                          dataclasses.replace(half, charge=None))
        self.assertEqual(row_verdicts(result), {**ALL_PASS, "supply_current": "incomplete"})
        self.assertIn("alias", result["rows"]["supply_current"]["reason"])

    def test_a_limit_inside_the_uncertainty_is_incomplete(self):
        limits = dataclasses.replace(LIMITS, i_supply_max_a=I_MEAN * (1 + 1e-7))
        result = evaluate(*pair(), limits=limits)
        self.assertEqual(result["rows"]["supply_current"]["verdict"], "incomplete")


if __name__ == "__main__":
    unittest.main()
