#!/usr/bin/env python3
"""Grade the archived 1 pF typical-corner campaign (issue #16).

    qualify.py RECORD_DIR

Reads only JSON already in ``records/`` (see ``SOURCES``) and writes
``qualification.json`` into ``RECORD_DIR``, which must hold ``orbit-s.json``,
``freq-fh400.json`` and ``freq-fs400.json``. All inputs must match the netlist
recorded in the archived N/H orbit.

FREQ is counted on ``CLK_OUT`` of real-Q runs. Trapezoidal integration shifts
it by about ``-(2*pi*step/period)^2/12``, so each reading is corrected by that
amount. Grading requires settled clock windows, a bounded halved-step repeat
and independent agreement with the orbit.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import periodic  # noqa: E402
import run  # noqa: E402

from harness import verdicts  # noqa: E402

RECORDS = HERE / "records"
SOURCES = {
    "orbit_nh": RECORDS / "2026-12-29-05" / "orbit.json",
    "fleet": RECORDS / "2026-12-30-03" / "summaries",
    "esr_nh": RECORDS / "2026-12-30-02" / "high-esr.json",
    "esr_s": RECORDS / "2026-12-29-02" / "start-sfail.json",
}
#: Halved-step pair of ``freq`` units graded for each fixture.
FREQ_PAIR = {"N": ("fn200", "fn400"), "H": ("fh200", "fh400"), "S": ("fs200", "fs400")}
#: Real-Q start-up units that must arrive at the orbit.
TRACES = {"N": ("n200", "n400"), "H": ("h100", "h200"), "S": ("s100", "s200")}
FREQ_LIMIT_PPM, FREQ_PAIR_PPM = 100.0, 10.0
# The independent fine-clock to orbit check used to validate this correction.
ORBIT_CHECK_PPM = 0.4


def read_unit(record: Path, uid: str, netlist: str) -> dict:
    """Read the requested unit, checking its identity before using any values."""
    crystal, _, div, _, kind = run.TRANSIENTS[uid]
    filename = f"{kind}-{uid}.json"
    path = record / filename
    if not path.exists():
        path = SOURCES["fleet"] / filename
    if not path.exists():
        return {"record_problem": f"missing {filename}"}
    data = json.loads(path.read_text())
    if data.get("provenance", {}).get("netlist_sha256") != netlist:
        return {"record_problem": f"{filename}: different or missing netlist"}
    expected = (uid, crystal, f"T/{div}")
    actual = tuple(data.get(k) for k in ("unit", "crystal", "max_step_periods"))
    if actual != expected:
        return {"record_problem": f"{filename}: expected {expected}, found {actual}"}
    if data.get("esr_ohm") or data.get("esr_override_ohm"):
        return {"record_problem": f"{filename}: high-ESR run"}
    return data


def clock_reading(data: dict, interval: dict, orbit_reached: bool) -> dict:
    """Keep the measurements even when arrival cannot be established."""
    out = {k: data.get(k) for k in (
        "unit", "crystal", "max_step_periods", "record_problem", "complete", "periods",
        "window_s", "xtal_cycles", "one_per_cycle", "toggles_once_per_period", "window_amplitude",
        "f_raw_hz", "raw_error_ppm", "f_step_corrected_hz", "corrected_error_ppm",
        "f_uncertainty_ppm", "half_difference_ppm", "duty_min", "duty_max", "duty_uncertainty")}
    amplitude = data.get("window_amplitude") or {}
    window = data.get("window_s")
    out["settled_window"] = bool(
        orbit_reached and data.get("complete") and data.get("record_problem") is None
        and data.get("periods") == data.get("xtal_cycles") == periodic.FREQ_PERIODS
        and data.get("one_per_cycle") and data.get("toggles_once_per_period")
        and window and len(window) == 2 and window[0] < window[1]
        and amplitude.get("window_s") == window and amplitude.get("periods") == periodic.FREQ_PERIODS
        and periodic.amplitude_agrees(amplitude, interval))
    return out


def corrected_bounds(reading: dict) -> list[float]:
    """Corrected error (ppm of the marked frequency), allowing both edge brackets.

    The collector bounds the relative uncertainty of the elapsed time. For a
    fractional timing error u the corrected frequency scales by 1 / (1 ± u).
    """
    error = reading["corrected_error_ppm"]
    u = reading["f_uncertainty_ppm"] * 1e-6
    return [error - (1e6 + error) * u / (1.0 + u),
            error + (1e6 + error) * u / (1.0 - u)]


def grade_freq(coarse: dict, fine: dict, orbit_ppm: list[float]) -> dict:
    """Validate the corrected clock against the repeat and independent orbit."""
    out = {"verdict": "incomplete"}
    if not all(
            r["complete"] and r["raw_error_ppm"] is not None
            and r["corrected_error_ppm"] is not None and r["f_uncertainty_ppm"] is not None
            and 0 <= r["f_uncertainty_ppm"] < 1e6 for r in (coarse, fine)):
        return out
    coarse_lo, coarse_hi = corrected_bounds(coarse)
    fine_lo, fine_hi = corrected_bounds(fine)
    repeat = [fine_lo - coarse_hi, fine_hi - coarse_lo]
    orbit_difference = [fine_lo - orbit_ppm[1], fine_hi - orbit_ppm[0]]
    step_bound = max(map(abs, repeat))
    out.update(raw_pair_ppm=fine["raw_error_ppm"] - coarse["raw_error_ppm"],
               corrected_pair_ppm=fine["corrected_error_ppm"] - coarse["corrected_error_ppm"],
               corrected_pair_interval_ppm=repeat, fine_minus_orbit_ppm=orbit_difference)
    out["repeat_agrees"] = step_bound <= FREQ_PAIR_PPM
    out["orbit_agrees"] = max(map(abs, orbit_difference)) <= ORBIT_CHECK_PPM
    if (coarse["settled_window"] and fine["settled_window"]
            and out["repeat_agrees"] and out["orbit_agrees"]):
        interval = [fine_lo - step_bound, fine_hi + step_bound]
        out.update(error_interval_ppm=interval, verdict=verdicts.grade_interval(
            interval, floor=-FREQ_LIMIT_PPM, ceiling=FREQ_LIMIT_PPM))
    return out


def grade_duty(readings: dict) -> dict:
    """Grade each measured extreme separately, at both steps."""
    out = {"verdict": "incomplete"}
    grades = []
    bounds = {}
    for uid, r in readings.items():
        lo, hi, u = r["duty_min"], r["duty_max"], r["duty_uncertainty"]
        if not r["complete"] or None in (lo, hi, u) or not (0 <= lo <= hi <= 1 and u >= 0):
            continue
        minimum, maximum = [lo - u, lo + u], [hi - u, hi + u]
        bounds[uid] = {"minimum": minimum, "maximum": maximum}
        if r["settled_window"]:
            grades.extend((verdicts.grade_interval(minimum, floor=periodic.DUTY_LIMITS[0]),
                           verdicts.grade_interval(maximum, ceiling=periodic.DUTY_LIMITS[1])))
    out["extrema_intervals"] = bounds
    if len(bounds) == 2:
        out["interval"] = [min(b["minimum"][0] for b in bounds.values()),
                           max(b["maximum"][1] for b in bounds.values())]
    if "fail" in grades:
        out["verdict"] = "fail"
    elif grades == ["pass"] * 4:  # both extrema at both steps
        out["verdict"] = "pass"
    return out


def deviation(trace: dict, interval: dict) -> dict | None:
    """Largest distance from any reference value if tail extrema are available."""
    tail = trace["tail_cycles"]
    if tail is None:
        return None
    return {key: max(abs(v / ref - 1.0) for v in tail[key] for ref in interval[key])
            for key in ("irms_a", "vpp_v")}


def qualify(record: Path) -> dict:
    orbit_nh = json.loads(SOURCES["orbit_nh"].read_text())
    netlist = orbit_nh["provenance"]["netlist_sha256"]

    def checked(path: Path) -> dict:
        data = json.loads(path.read_text())
        if data["provenance"]["netlist_sha256"] != netlist:
            raise ValueError(f"{path}: different netlist")
        return data

    orbits = {**orbit_nh["crystals"], **checked(record / "orbit-s.json")["crystals"]}
    out: dict = {"netlist_sha256": netlist, "crystals": {}}
    for name, units in TRACES.items():
        solved = orbits[name]["orbit"]
        entry: dict = {"interval": orbits[name]["interval"], "pair": orbits[name]["pair"],
                       "steps": {k: {q: v[q] for q in (
                           "frequency_hz", "current_a", "irms_a", "drive_w",
                           "i_supply_a", "vpp_v")} for k, v in solved.items()}}
        starts = {uid: read_unit(record, uid, netlist) for uid in units}
        traces = {}
        for uid, data in starts.items():
            trace = periodic.trace_evidence(data)
            traces[uid] = {"arrives": periodic.arrives(trace, entry["interval"]),
                           "max_deviation": deviation(trace, entry["interval"])}
            if data.get("record_problem"):
                traces[uid]["record_problem"] = data["record_problem"]
        entry["traces"] = traces
        arrived = entry["pair"]["agrees"] and all(t["arrives"] for t in traces.values())
        readings = {uid: clock_reading(read_unit(record, uid, netlist), entry["interval"], arrived)
                    for uid in FREQ_PAIR[name]}
        coarse, fine = FREQ_PAIR[name]
        entry["freq"] = {"readings": readings, **grade_freq(
            readings[coarse], readings[fine], entry["interval"]["frequency_error_ppm"])}
        verdict = {"frequency": entry["freq"]["verdict"]}
        if name != "S":  # spec section 2: S is used for FREQ only
            entry["duty"] = grade_duty(readings)
            ceiling = 600e-6 if name == "N" else 1.2e-3
            orbit_grades = {
                "drive": verdicts.grade_interval(entry["interval"]["drive_w"], ceiling=100e-6),
                "i_act": verdicts.grade_interval(entry["interval"]["i_supply_a"],
                                                 ceiling=ceiling)}
            if not arrived:
                orbit_grades = dict.fromkeys(orbit_grades, "incomplete")
            verdict.update(orbit_grades, duty=entry["duty"]["verdict"])
            entry["start"] = {uid: {k: s.get(k) for k in (
                "t90_s", "t_settled_earliest_s", "t_settled_s", "record_end_s",
                "record_problem", "verdict")} for uid, s in starts.items()}
            grades = {s.get("verdict", "incomplete") for s in starts.values()}
            verdict["start"] = (grades.pop() if arrived and len(grades) == 1
                                else "incomplete")
        entry["verdict"] = verdict
        out["crystals"][name] = entry

    cases = checked(SOURCES["esr_nh"])["cases"]
    decay = {n: {k: cases[f"{n}_nominal"][k] for k in (
        "r_neg_ohm", "r_m_ohm", "process", "temp_c", "vdd", "pad_xin", "pad_xout",
        "f_mhz", "cl_pf", "max_step_periods", "stop_s", "clock_edges_last_quarter",
        "verdict")} for n in ("N", "H")}
    s = checked(SOURCES["esr_s"])
    decay["S"] = {k: s[k] for k in ("esr_ohm", "state", "tail_im_peak_a", "tail_clk_swing_v")}
    out["high_esr"] = decay
    return out


def main() -> int:
    record = Path(sys.argv[1])
    run.dump(record / "qualification.json", qualify(record))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
