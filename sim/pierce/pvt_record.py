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
    return "pass" if clock["one_per_cycle"] and clock["toggles_once_per_period"] else "fail"


def grade_drive(irms_a: list[float], r_m: float) -> str:
    return verdicts.grade_interval([measure.drive_power(i, r_m) for i in irms_a], ceiling=100e-6)


def grade_duty_level(clock: dict, vdd: float) -> str:
    """Duty within 45-55 % and each period reaching 0.1 / 0.9 of VDD."""
    if not clock.get("complete") or grade_crystal(clock) != "pass":
        return "incomplete"
    u = clock["duty_uncertainty"]
    lo, hi = clock["duty_min"], clock["duty_max"]
    low_v, high_v = clock["cycle_low_v"][1], clock["cycle_high_v"][0]
    if lo + u < 0.45 or hi - u > 0.55 or low_v > 0.1 * vdd or high_v < 0.9 * vdd:
        return "fail"
    return "pass" if lo - u >= 0.45 and hi + u <= 0.55 else "incomplete"


def grade_freq(error_ppm: float, uncertainty_ppm: float = 0.0) -> str:
    return verdicts.grade_interval([error_ppm - uncertainty_ppm, error_ppm + uncertainty_ppm],
                                   floor=-FREQ_LIMIT_PPM, ceiling=FREQ_LIMIT_PPM)


def pair_agrees(base: dict, half: dict) -> dict:
    """Halved-step comparison of two clock readings, step-corrected. The
    crossing-time bounds of both readings count against the 10 ppm."""
    if not (base.get("complete") and half.get("complete")):
        return {"agrees": False, "reason": "a reading is missing"}
    diff = (half["f_step_corrected_hz"] / base["f_step_corrected_hz"] - 1) * 1e6
    bound = base["f_uncertainty_ppm"] + half["f_uncertainty_ppm"]
    return {"agrees": abs(diff) + bound <= PAIR_PPM, "corrected_difference_ppm": diff,
            "raw_difference_ppm": (half["f_raw_hz"] / base["f_raw_hz"] - 1) * 1e6,
            "crossing_bound_ppm": bound}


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


def synthetic_controls() -> dict:
    """``{control: {row, verdict}}``; each verdict has to be ``fail`` except the
    two coverage controls, which have to be ``incomplete``."""
    f = 24e6
    nominal = _clock_reading(f)

    def late(t):
        return 1.0 / (1.0 + math.exp(-(t - 2.1e-3) / 0.08e-3) / 9.0)

    def covered(missing):
        return overall(["pass" for c in pvt.startup_cases() if not missing(c)]
                       + ["incomplete" for c in pvt.startup_cases() if missing(c)])

    out = {
        "nominal trace (must pass)": ("all", overall(
            [grade_crystal(nominal), grade_duty_level(nominal, 1.8),
             grade_freq(nominal["raw_error_ppm"])])),
        "coverage without 1.62 V": ("SUPPLY / EN", covered(lambda c: c["vdd"] == 1.62)),
        "coverage without 16 MHz": ("CRYSTAL", covered(lambda c: c["f_mhz"] == 16)),
        "coverage without 32 MHz": ("CRYSTAL", covered(lambda c: c["f_mhz"] == 32)),
        "doubled clock": ("CRYSTAL", grade_crystal(_clock_reading(f, clocks_per_cycle=2))),
        "2 mA RMS in 60 ohm": ("DRIVE", grade_drive([2e-3, 2e-3], 60.0)),
        "2.1 ms N start-up": ("START", _start(late, 4e-3, "N")),
        "slow-settling trace": ("START", _start(slow_settling, 20e-3, "H")),
        "+200 ppm clock": ("FREQ", grade_freq(
            (_clock_reading(f * (1 + 200e-6), clocks_per_cycle=1)["f_raw_hz"] / f - 1) * 1e6)),
        "60 % duty": ("DUTY / LEVEL", grade_duty_level(_clock_reading(f, duty=0.6), 1.8)),
        "0.2-0.8 VDD swing": ("DUTY / LEVEL", grade_duty_level(
            _clock_reading(f, low=0.36, high=1.44), 1.8)),
    }
    return {name: {"row": row, "verdict": v} for name, (row, v) in out.items()}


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
        if len(rows) != len(pvt.AROUND) or any("error" in r for r in rows):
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
        "clock": tail["clock"]}}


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


def grade_case(c: dict, units: dict) -> dict:
    uid = pvt.key(c)
    unit = units.get(uid)
    rows = ("FREQ",) if c["crystal"] == "S" else ROWS[1:]
    out: dict = {"evidence": uid if unit else "", "verdict": dict.fromkeys(rows, "incomplete"),
                 "reason": ""}
    if unit is None:
        out["reason"] = "not run or no output"
        return out
    out["input"] = pvt.input_ref(unit)
    if unit["condition"] != c:
        raise ValueError(f"{uid}: start-up condition mismatch")
    problem = unit.get("error") or unit.get("record_problem") or unit.get("tail_problem")
    if problem or not unit.get("clock", {}).get("complete"):
        out["reason"] = problem or "incomplete clock window"
        return out
    clock, v = unit["clock"], out["verdict"]
    out.update(clock=clock, i_supply_tail_a=unit["i_supply_tail_a"])
    if c["crystal"] != "S":
        v["CRYSTAL"] = grade_crystal(clock)
    orbit = orbit_of(c, units, trace_of(unit))
    out.update(orbit_inputs=orbit["inputs"], settled_clock_window=False)
    if "error" in orbit:
        out["reason"] = orbit["error"]
        return out
    reached = bool(orbit["pair"]["agrees"] and orbit["reached"]["arrives"])
    interval = orbit["interval"]
    out.update(orbit={k: interval[k] for k in ("irms_a", "vpp_v", "drive_w", "i_supply_a")},
               orbit_pair=orbit["pair"], reached=reached,
               settled_clock_window=settled_clock(unit, interval, reached))
    if not reached:
        out["reason"] = ("orbit pair disagrees" if not orbit["pair"]["agrees"]
                         else "record does not arrive at the orbit")
        return out
    if c["crystal"] == "S":
        return out
    v["DRIVE"] = orbit["verdict"]["drive"]
    cycles = [{"t_end": a, "vpp": b, "irms": i} for a, b, i in unit["cycles"]]
    times = periodic.start_times(cycles, interval)
    out["start"] = {k: times[k] for k in ("t90_s", "t_settled_s", "t_settled_earliest_s", "record_end_s")}
    v["DUTY / LEVEL"] = settled_duty(clock, times, cycles, c["vdd"])
    if v["DUTY / LEVEL"] == "incomplete":
        out["duty_reason"] = "solver-point tail does not establish duty and rails for every settled cycle"
    v["START"] = periodic.grade_start("N" if nominal_n(c) else "H", times)
    if v["START"] == "incomplete":
        out["reason"] = "START: record too short or bound straddles the limit"
    return out


def grade_standby_case(uid: str, units: dict, orbit_cache: dict) -> dict:
    unit = units.get(uid)
    out: dict = {"evidence": uid if unit else "", "verdict": "incomplete", "reason": "no output"}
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
                                     "before_fall")}, checks=unit["verdict"])
    orbit = orbit_cache.get(pvt.key(c))
    if orbit is None:
        orbit = orbit_cache[pvt.key(c)] = orbit_of(c, units, None)
    out["orbit_inputs"] = orbit["inputs"]
    before = unit["before_fall"]
    settled = ("error" not in orbit and orbit["pair"]["agrees"] and pre_fall_continuous(before, unit)
               and periodic.amplitude_agrees(before, orbit["interval"]))
    out["settled_before_fall"] = settled
    verdict = overall(list(unit["verdict"].values()))
    # A failing level is a failure; a pass also needs the settled starting state.
    if verdict == "pass" and not settled:
        out["reason"] = "not shown settled when EN fell"
    else:
        out.update(verdict=verdict, reason="")
    return out


def pre_fall_continuous(before: dict, unit: dict) -> bool:
    """Cover the 10 µs interval up to EN falling, including its partial periods."""
    t_off = unit["t_off_s"]
    period = 1 / (unit["condition"]["f_mhz"] * 1e6)
    limit = period * (1 + 1 / unit["div"])  # one solver step for crossing timing
    first, last, longest = (before.get(k) for k in
                            ("first_cycle_start_s", "last_cycle_end_s", "longest_period_s"))
    return (before["cycles"] > 100 and None not in (first, last, longest)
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
        measured = [c for uid, c in required.items() if c["crystal"] == x and "clock" in cases[uid]]
        if not measured:
            continue
        worst = max(measured, key=lambda c: abs(cases[pvt.key(c)]["clock"]["corrected_error_ppm"]))
        for where, c in (("typical", pvt.condition(x)), ("slowest", pvt.slowest(sigma, x)),
                         ("worst", worst)):
            pairs[f"{x}_{where}"] = frequency_pair(c, cases.get(pvt.key(c), {}), units)
        needed = ["typical", "worst"]
        if pairs[f"{x}_slowest"].get("half_input"):
            needed.append("slowest")
        repeat_ok = all(pairs[f"{x}_{w}"]["agrees"] for w in needed)
        for c in measured:
            case = cases[pvt.key(c)]
            if repeat_ok and case["settled_clock_window"]:
                case["verdict"]["FREQ"] = grade_freq(case["clock"]["corrected_error_ppm"],
                                                    case["clock"]["f_uncertainty_ppm"])
            else:
                case["freq_reason"] = ("case lacks a settled 256-period clock window"
                                       if not case["settled_clock_window"]
                                       else "halved-step frequency comparison incomplete")
    return pairs


def record(work: Path, directory: Path, selection: Path | None = None) -> None:
    units = pvt.load_units(work, selection)
    directory.mkdir(parents=True, exist_ok=True)
    ran = {pvt.key(c): c for c in pvt.startup_cases()}
    passive = {pvt.key(c): c for c in pvt.passive_rows()}
    required = {**ran, **passive}
    cases = {uid: grade_case(c, units) for uid, c in required.items()}
    pairs = grade_frequencies(required, cases, units)

    orbit_cache: dict = {}
    standby = {f"{name}_{pvt.key(c)}": grade_standby_case(
        f"{name}_{pvt.key(c)}", units, orbit_cache)
        for p, t, v in pvt.pvt()
        for c in [pvt.condition(pvt.STANDBY_CRYSTAL, process=p, temp_c=t, vdd=v)]
        for name in pvt.STANDBY_RUNS}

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
    required_standby = [s["verdict"] for s in standby.values()]
    summary: dict = {"rows": {}, "standby": dict(Counter(required_standby)), "standby_levels": {
        check: dict(Counter(s.get("checks", {}).get(check, "incomplete")
                            for s in standby.values()))
        for check in ("clock", "pins")}}
    for row in ROWS:
        if row == "SUPPLY / EN":
            entries = [(s["verdict"], bool(s["evidence"])) for s in standby.values()]
            # Enabled conditions also require supply coverage.
            missing_enabled = any(not c["evidence"] for c in cases.values())
        else:
            entries = [(c["verdict"][row], bool(c["evidence"])) for c in cases.values()
                       if row in c["verdict"]]
            missing_enabled = False
        found = [v for v, ran in entries]
        summary["rows"][row] = {
            "verdict": overall(found + (["incomplete"] if missing_enabled else [])),
            "required": len(found), "counts": dict(Counter(found)),
            "not_run": sum(not ran for _, ran in entries),
            "counts_of_run_cases": dict(Counter(v for v, ran in entries if ran))}
    summary["coverage"] = {
        "startup_conditions_required": len(required),
        "startup_conditions_with_output": sum(1 for c in cases.values() if c["evidence"]),
        "passive_rows": len(passive),
        "passive_rows_with_output": sum(1 for uid in passive if cases[uid]["evidence"]),
        "standby_required": len(standby),
        "standby_with_output": sum(1 for s in standby.values() if s["evidence"])}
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
        case = cases[uid]
        out.writerow(["startup", *(c[k] for k in margin.CONDITION_KEYS), *evidence(case),
                      *(case["verdict"].get(r, "") for r in ROWS),
                      " | ".join(filter(None, (case["reason"], case.get("duty_reason"), case.get("freq_reason"))))])
    for uid, s in standby.items():
        name, rest = uid.split("_", 1)
        p, t, v = next(q for q in pvt.pvt() if pvt.key(pvt.condition(
            pvt.STANDBY_CRYSTAL, process=q[0], temp_c=q[1], vdd=q[2])) == rest)
        c = pvt.condition(pvt.STANDBY_CRYSTAL, process=p, temp_c=t, vdd=v)
        out.writerow([f"standby-{name}", *(c[k] for k in margin.CONDITION_KEYS), *evidence(s),
                      s["verdict"], "", "", "", "", "", s["reason"]])
    path.write_bytes(gzip.compress(buffer.getvalue().encode(), mtime=0))
