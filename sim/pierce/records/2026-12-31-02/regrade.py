"""Regrade record 01 with the measurements it retained. Run from any directory.

The original fleet artifacts are summarized, so missing edges and ambiguous
input identities cannot be recovered from them. The corrected fault control
has its own ngspice measurement in this record.
"""
import gzip
import hashlib
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "2026-12-31-01"
sys.path.insert(0, str(HERE.parents[1]))

import pvt
import pvt_record as grading


def source_json(name):
    if name.endswith(".gz"):
        with gzip.open(SOURCE / name, "rt") as f:
            return json.load(f)
    return json.loads((SOURCE / name).read_text())


def deck_inputs():
    index = defaultdict(list)
    for job, manifest in source_json("decks.json.gz").items():
        for uid, digest in manifest["deck_sha256"].items():
            index[uid].append({"job_id": job, "deck_sha256": digest})
    return index


def typical_drive_start(c, environment):
    """Replace the ambiguous grid with the fully identified run 1 evidence."""
    x = c["crystal"]
    if c != pvt.condition(x) or x not in ("N", "H"):
        raise ValueError("run 1 transient reuse requires the exact typical condition")
    if (pvt.xtal(c) != pvt.run.fixtures.FIXTURES[x] or
            not math.isclose(pvt.run.C_EXT[x], pvt.margin.pin_capacitance(c["cl_pf"], 2), rel_tol=1e-15)):
        raise ValueError("different typical crystal or load")
    grid = json.loads((pvt.AC_RECORD / "orbit.json").read_text())
    uid = {"N": "n200", "H": "h100"}[x]
    start = json.loads((pvt.AC_RECORD / f"start-{uid}.json").read_text())
    for evidence in (grid, start):
        if any(evidence["provenance"][k] != environment[k] for k in pvt.PROVENANCE):
            raise ValueError("incompatible run 1 and run 2 provenance")
    if (start["unit"] != uid or start["crystal"] != x or start["seed_a"] != pvt.run.I_SEED
            or start.get("esr_ohm") or start["record_problem"]):
        raise ValueError("incompatible start-up transient")

    def ref(data, unit):
        info = data["provenance"]
        return {"job_id": info["job_id"], "deck_sha256": info["deck_sha256"][unit]}

    inputs, solved = {}, {}
    for div in pvt.periodic.DIVS:
        points = []
        for name, (crystal, current, frequency, step) in pvt.periodic.unit_ids("nh").items():
            if crystal == x and step == div:
                row = grid["units"][name]
                if (row["crystal"], row["current_a"], row["f_source_hz"]) != (x, current, frequency):
                    raise ValueError(f"wrong grid point {name}")
                inputs[name] = ref(grid, name)
                points.append(row)
        solved[div] = pvt.periodic.solve(x, points, pvt.xtal(c))
    orbit = pvt.periodic.intervals(x, *(solved[d] for d in pvt.periodic.DIVS),
                                   pvt.periodic.trace_evidence(start), fixture=pvt.xtal(c))
    if orbit["interval"] != grid["crystals"][x]["interval"]:
        raise ValueError("selected units do not reproduce the archived reference used for START")
    reached = orbit["pair"]["agrees"] and orbit["reached"]["arrives"]
    evidence = {"orbit_inputs": inputs, "orbit_pair": orbit["pair"], "orbit": orbit["interval"],
                "reached": reached, "drive_start_source": pvt.AC_RECORD.name,
                "drive_start_input": {"unit": uid, **ref(start, uid)},
                "start": {k: start[k] for k in ("t90_s", "t_settled_earliest_s", "t_settled_s", "record_end_s")}}
    grades = {"START": pvt.periodic.grade_start(x, start) if reached else "incomplete",
              "DRIVE": orbit["verdict"]["drive"]}
    return evidence, grades


def startup(uid, c, original, index, environment):
    if not original:
        return grading.grade_case(c, {})
    case = dict(original)
    case["input"], = index[uid]
    case["settled_clock_window"] = False
    case["freq_reason"] = "individual clock periods and qualifying halved-step pair unavailable"
    if c["crystal"] == "S":
        case["verdict"] = {"FREQ": "incomplete"}
        return case

    case["verdict"]["DUTY / LEVEL"] = "incomplete"
    case["duty_reason"] = "solver-point tail does not establish duty and rails for every settled cycle"
    ids = [f"{uid}_i{i}_t{d}" for i in range(len(pvt.AROUND)) for d in pvt.periodic.DIVS]
    if any(len(index[k]) != 1 for k in ids):
        # There is no surviving receipt tying the reduced interval to one grid.
        case["discarded_orbit_candidates"] = {k: index[k] for k in ids}
        reference, grades = typical_drive_start(c, environment)
        case.update(reference, orbit_provenance_verified=True)
        case["verdict"].update(grades)
        case["reason"] = ""
        return case

    case["orbit_inputs"] = {k: index[k][0] for k in ids}
    case["orbit_provenance_verified"] = False
    if "start" in case:
        # Older summaries retained the guaranteed settling time and both t90
        # bounds, but not the earliest settling or final observable hold.
        times = dict(case["start"], t_settled_earliest_s=None, t90_observed_through_s=0.0)
        case["verdict"]["START"] = pvt.periodic.grade_start("N" if grading.nominal_n(c) else "H", times)
    # Record 01 copied its environment from the first reduction. A deck hash
    # establishes the requested circuit, but does not identify the worker PDK.
    jobs = {case["input"]["job_id"], *(r["job_id"] for r in case["orbit_inputs"].values())}
    if len(jobs) > 1 and any(case["verdict"][r] != "incomplete" for r in ("DRIVE", "START")):
        case["grades_before_provenance_check"] = {r: case["verdict"][r] for r in ("DRIVE", "START")}
        case["verdict"].update(DRIVE="incomplete", START="incomplete")
        case["reason"] = "individual model stamps unavailable for orbit and start-up jobs"
    return case


def pairs_from_archive(summary, cases, required, index):
    pairs = {}
    for x in ("N", "H", "S"):
        for old, where in (("typical", "typical"), ("worst", "slowest")):
            pair = dict(summary["frequency_pairs"][f"{x}_{old}"])
            uid = pvt.key(pair["condition"])
            pair["base_input"], = index[uid]
            pair["half_input"], = index["half_" + uid]
            pair.update(agrees=False, reason="individual periods and settled repeat evidence unavailable",
                        settled_windows={"base": False, "half": False})
            pairs[f"{x}_{where}"] = pair
        observed = [uid for uid, c in required.items() if c["crystal"] == x and "clock" in cases[uid]]
        uid = max(observed, key=lambda k: abs(cases[k]["clock"]["corrected_error_ppm"]))
        existing = next((p for p in pairs.values() if p["condition"] == required[uid]), None)
        pairs[f"{x}_worst"] = existing or {
            "condition": required[uid], "agrees": False, "base_input": cases[uid]["input"],
            "base_corrected_ppm": cases[uid]["clock"]["corrected_error_ppm"],
            "half_input": None, "half_corrected_ppm": None,
            "settled_windows": {"base": False, "half": False},
            "reason": "no half-step run at largest observed absolute frequency error"}
    return pairs


def main():
    for directory in (SOURCE, pvt.AC_RECORD):
        for line in (directory / "SHA256SUMS").read_text().splitlines():
            expected, name = line.split()
            if hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected:
                raise ValueError(f"changed archive input: {directory.name}/{name}")
    original = source_json("startup-cases.json.gz")
    old_summary = source_json("summary.json")
    index = deck_inputs()
    passive = {pvt.key(c): c for c in pvt.passive_rows()}
    required = {**{pvt.key(c): c for c in pvt.startup_cases()}, **passive}
    cases = {k: startup(k, c, original.get(k), index, old_summary["provenance"]) for k, c in required.items()}

    standby = source_json("standby-cases.json")
    for uid, case in standby.items():
        case["input"], = index[uid]
        # No orbit selection can establish continuity without the pre-edge timestamps.
        case["orbit_inputs"] = {}
        case.update(verdict="incomplete", settled_before_fall=False,
                    reason="archive lacks the last pre-fall cycle time and continuity evidence")

    summary = grading.summarize(required, passive, cases, standby)
    for k in ("job_ids", "provenance", "ac_source"):
        summary[k] = old_summary[k]
    new_jobs = {ref["job_id"] for case in cases.values() if "drive_start_input" in case
                for ref in [case["drive_start_input"], *case["orbit_inputs"].values()]}
    summary["job_ids"] = sorted(set(summary["job_ids"]) | new_jobs)
    summary["job_provenance"] = {job: old_summary["provenance"] for job in new_jobs}
    summary["source_record"] = SOURCE.name
    summary["provenance_basis"] = "fleet environment reported in source record; deck identities from its manifest"
    summary["frequency_pairs"] = pairs_from_archive(old_summary, cases, required, index)
    summary["standby_current_comparison"] = grading.standby_current_comparison(standby)

    controls = source_json("controls.json")
    for uid in ("ctl-clkhigh", "ctl-noclamp-xin", "ctl-noclamp-xout"):
        controls[uid]["input"], = index[uid]
    for x in ("N", "H"):
        controls[f"high-ESR {x}"]["input"], = index[f"fail_{x}"]
    control = json.loads((HERE / "ctl-enabled.json").read_text())
    info = control["provenance"]
    if (hashlib.sha256((HERE / "ctl-enabled.spice").read_bytes()).hexdigest() != info["deck_sha256"]
            or any(info[k] != old_summary["provenance"][k]
                   for k in ("netlist_sha256", "pdk_stamp", "engine_version"))):
        raise ValueError("control deck or simulation provenance mismatch")
    controls["ctl-enabled"] = {"row": "SUPPLY / EN", "check": "clock", "source": "ctl-enabled.json",
                               "clk_10_110us_max_v": control["clk_10_110us_max_v"],
                               **grading.stuck_enabled_check(control)}
    pvt.run.dump(HERE / "controls.json", controls)
    pvt.run.dump(HERE / "summary.json", summary)
    pvt.run.dump(HERE / "startup-cases.json.gz", {k: c for k, c in cases.items() if c["evidence"]})
    pvt.run.dump(HERE / "standby-cases.json", standby)
    grading.write_coverage(HERE / "coverage.csv.gz", required, cases, standby)


if __name__ == "__main__":
    main()
