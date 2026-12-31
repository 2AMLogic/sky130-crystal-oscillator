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
    reading = periodic.freq_reading(t, im, clk, 1.8, n)
    if reading["complete"]:
        rises = measure.clock_edges(t, clk, 1.8)[0][-257:]
        cycles = [clk[int(a / period * n):int(b / period * n) + 1] for a, b in
                  zip(rises, rises[1:])]
        reading["cycle_low_v"] = [min(map(min, cycles)), max(map(min, cycles))]
        reading["cycle_high_v"] = [min(map(max, cycles)), max(map(max, cycles))]
    return reading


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
             grade_freq(nominal["raw_error_ppm"] if "raw_error_ppm" in nominal
                        else (nominal["f_raw_hz"] / f - 1) * 1e6)])),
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

def load(work: Path) -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text()) for p in work.glob("*.json")}


def orbit_of(c: dict, units: dict, trace: dict | None) -> dict:
    """Paired-step orbit of one condition and whether ``trace`` reaches it."""
    solved = {}
    for div in periodic.DIVS:
        rows = [units.get(f"{pvt.key(c)}_i{i}_t{div}") for i in range(len(pvt.AROUND))]
        if any(r is None or "error" in r for r in rows):
            return {"error": f"orbit units missing or unmeasured at T/{div}"}
        try:
            solved[div] = periodic.solve(c["crystal"], rows, pvt.xtal(c))
        except ValueError as exc:
            return {"error": str(exc)}
    coarse, fine = (solved[d] for d in periodic.DIVS)
    return periodic.intervals(c["crystal"], coarse, fine, trace, fixture=pvt.xtal(c))


def trace_of(unit: dict) -> dict:
    tail = unit["tail_cycles"]
    if not (tail.get("reaches_end") and tail.get("irms") and tail.get("vpp")):
        return {"record_ok": True, "tail_cycles": None}
    return {"record_ok": True, "tail_cycles": {
        "count": tail["count"], "irms_a": tail["irms"], "vpp_v": tail["vpp"],
        "clock": tail["clock"]}}


def nominal_n(c: dict) -> bool:
    """The one condition START judges by 90 % swing at 2 ms."""
    return (c["crystal"], c["f_mhz"], c["cl_pf"], c["pad_xin"], c["pad_xout"], c["res"],
            c["cap"]) == ("N", 24, 10, 2, 2, "nom", "nom")


def grade_case(c: dict, units: dict) -> dict:
    uid = pvt.key(c)
    unit = units.get(uid)
    rows = ("CRYSTAL", "FREQ") if c["crystal"] == "S" else ROWS[1:]
    out: dict = {"evidence": uid if unit else "", "verdict": dict.fromkeys(rows, "incomplete"),
                 "reason": ""}
    if unit is None:
        out["reason"] = "not run or no output"
        return out
    problem = unit.get("error") or unit.get("record_problem") or unit.get("tail_problem")
    if problem or not unit.get("clock", {}).get("complete"):
        out["reason"] = problem or "fewer than 256 settled clock periods"
        return out
    clock, v = unit["clock"], out["verdict"]
    out.update(clock=clock, i_supply_tail_a=unit["i_supply_tail_a"])
    if c["crystal"] == "S":
        v["CRYSTAL"] = grade_crystal(clock)
        return out  # FREQ: filled from the halved-step pairs
    orbit = orbit_of(c, units, trace_of(unit))
    if "error" in orbit:
        out["reason"] = orbit["error"]
        v["CRYSTAL"] = grade_crystal(clock)
        return out
    reached = bool(orbit["pair"]["agrees"] and orbit["reached"]["arrives"])
    interval = orbit["interval"]
    out.update(orbit={k: interval[k] for k in ("irms_a", "vpp_v", "drive_w", "i_supply_a")},
               orbit_pair=orbit["pair"], reached=reached)
    v["CRYSTAL"] = grade_crystal(clock)
    if not reached:
        out["reason"] = ("orbit pair disagrees" if not orbit["pair"]["agrees"]
                         else "record does not arrive at the orbit")
        return out
    v["DRIVE"] = orbit["verdict"]["drive"]
    v["DUTY / LEVEL"] = grade_duty_level(clock, c["vdd"])
    cycles = [{"t_end": a, "vpp": b, "irms": i} for a, b, i in unit["cycles"]]
    times = periodic.start_times(cycles, interval)
    out["start"] = {k: times[k] for k in ("t90_s", "t_settled_s", "record_end_s")}
    v["START"] = periodic.grade_start("N" if nominal_n(c) else "H", times)
    if v["START"] == "incomplete":
        out["reason"] = "START: record too short or bound straddles the limit"
    return out


def grade_standby_case(uid: str, units: dict, orbit_cache: dict) -> dict:
    unit = units.get(uid)
    out: dict = {"evidence": uid if unit else "", "verdict": "incomplete", "reason": "no output"}
    if unit is None:
        return out
    if unit.get("error") or unit.get("record_problem"):
        out["reason"] = unit.get("error") or unit["record_problem"]
        return out
    c = unit["condition"]
    out.update({k: unit[k] for k in ("clk_10_110us_max_v", "xin_v", "xout_v", "i_off_a",
                                     "before_fall")}, checks=unit["verdict"])
    orbit = orbit_cache.get(pvt.key(c))
    if orbit is None:
        orbit = orbit_cache[pvt.key(c)] = orbit_of(c, units, None)
    before = unit["before_fall"]
    settled = ("error" not in orbit and orbit["pair"]["agrees"] and before["cycles"] > 100
               and periodic.amplitude_agrees(before, orbit["interval"]))
    out["settled_before_fall"] = settled
    verdict = overall(list(unit["verdict"].values()))
    # A failing level is a failure; a pass also needs the settled starting state.
    if verdict == "pass" and not settled:
        out["reason"] = "not shown settled when EN fell"
    else:
        out.update(verdict=verdict, reason="")
    return out


def record(work: Path, directory: Path) -> None:
    units = load(work)
    directory.mkdir(parents=True, exist_ok=True)
    ran = {pvt.key(c): c for c in pvt.startup_cases()}
    passive = {pvt.key(c): c for c in pvt.passive_rows()}
    required = {**ran, **passive}
    cases = {uid: grade_case(c, units) for uid, c in required.items()}

    # FREQ: the halved-step pairs at typical and the slowest corner decide
    # whether any reading of that crystal can be graded.
    sigma = pvt.growth_rates()
    pairs = {}
    for x in ("N", "H", "S"):
        for where, c in (("typical", pvt.condition(x)), ("worst", pvt.slowest(sigma, x))):
            base = units.get(pvt.key(c), {}).get("clock", {})
            half = units.get(f"half_{pvt.key(c)}", {}).get("clock", {})
            pairs[f"{x}_{where}"] = {
                "condition": c, **pair_agrees(base, half),
                "base_corrected_ppm": base.get("corrected_error_ppm"),
                "half_corrected_ppm": half.get("corrected_error_ppm")}
    for uid, case in cases.items():
        x = required[uid]["crystal"]
        if "clock" not in case:
            continue
        if all(pairs[f"{x}_{w}"]["agrees"] for w in ("typical", "worst")):
            case["verdict"]["FREQ"] = grade_freq(case["clock"]["corrected_error_ppm"],
                                                 case["clock"]["f_uncertainty_ppm"])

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
            **{k: unit[k] for k in ("clk_10_110us_max_v", "xin_v", "xout_v") if k in unit}}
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

    required_standby = [s["verdict"] for s in standby.values()]
    summary: dict = {"rows": {}, "standby": dict(Counter(required_standby)), "standby_levels": {
        check: dict(Counter(s.get("checks", {}).get(check, "incomplete")
                            for s in standby.values()))
        for check in ("clock", "pins")}}
    for row in ROWS:
        if row == "SUPPLY / EN":
            found = required_standby
            # "All conditions": the enabled cases not run keep the row open.
            not_run = sum(1 for case in cases.values() if not case["evidence"])
            verdict = overall(found + (["incomplete"] if not_run else []))
        else:
            found = [c["verdict"][row] for c in cases.values() if row in c["verdict"]]
            not_run = sum(1 for c in cases.values() if row in c["verdict"] and not c["evidence"])
            verdict = overall(found)
        with_output = [c["verdict"][row] for c in cases.values()
                       if c["evidence"] and row in c["verdict"]]
        summary["rows"][row] = {
            "verdict": verdict, "required": len(found), "counts": dict(Counter(found)),
            "not_run": not_run,
            "counts_of_run_cases": dict(Counter(with_output))}
    summary["coverage"] = {
        "startup_conditions_required": len(required),
        "startup_conditions_with_output": sum(1 for c in cases.values() if c["evidence"]),
        "passive_rows": len(passive),
        "passive_rows_with_output": sum(1 for uid in passive if cases[uid]["evidence"]),
        "standby_required": len(standby),
        "standby_with_output": sum(1 for s in standby.values() if s["evidence"])}
    summary["frequency_pairs"] = pairs
    summary["job_ids"] = sorted({u["provenance"]["job_id"] for u in units.values()
                                 if u["provenance"]["job_id"]})
    first = next(iter(units.values()))["provenance"]
    summary["provenance"] = {k: first[k] for k in
                             ("netlist_sha256", "engine_version", "klt_version", "pdk_stamp")}
    summary["ac_source"] = {
        "record": pvt.AC_RECORD.name, "job_id": "klt-sim-67a96be833dc",
        "summary_sha256": hashlib.sha256(
            (pvt.AC_RECORD / "summary.json").read_bytes()).hexdigest()}

    run.dump(directory / "summary.json", summary)
    run.dump(directory / "controls.json", controls)
    run.dump(directory / "startup-cases.json.gz",
             {uid: c for uid, c in cases.items() if c["evidence"]})
    run.dump(directory / "standby-cases.json", standby)
    write_coverage(directory / "coverage.csv.gz", required, cases, standby, units)


def write_coverage(path: Path, required: dict, cases: dict, standby: dict, units: dict) -> None:
    buffer = io.StringIO()
    out = csv.writer(buffer, lineterminator="\n")
    out.writerow(["kind", *margin.CONDITION_KEYS, "evidence", "job_id", *ROWS, "reason"])

    def job(uid):
        return units.get(uid, {}).get("provenance", {}).get("job_id", "")

    for uid, c in required.items():
        case = cases[uid]
        out.writerow(["startup", *(c[k] for k in margin.CONDITION_KEYS), case["evidence"],
                      job(case["evidence"]), *(case["verdict"].get(r, "") for r in ROWS),
                      case["reason"]])
    for uid, s in standby.items():
        name, rest = uid.split("_", 1)
        p, t, v = next(q for q in pvt.pvt() if pvt.key(pvt.condition(
            pvt.STANDBY_CRYSTAL, process=q[0], temp_c=q[1], vdd=q[2])) == rest)
        c = pvt.condition(pvt.STANDBY_CRYSTAL, process=p, temp_c=t, vdd=v)
        out.writerow([f"standby-{name}", *(c[k] for k in margin.CONDITION_KEYS), s["evidence"],
                      job(s["evidence"]), s["verdict"], "", "", "", "", "", s["reason"]])
    path.write_bytes(gzip.compress(buffer.getvalue().encode(), mtime=0))
