#!/usr/bin/env python3
"""Grade the typical-corner qualification (issue #16) from collected outputs.

    qualify.py RECORD_DIR

Reads only JSON already in ``records/`` (see ``SOURCES``) and writes
``qualification.json`` into ``RECORD_DIR``, which must hold ``orbit-s.json``,
``freq-fh400.json`` and ``freq-fs400.json``. Simulates nothing.

FREQ is counted on ``CLK_OUT`` of real-Q runs. Trapezoidal integration shifts
it by about ``-(2*pi*step/period)^2/12``, so each reading is corrected by that
amount. The correction is accepted for a fixture only if the corrected values of
a halved-step pair agree within 10 ppm; the graded error interval is the finer
corrected value widened by that difference and by the crossing uncertainty.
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


def grade_freq(coarse: dict, fine: dict) -> dict:
    """FREQ of one fixture from the two ``periodic.py freq`` readings."""
    out: dict = {"readings": {}}
    for r in (coarse, fine):
        out["readings"][r["unit"]] = {k: r.get(k) for k in (
            "max_step_periods", "f_raw_hz", "raw_error_ppm", "f_step_corrected_hz",
            "corrected_error_ppm", "f_uncertainty_ppm", "half_difference_ppm",
            "one_per_cycle", "duty_min", "duty_max", "duty_uncertainty")}
    if not (coarse["complete"] and fine["complete"]):
        return {**out, "verdict": "incomplete"}
    raw = fine["raw_error_ppm"] - coarse["raw_error_ppm"]
    corrected = fine["corrected_error_ppm"] - coarse["corrected_error_ppm"]
    half = abs(corrected) + fine["f_uncertainty_ppm"]
    interval = [fine["corrected_error_ppm"] - half, fine["corrected_error_ppm"] + half]
    out.update(raw_pair_ppm=raw, corrected_pair_ppm=corrected, error_interval_ppm=interval)
    one = coarse["one_per_cycle"] and fine["one_per_cycle"]
    if abs(corrected) > FREQ_PAIR_PPM or not one:
        out["verdict"] = "incomplete"
    else:
        out["verdict"] = verdicts.grade_interval(
            interval, floor=-FREQ_LIMIT_PPM, ceiling=FREQ_LIMIT_PPM)
    return out


def grade_duty(readings: list[dict]) -> dict:
    """Single-cycle duty extrema of both steps, widened by edge uncertainty."""
    if not all(r["complete"] and r["one_per_cycle"] for r in readings):
        return {"verdict": "incomplete"}
    interval = [min(r["duty_min"] - r["duty_uncertainty"] for r in readings),
                max(r["duty_max"] + r["duty_uncertainty"] for r in readings)]
    lo, hi = periodic.DUTY_LIMITS
    return {"interval": interval,
            "verdict": verdicts.grade_interval(interval, floor=lo, ceiling=hi)}


def deviation(trace: dict, interval: dict) -> dict:
    """Largest relative distance of any tail cycle from any value in each
    reference interval."""
    tail = trace["tail_cycles"]
    return {key: max(abs(v / ref - 1.0) for v in tail[key] for ref in interval[key])
            for key in ("irms_a", "vpp_v")}


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def qualify(record: Path) -> dict:
    netlist = run.hashlib.sha256(run.NETLIST.read_bytes()).hexdigest()

    def checked(path: Path) -> dict:
        data = load(path)
        if data["provenance"]["netlist_sha256"] != netlist:
            raise ValueError(f"{path}: different netlist")
        return data

    orbits = {**checked(SOURCES["orbit_nh"])["crystals"],
              **checked(record / "orbit-s.json")["crystals"]}
    out: dict = {"netlist_sha256": netlist, "crystals": {}}
    for name, units in TRACES.items():
        solved = orbits[name]["orbit"]
        entry: dict = {"interval": orbits[name]["interval"], "pair": orbits[name]["pair"],
                       "steps": {k: {q: v[q] for q in (
                           "frequency_hz", "current_a", "irms_a", "drive_w",
                           "i_supply_a", "vpp_v")} for k, v in solved.items()}}
        traces = {}
        for uid in units:
            path = SOURCES["fleet"] / f"start-{uid}.json"
            checked(path)
            _, trace = periodic.read_trace(path, netlist)
            traces[uid] = {"arrives": periodic.arrives(trace, entry["interval"]),
                           "max_deviation": deviation(trace, entry["interval"])}
        entry["traces"] = traces
        readings = []
        for uid in FREQ_PAIR[name]:
            folder = record if (record / f"freq-{uid}.json").exists() else SOURCES["fleet"]
            readings.append(checked(folder / f"freq-{uid}.json"))
        entry["freq"] = grade_freq(*readings)
        arrived = entry["pair"]["agrees"] and all(t["arrives"] for t in traces.values())
        verdict = {"frequency": entry["freq"]["verdict"]}
        if name != "S":  # spec section 2: S is used for FREQ only
            entry["duty"] = grade_duty(readings)
            ceiling = 600e-6 if name == "N" else 1.2e-3
            settled = {
                "drive": verdicts.grade_interval(entry["interval"]["drive_w"], ceiling=100e-6),
                "i_act": verdicts.grade_interval(entry["interval"]["i_supply_a"],
                                                 ceiling=ceiling)}
            if not arrived:
                settled = dict.fromkeys(settled, "incomplete")
            verdict.update(settled, duty=entry["duty"]["verdict"])
            starts = {uid: checked(SOURCES["fleet"] / f"start-{uid}.json") for uid in units}
            entry["start"] = {uid: {k: s[k] for k in (
                "t90_s", "t_settled_earliest_s", "t_settled_s", "record_end_s",
                "record_problem", "verdict")} for uid, s in starts.items()}
            grades = {s["verdict"] for s in starts.values()}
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
