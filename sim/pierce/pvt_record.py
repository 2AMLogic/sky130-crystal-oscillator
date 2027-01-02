"""Verdicts, coverage and controls of the run 2 campaign (``pvt.py``).

Every grader here is used both on the fleet results and on the synthetic
must-fail traces of :func:`synthetic_controls`.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import math
from bisect import bisect_left
from collections import Counter
from pathlib import Path

import margin
import periodic
import pvt
import qualify
import run
from harness import measure, verdicts

ROWS = ("SUPPLY / EN", "CRYSTAL", "DRIVE", "START", "FREQ", "DUTY / LEVEL")
FREQ_LIMIT_PPM = 100.0
PAIR_PPM = 10.0


# -- graders ----------------------------------------------------------------------

def grade_crystal(clock: dict) -> str:
    if not clock.get("complete"):
        return "incomplete"
    checks = [clock.get(k) for k in ("one_per_cycle", "toggles_once_per_period", "window_one_per_cycle")]
    if False in checks:
        return "fail"
    return "pass" if all(checks) else "incomplete"


def grade_drive(irms_a: list[float], r_m: float) -> str:
    return verdicts.grade_interval([measure.drive_power(i, r_m) for i in irms_a], ceiling=100e-6)


def grade_duty_level(clock: dict, vdd: float) -> str:
    """Duty within 45-55 % and each period reaching 0.1 / 0.9 of VDD."""
    if not clock.get("complete") or not (clock["one_per_cycle"] and clock["toggles_once_per_period"]):
        return "incomplete"
    u = clock["duty_uncertainty"]
    lo, hi = clock["duty_min"], clock["duty_max"]
    low_v, high_v = clock["cycle_low_v"][1], clock["cycle_high_v"][0]
    if lo + u < 0.45 or hi - u > 0.55 or low_v > 0.1 * vdd or high_v < 0.9 * vdd:
        return "fail"
    return "pass" if lo - u >= 0.45 and hi + u <= 0.55 else "incomplete"


def pair_agrees(base: dict, half: dict) -> dict:
    """Halved-step comparison of two clock readings, step-corrected. The
    crossing-time bounds of both readings count against the 10 ppm."""
    if not all(r.get("complete") and r.get("step_shift_ppm") is not None
               and 0 <= r["f_uncertainty_ppm"] < 1e6 for r in (base, half)):
        return {"agrees": False, "reason": "missing measured-step frequency reading"}
    base_lo, base_hi = qualify.corrected_bounds(base)
    fine_lo, fine_hi = qualify.corrected_bounds(half)
    difference = [fine_lo - base_hi, fine_hi - base_lo]
    bound = max(map(abs, difference))
    return {"agrees": bound <= PAIR_PPM, "difference_interval_ppm": difference,
            "step_bound_ppm": bound, "fine_bounds_ppm": [fine_lo, fine_hi],
            "raw_difference_ppm": half["raw_error_ppm"] - base["raw_error_ppm"]}


def frequency_interval(clock: dict, step_bound: float, pair: dict | None) -> list[float]:
    """Widen the fine reading (base at an unpaired corner) by the observed step bound."""
    lo, hi = pair["fine_bounds_ppm"] if pair else qualify.corrected_bounds(clock)
    return [lo - step_bound, hi + step_bound]


def overall(verdict_list: list[str]) -> str:
    """A row fails on any failing case and passes only if every case passes."""
    if "fail" in verdict_list:
        return "fail"
    return "pass" if verdict_list and set(verdict_list) == {"pass"} else "incomplete"


# -- synthetic must-fail traces ---------------------------------------------------

def _clock_reading(f: float, duty: float = 0.5, low: float = 0.0, high: float = 1.8,
                   clocks_per_cycle: int = 1) -> dict:
    """A trapezoidal clock and a motional current, through the real reader."""
    period, n = 1.0 / 24e6, 400
    t, im, clk = [], [], []
    for i in range(300 * n):
        x = i * period / n
        t.append(x)
        im.append(math.sin(2 * math.pi * x / period - 0.3))
        phase = (x * f * clocks_per_cycle) % 1.0
        edge = 0.02
        level = min(1.0, max(0.0, min(phase / edge, (duty + edge / 2 - phase) / edge + 0.5)))
        clk.append(low + (high - low) * level)
    return pvt.clock_reading({"time": t, "im": im, "clock": clk}, pvt.condition("N"), n)


def _start(amplitude, stop: float, rule: str) -> str:
    period = 1.0 / 24e6
    rows = [{"t_end": k * period, "vpp": amplitude(k * period), "irms": amplitude(k * period)}
            for k in range(1, int(stop / period))]
    times = periodic.start_times(rows, {"vpp_v": [1.0, 1.0], "irms_a": [1.0, 1.0]})
    return periodic.grade_start(rule, times)


def slow_settling(t: float) -> float:
    """Spec section 5, START control (``t`` in seconds)."""
    ms = t * 1e3
    k = ((1 - 0.015 * math.exp(-1.5 / 30)) / 0.9 - 1) * math.exp(1.5 / 0.08)
    return (1 - 0.015 * math.exp(-ms / 30)) / (1 + k * math.exp(-ms / 0.08))


def _frequency_unit(c: dict, error_ppm: float, div: int, subdivisions: int) -> dict:
    """Steady sinusoid with the phase advance of each actual trapezoidal step."""
    f = c["f_mhz"] * 1e6 * (1 + error_ppm * 1e-6)
    grid = {i / subdivisions for i in range(subdivisions + 1)}
    # Resolve clock edges more finely than the rest of each cycle, as an
    # adaptive solver would. Both timing brackets enter the repeat comparison.
    for edge in (0.25, 0.75):
        grid.discard(edge)
        grid.update((edge - 5e-6, edge + 5e-6))
    phases = sorted(grid)
    local = [0.0]
    for a, b in zip(phases, phases[1:]):
        local.append(local[-1] + math.tan(math.pi * (b - a)) / (math.pi * f))
    t = [k * local[-1] + sample for k in range(300) for sample in local[:-1]]
    stop = 299 / (c["f_mhz"] * 1e6)
    end = bisect_left(t, stop)
    t = t[:end]
    phase = (phases[:-1] * 300)[:end]
    phase.append((phase[-1] + math.atan(math.pi * f * (stop - t[-1])) / math.pi) % 1)
    t.append(stop)
    im = [math.sin(2 * math.pi * (p - 0.1)) for p in phase]
    clk = [c["vdd"] if 0.25 < p < 0.75 else 0.0 for p in phase]
    step = 1 / (c["f_mhz"] * 1e6 * div)
    if max(b - a for a, b in zip(t, t[1:])) > step:
        raise ValueError("synthetic trace exceeds the deck maximum step")
    clock = pvt.clock_reading({"time": t, "im": im, "vd": im, "clock": clk}, c, div)
    waves = verdicts.Waveforms(t=t, im=im, vd=im, clk=clk, charge=[0] * len(t),
                               vdd=c["vdd"], t_end=t[-1], tmax=step)
    tail = run.tail_cycles(verdicts.cycles(waves), t, clk, c["vdd"])
    return {"condition": c, "div": div, "stop_s": stop, "clock": clock, "tail_cycles": tail,
            "provenance": {"job_id": "synthetic", "deck_sha256": None}}


def frequency_control(error_ppm: float) -> dict:
    c = pvt.condition("H")
    uid = pvt.key(c)
    base, half = (_frequency_unit(c, error_ppm, div, n) for div, n in ((100, 108), (200, 299)))
    # Analytic steady amplitude is independent of both sampled traces.
    orbit = {"irms_a": [math.sqrt(0.5)] * 2, "vpp_v": [2.0] * 2}
    reached = periodic.arrives(trace_of(base), orbit)
    case = {"clock": base["clock"], "verdict": {"FREQ": "incomplete"},
            "settled_clock_window": settled_clock(base, orbit, reached),
            "orbit": orbit, "orbit_pair": {"agrees": True}}
    pair = grade_frequencies({uid: c}, {uid: case}, {uid: base, "half_" + uid: half})["H_typical"]
    return {"row": "FREQ", "verdict": case["verdict"]["FREQ"],
            "base_corrected_ppm": pair["base_corrected_ppm"], "half_corrected_ppm": pair["half_corrected_ppm"],
            "settled_windows": pair["settled_windows"], "difference_interval_ppm": pair["difference_interval_ppm"],
            "frequency_interval_ppm": case.get("frequency_interval_ppm")}


def coverage_controls() -> dict:
    required, passive = pvt.required_cases()
    cases = {uid: {"evidence": uid, "verdict": dict.fromkeys(startup_rows(c), "pass")}
             for uid, c in required.items()}
    conditions = pvt.standby_cases()
    standby = {uid: {"evidence": uid, "verdict": "pass"} for uid in conditions}

    def result(row, starts, stops):
        counts = summarize(required, passive, starts, stops)["rows"][row]
        return {"row": row, **counts}

    out = {"coverage without 1.62 V": result("SUPPLY / EN", cases, {
        uid: s for uid, s in standby.items() if conditions[uid]["vdd"] != 1.62})}
    for f in (16, 32):
        out[f"coverage without {f} MHz"] = result("CRYSTAL", {
            uid: s for uid, s in cases.items() if required[uid]["f_mhz"] != f}, standby)
    return out


def synthetic_controls() -> dict:
    """``{control: {row, verdict}}``; each verdict has to be ``fail`` except the
    coverage controls, which have to be ``incomplete``, and the passing reference."""
    f = 24e6
    nominal = _clock_reading(f)

    def late(t):
        return 1.0 / (1.0 + math.exp(-(t - 2.1e-3) / 0.08e-3) / 9.0)

    out = {
        "nominal trace (must pass)": ("all", overall(
            [grade_crystal(nominal), grade_duty_level(nominal, 1.8),
             frequency_control(0)["verdict"]])),
        "doubled clock": ("CRYSTAL", grade_crystal(_clock_reading(f, clocks_per_cycle=2))),
        "2 mA RMS in 60 ohm": ("DRIVE", grade_drive([2e-3, 2e-3], 60.0)),
        "2.1 ms N start-up": ("START", _start(late, 4e-3, "N")),
        "slow-settling trace": ("START", _start(slow_settling, 20e-3, "H")),
        "60 % duty": ("DUTY / LEVEL", grade_duty_level(_clock_reading(f, duty=0.6), 1.8)),
        "0.2-0.8 VDD swing": ("DUTY / LEVEL", grade_duty_level(
            _clock_reading(f, low=0.36, high=1.44), 1.8)),
    }
    return {**{name: {"row": row, "verdict": v} for name, (row, v) in out.items()},
            **coverage_controls(), "+200 ppm clock": frequency_control(200)}


# -- the record -------------------------------------------------------------------

def orbit_of(c: dict, units: dict, trace: dict | None) -> dict:
    """Solve the same current grid at both timesteps; retain the input identities."""
    by_step = {}
    inputs = {}
    for div in periodic.DIVS:
        rows = []
        for i in range(len(pvt.AROUND)):
            uid = f"{pvt.key(c)}_i{i}_t{div}"
            row = units.get(uid)
            if row is not None:
                inputs[uid] = pvt.input_ref(row)
                if row["condition"] != c or row["div"] != div:
                    raise ValueError(f"{uid}: orbit condition or step mismatch")
                rows.append(row)
        by_step[div] = rows

    # Legacy metadata has no grid declaration. A single job is unambiguous;
    # split legacy jobs must reproduce the generator's full three-current grid.
    legacy_split = (len({ref["job_id"] for ref in inputs.values()}) > 1
                    and any("grid_a" not in r for rows in by_step.values() for r in rows))
    solved = {}
    grid = None
    for div, rows in by_step.items():
        if len(rows) != len(pvt.AROUND) or any("error" in r or r.get("record_problem") for r in rows):
            return {"inputs": inputs, "error": f"orbit units missing or unmeasured at T/{div}"}
        currents = [r["current_a"] for r in rows]
        if (sorted(set(currents)) != currents or (grid is not None and currents != grid)
                or any(r.get("grid_a", currents) != currents for r in rows)
                or (legacy_split and not all(math.isclose(a, currents[1] * factor, rel_tol=1e-12)
                                             for a, factor in zip(currents, pvt.AROUND)))):
            return {"inputs": inputs, "error": "incompatible orbit current grids"}
        grid = currents
        try:
            solved[div] = periodic.solve(c["crystal"], rows, pvt.xtal(c))
        except ValueError as exc:
            return {"inputs": inputs, "error": str(exc)}
    coarse, fine = (solved[d] for d in periodic.DIVS)
    return {**periodic.intervals(c["crystal"], coarse, fine, trace, fixture=pvt.xtal(c)),
            "inputs": inputs}


def trace_of(unit: dict) -> dict:
    tail = unit.get("tail_cycles") or {}
    if not (tail.get("reaches_end") and tail.get("irms") and tail.get("vpp")):
        return {"record_ok": True, "tail_cycles": None}
    return {"record_ok": True, "tail_cycles": {
        "count": tail["count"], "irms_a": tail["irms"], "vpp_v": tail["vpp"],
        "clock": tail.get("clock")}}


def settled_reference(orbit: dict) -> bool:
    """Whether the orbit can serve as the settled reference: its halved-step pair
    agrees, or ``step_estimated`` says that its step error was bounded on other
    circuits. An estimate never stands for a measured pair."""
    return "error" not in orbit and bool(orbit["pair"]["agrees"] or orbit.get("step_estimated"))


def nominal_n(c: dict) -> bool:
    """Section 5's 2 ms rule applies at every passive corner and rated load."""
    return (c["crystal"], c["f_mhz"], c["pad_xin"], c["pad_xout"]) == ("N", 24, 2, 2)


def settled_clock(unit: dict, interval: dict, reached: bool) -> bool:
    clock = unit.get("clock", {})
    if unit.get("error") or unit.get("record_problem") or unit.get("tail_problem"):
        return False
    periods = clock.get("periods_s", [])
    if len(periods) != periodic.FREQ_PERIODS or not all(t > 0 for t in periods):
        return False
    window = clock.get("window_s")
    if not window or len(window) != 2 or not math.isclose(
            math.fsum(periods), window[1] - window[0], rel_tol=1e-12):
        return False
    return qualify.clock_reading(clock, interval, reached)["settled_window"]


def settled_duty(clock: dict, times: dict, cycles: list, vdd: float) -> str:
    """A tail can prove a miss once settled. A pass must cover every settled cycle."""
    measured = grade_duty_level(clock, vdd)
    a, _ = clock["window_s"]
    guaranteed = times["t_settled_s"]
    if measured == "fail" and guaranteed is not None and a >= guaranteed:
        return "fail"
    earliest = times["t_settled_earliest_s"]
    # Settling timestamps are cycle ends. Include the beginning of the first
    # potentially settled cycle, even when the orbit interval has finite width.
    previous_end = 0.0
    for cycle in cycles:
        if cycle["t_end"] == earliest:
            if measured == "pass" and a <= previous_end:
                return "pass"
            break
        previous_end = cycle["t_end"]
    return "incomplete"


def startup_rows(c: dict) -> tuple:
    return ("FREQ",) if c["crystal"] == "S" else ROWS[1:]


def duty_from_suffix(suffix: dict, start: dict) -> str:
    """``settled_duty`` for a unit whose whole duty record was folded into one
    continuous passing suffix."""
    guaranteed = start["times"]["t_settled_s"]
    last_fail = suffix.get("last_definite_failure")
    if guaranteed is not None and last_fail is not None and last_fail["window_s"][0] >= guaranteed:
        return "fail"
    earliest = start["earliest_cycle_start_s"]
    if (earliest is not None and suffix["complete"] and suffix.get("periods", 0)
            and suffix["passing_window_s"][0] <= earliest < suffix["passing_window_s"][1]):
        return "pass"
    return "incomplete"


def grade_native_start(c: dict, unit: dict, orbit: dict, out: dict) -> dict:
    """START and DUTY / LEVEL from timing measured on solver-point cycles from
    enable. The export envelope plays no part, so its arrival is not consulted."""
    uid = pvt.key(c)
    start = unit["startup_measurement"]
    if (start["orbit_inputs"] != orbit["inputs"] or
            any(start["reference"][k] != orbit["interval"][k] for k in ("vpp_v", "irms_a"))):
        raise ValueError(f"{uid}: timing measurement uses another orbit")
    times = start["times"]
    # The export-envelope cycle ends are rounded; the native ones are not.
    if times["record_end_s"] != unit["tail_cycles"]["last_cycle_end_s"]:
        raise ValueError(f"{uid}: timing measurement is not from the solver-point cycles")
    v = out["verdict"]
    out["start"] = times
    v["START"] = periodic.grade_start("N" if nominal_n(c) else "H", times)
    if v["START"] == "incomplete":
        out["reason"] = "start-up timing is unbounded"
    v["DUTY / LEVEL"] = duty_from_suffix(unit["duty_suffix"], start)
    out["duty_suffix"] = unit["duty_suffix"]
    if v["DUTY / LEVEL"] == "incomplete":
        out["duty_reason"] = "bounded duty and rails do not cover every potentially settled cycle"
    return out


def grade_case(c: dict, units: dict, solve=None) -> dict:
    """``solve(c, units, trace)`` supplies the settled reference (:func:`orbit_of`)."""
    uid = pvt.key(c)
    unit = units.get(uid)
    out: dict = {"evidence": uid if unit and unit.get("has_output", True) else "",
                 "verdict": dict.fromkeys(startup_rows(c), "incomplete"),
                 "reason": ""}
    if unit is None:
        out["reason"] = "not run or no output"
        return out
    out["input"] = pvt.input_ref(unit)
    if unit["condition"] != c:
        raise ValueError(f"{uid}: start-up condition mismatch")
    problem = unit.get("error") or unit.get("record_problem")
    if problem:
        out["reason"] = problem
        out["record_problem"] = problem
        return out
    clock = {} if unit.get("tail_problem") else unit.get("clock", {})
    v = out["verdict"]
    if "i_supply_tail_a" in unit:
        out["i_supply_tail_a"] = unit["i_supply_tail_a"]
    if clock:
        out["clock"] = clock
    if not clock.get("complete"):
        out["freq_reason"] = unit.get("tail_problem") or "incomplete clock window"
    if c["crystal"] != "S":
        v["CRYSTAL"] = grade_crystal(clock)
    orbit = (solve or orbit_of)(c, units, trace_of(unit))
    out.update(orbit_inputs=orbit["inputs"], settled_clock_window=False)
    if "error" in orbit:
        out["reason"] = orbit["error"]
        return out
    reached = bool(settled_reference(orbit) and orbit["reached"]["arrives"])
    interval = orbit["interval"]
    out.update(orbit={k: interval[k] for k in ("irms_a", "vpp_v", "drive_w", "i_supply_a")},
               orbit_pair=orbit["pair"], reached=reached,
               settled_clock_window=settled_clock(unit, interval, reached))
    if not reached:
        out["reason"] = ("orbit pair disagrees" if not settled_reference(orbit)
                         else "record does not arrive at the orbit")
        return out
    if c["crystal"] == "S":
        return out
    v["DRIVE"] = orbit["verdict"]["drive"]
    if "startup_measurement" in unit:
        return grade_native_start(c, unit, orbit, out)
    # Without native timing, START would come from the export envelope.
    if "linearized_tail" in unit and not periodic.arrives(
            trace_of({"tail_cycles": unit["linearized_tail"]}), interval):
        out["reason"] = "native cycles reach the orbit but the linearized timing envelope does not"
        return out
    cycles = [{"t_end": a, "vpp": b, "irms": i} for a, b, i in unit.get("cycles", [])]
    times = periodic.start_times(cycles, interval)
    out["start"] = {k: times[k] for k in ("t90_s", "t_settled_s", "t_settled_earliest_s", "record_end_s")}
    if clock.get("complete"):
        v["DUTY / LEVEL"] = settled_duty(clock, times, cycles, c["vdd"])
    if v["DUTY / LEVEL"] == "incomplete":
        out["duty_reason"] = "solver-point tail does not establish duty and rails for every settled cycle"
    v["START"] = periodic.grade_start("N" if nominal_n(c) else "H", times)
    if v["START"] == "incomplete":
        out["reason"] = "START: record too short or bound straddles the limit"
    return out


def grade_standby_case(uid: str, units: dict, orbit_cache: dict) -> dict:
    unit = units.get(uid)
    out: dict = {"evidence": uid if unit and unit.get("has_output", True) else "",
                 "verdict": "incomplete", "reason": "no output"}
    if unit is None:
        return out
    out["input"] = pvt.input_ref(unit)
    if unit.get("error") or unit.get("record_problem"):
        out["reason"] = unit.get("error") or unit["record_problem"]
        return out
    c = unit["condition"]
    if uid != f"{unit['run']}_{pvt.key(c)}" or unit["run"] not in pvt.STANDBY_RUNS:
        raise ValueError(f"{uid}: standby condition or run mismatch")
    out.update({k: unit[k] for k in ("clk_10_110us_max_v", "xin_v", "xout_v", "i_off_a",
                                     "before_fall", "window_problems") if k in unit}, checks=unit["verdict"])
    orbit = orbit_cache.get(pvt.key(c))
    if orbit is None:
        orbit = orbit_cache[pvt.key(c)] = orbit_of(c, units, None)
    out["orbit_inputs"] = orbit["inputs"]
    before = unit.get("before_fall", {})
    settled = (settled_reference(orbit) and pre_fall_continuous(before, unit)
               and periodic.amplitude_agrees(before, orbit["interval"]))
    out["settled_before_fall"] = settled
    verdict = overall(list(unit["verdict"].values()))
    # A failing level is a failure; a pass also needs the settled starting state.
    if verdict == "pass" and not settled:
        out["reason"] = "not shown settled when EN fell"
    else:
        problems = unit.get("window_problems", {})
        out.update(verdict=verdict, reason=" | ".join(f"{k}: {v}" for k, v in problems.items()))
    return out


def pre_fall_continuous(before: dict, unit: dict) -> bool:
    """Cover the 10 µs interval up to EN falling, including its partial periods."""
    t_off = unit["t_off_s"]
    period = 1 / (unit["condition"]["f_mhz"] * 1e6)
    limit = period * (1 + 1 / unit["div"])  # one solver step for crossing timing
    first, last, longest = (before.get(k) for k in
                            ("first_cycle_start_s", "last_cycle_end_s", "longest_period_s"))
    return (before.get("cycles", 0) > 100 and None not in (first, last, longest)
            and 0 <= first - (t_off - 10e-6) <= limit and 0 <= t_off - last <= limit
            and 0 < longest <= limit)


def frequency_pair(c: dict, case: dict, units: dict) -> dict:
    uid = pvt.key(c)
    base, half = units.get(uid, {}), units.get(f"half_{uid}", {})
    coarse, fine = (u.get("clock", {}) for u in (base, half))
    result = pair_agrees(coarse, fine)
    if not result["agrees"]:
        result.setdefault("reason", "repeat difference and crossing bounds exceed 10 ppm")
    result.update(condition=c, base_corrected_ppm=coarse.get("corrected_error_ppm"),
                  half_corrected_ppm=fine.get("corrected_error_ppm"),
                  base_input=pvt.input_ref(base) if base else None,
                  half_input=pvt.input_ref(half) if half else None, half_clock=fine)
    interval = case.get("orbit")
    matched = (base and half and half["condition"] == c and half["div"] == 2 * base["div"]
               and half["stop_s"] == base["stop_s"] and not half.get("esr_ohm"))
    fine_reached = bool(interval and matched and case["orbit_pair"]["agrees"]
                        and half.get("tail_cycles") and periodic.arrives(trace_of(half), interval))
    result["settled_windows"] = {"base": bool(case.get("settled_clock_window")),
                                 "half": settled_clock(half, interval or {}, fine_reached)}
    if not all(result["settled_windows"].values()):
        result.update(agrees=False, reason=result.get("reason", "settled 256-period windows not established"))
    return result


def grade_frequencies(required: dict, cases: dict, units: dict) -> dict:
    pairs = {}
    sigma = pvt.growth_rates()
    for x in ("N", "H", "S"):
        measured = [c for uid, c in required.items() if c["crystal"] == x
                    and cases[uid].get("clock", {}).get("complete")]
        if not measured:
            continue

        def largest_error(c):
            uid = pvt.key(c)
            readings = [cases[uid]["clock"], units.get("half_" + uid, {}).get("clock", {})]
            return max(abs(r["corrected_error_ppm"]) for r in readings if r.get("complete"))

        worst = max(measured, key=largest_error)
        by_case = {}
        for where, c in (("typical", pvt.condition(x)), ("slowest", pvt.slowest(sigma, x)),
                         ("worst", worst)):
            uid = pvt.key(c)
            if uid not in by_case:
                by_case[uid] = frequency_pair(c, cases.get(uid, {}), units)
            pairs[f"{x}_{where}"] = by_case[uid]
        needed = ["typical", "worst"]
        if pairs[f"{x}_slowest"].get("half_input"):
            needed.append("slowest")
        shared = [pairs[f"{x}_{w}"] for w in needed]
        shared_bound = max(p["step_bound_ppm"] for p in shared) if all(p["agrees"] for p in shared) else None
        for c in measured:
            uid = pvt.key(c)
            case = cases[uid]
            case["verdict"]["FREQ"] = "incomplete"
            case.pop("frequency_interval_ppm", None)
            case.pop("frequency_step_bound_ppm", None)
            case.pop("freq_reason", None)
            if not case["settled_clock_window"]:
                case["freq_reason"] = "case lacks a settled 256-period clock window"
                continue
            pair = None
            if "half_" + uid in units:
                pair = by_case.get(uid) or frequency_pair(c, case, units)
            if shared_bound is None or (pair and not pair["agrees"]):
                case["freq_reason"] = "halved-step frequency comparison incomplete"
                continue
            bound = pair["step_bound_ppm"] if pair else shared_bound
            interval = frequency_interval(case["clock"], bound, pair)
            case.update(frequency_interval_ppm=interval, frequency_step_bound_ppm=bound)
            case["verdict"]["FREQ"] = verdicts.grade_interval(
                interval, floor=-FREQ_LIMIT_PPM, ceiling=FREQ_LIMIT_PPM)
            if case["verdict"]["FREQ"] == "incomplete":
                case["freq_reason"] = "bounded frequency interval crosses the specification limit"
    return pairs


def record(work: Path, directory: Path, selection: Path | None = None) -> None:
    units = pvt.load_units(work, selection)
    directory.mkdir(parents=True, exist_ok=True)
    required, passive = pvt.required_cases()
    cases = {uid: grade_case(c, units) for uid, c in required.items()}
    pairs = grade_frequencies(required, cases, units)

    orbit_cache: dict = {}
    standby = {uid: grade_standby_case(uid, units, orbit_cache) for uid in pvt.standby_cases()}

    controls = synthetic_controls()
    wanted = {"ctl-clkhigh": "clock", "ctl-enabled": "clock",
              "ctl-noclamp-xin": "pins", "ctl-noclamp-xout": "pins"}
    for uid, check in wanted.items():
        unit = units.get(uid, {})
        controls[uid] = {
            "row": "SUPPLY / EN", "check": check,
            "verdict": unit.get("verdict", {}).get(check, "incomplete"),
            **{k: unit[k] for k in ("clk_10_110us_max_v", "xin_v", "xout_v") if k in unit},
            "input": pvt.input_ref(unit) if unit else None}
        if uid == "ctl-enabled":
            controls[uid].update(stuck_enabled_check(unit))
    for x in ("N", "H"):
        unit = units.get(f"fail_{x}", {})
        decay = unit.get("decay", {})
        controls[f"high-ESR {x}"] = {
            "row": "START (section 4)", "condition": unit.get("condition"),
            "r_m_ohm": unit.get("esr_ohm"),
            # decay() says "fail" (no oscillator) when the crystal decayed
            # with no sustained clock, which is what this control requires.
            "verdict": "fail" if decay.get("verdict") == "fail" else "incomplete",
            "decay": decay}

    summary = summarize(required, passive, cases, standby)
    summary["frequency_pairs"] = pairs
    summary["standby_current_comparison"] = standby_current_comparison(standby)
    environments = {u["provenance"]["job_id"]: {k: u["provenance"][k] for k in pvt.PROVENANCE}
                    for u in units.values()}
    summary["job_provenance"] = environments
    summary["job_ids"] = sorted(environments)
    summary["provenance"] = next(iter(environments.values()), {})
    summary["ac_source"] = {
        "record": pvt.AC_RECORD.name, "job_id": "klt-sim-67a96be833dc",
        "summary_sha256": hashlib.sha256(
            (pvt.AC_RECORD / "summary.json").read_bytes()).hexdigest()}

    run.dump(directory / "summary.json", summary)
    run.dump(directory / "controls.json", controls)
    run.dump(directory / "startup-cases.json.gz",
             {uid: c for uid, c in cases.items() if c["evidence"]})
    run.dump(directory / "standby-cases.json", standby)
    write_coverage(directory / "coverage.csv.gz", required, cases, standby)


def standby_current_comparison(standby: dict) -> dict:
    quiet = {uid: s for uid, s in standby.items() if uid.startswith("quiet_") and "i_off_a" in s}
    typical = "quiet_" + pvt.key(pvt.condition(pvt.STANDBY_CRYSTAL))
    worst = max(quiet, key=lambda uid: abs(quiet[uid]["i_off_a"]), default=None)
    return {"verdict": "incomplete", "reason": "no halved-step standby current comparison",
            "base_div": pvt.STANDBY_DIV,
            "typical": {"unit": typical, "i_off_a": quiet.get(typical, {}).get("i_off_a")},
            "worst": {"unit": worst, "i_off_a": quiet.get(worst, {}).get("i_off_a")}}


def stuck_enabled_check(unit: dict) -> dict:
    """The control fails the clock check only if the external pin actually fell."""
    lo = unit.get("en_low_window_v")
    high = unit.get("en_before_fall_v")
    out = {k: unit[k] for k in ("en_before_fall_v", "en_low_window_v", "clock_rises_en_low",
                                "motional_rises_en_low", "longest_gap_en_low_s", "window_s") if k in unit}
    if (not lo or high is None or high < 0.9 * unit["condition"]["vdd"]
            or max(map(abs, lo)) > pvt.LOW * unit["condition"]["vdd"]
            or min(unit.get("clock_rises_en_low", 0), unit.get("motional_rises_en_low", 0)) < 2
            or unit.get("longest_gap_en_low_s", math.inf) >
            (1 + 1 / unit["div"]) / (unit["condition"]["f_mhz"] * 1e6)):
        return {**out, "verdict": "incomplete", "reason": "continued oscillation with EN low not demonstrated"}
    return {**out, "verdict": unit["verdict"]["clock"]}


def summarize(required: dict, passive: dict, cases: dict, standby: dict) -> dict:
    # Enumerate obligations independently of the evidence supplied. A missing
    # result must still occupy its row, including in the per-check counts.
    standby_cases = [standby.get(uid, {}) for uid in pvt.standby_cases()]
    standby_grades = [s["verdict"] if s.get("evidence") else "incomplete" for s in standby_cases]
    summary: dict = {"rows": {}, "standby": dict(Counter(standby_grades)), "standby_levels": {
        check: dict(Counter(s.get("checks", {}).get(check, "incomplete")
                            if s.get("evidence") else "incomplete" for s in standby_cases))
        for check in ("clock", "pins")}}
    enabled_count = sum(bool(cases.get(uid, {}).get("evidence")) for uid in required)
    missing_enabled = enabled_count < len(required) or any(cases[uid].get("record_problem") for uid in required)
    for row in ROWS:
        if row == "SUPPLY / EN":
            entries = [(v, bool(s.get("evidence"))) for v, s in zip(standby_grades, standby_cases)]
        else:
            entries = []
            for uid, condition in required.items():
                if row in startup_rows(condition):
                    case = cases.get(uid, {})
                    ran = bool(case.get("evidence"))
                    entries.append((case.get("verdict", {}).get(row, "incomplete") if ran else "incomplete", ran))
        found = [v for v, ran in entries]
        summary["rows"][row] = {
            "verdict": overall(found + (["incomplete"] if row == "SUPPLY / EN" and missing_enabled else [])),
            "required": len(found), "counts": dict(Counter(found)),
            "not_run": sum(not ran for _, ran in entries),
            "counts_of_run_cases": dict(Counter(v for v, ran in entries if ran))}
    summary["coverage"] = {
        "startup_conditions_required": len(required),
        "startup_conditions_with_output": enabled_count,
        "passive_rows": len(passive),
        "passive_rows_with_output": sum(bool(cases.get(uid, {}).get("evidence")) for uid in passive),
        "standby_required": len(standby_cases),
        "standby_with_output": sum(bool(s.get("evidence")) for s in standby_cases)}
    return summary


def write_coverage(path: Path, required: dict, cases: dict, standby: dict) -> None:
    buffer = io.StringIO()
    out = csv.writer(buffer, lineterminator="\n")
    out.writerow(["kind", *margin.CONDITION_KEYS, "evidence", "job_id", "deck_sha256",
                  "orbit_job_ids", "alternate_drive_start_unit", "alternate_drive_start_job_id",
                  "alternate_drive_start_deck_sha256", *ROWS, "reason"])

    def evidence(case):
        ref = case.get("input", {})
        orbit_jobs = sorted({r["job_id"] for r in case.get("orbit_inputs", {}).values()})
        alternate = case.get("drive_start_input", {})
        return [case["evidence"], ref.get("job_id", ""), ref.get("deck_sha256", ""),
                ",".join(orbit_jobs), alternate.get("unit", ""), alternate.get("job_id", ""),
                alternate.get("deck_sha256", "")]

    for uid, c in required.items():
        case = cases.get(uid) or grade_case(c, {})
        reasons = (case["reason"], case.get("crystal_reason"), case.get("duty_reason"), case.get("freq_reason"))
        out.writerow(["startup", *(c[k] for k in margin.CONDITION_KEYS), *evidence(case),
                      *(case["verdict"].get(r, "") for r in ROWS), " | ".join(filter(None, reasons))])
    conditions = pvt.standby_cases()
    # Keep the order of archived evidence and append any missing conditions.
    for uid in dict.fromkeys((*standby, *conditions)):
        if uid not in conditions:
            continue
        name = uid.split("_", 1)[0]
        c = conditions[uid]
        s = standby.get(uid) or grade_standby_case(uid, {}, {})
        out.writerow([f"standby-{name}", *(c[k] for k in margin.CONDITION_KEYS), *evidence(s),
                      s["verdict"], "", "", "", "", "", s["reason"]])
    path.write_bytes(gzip.compress(buffer.getvalue().encode(), mtime=0))
