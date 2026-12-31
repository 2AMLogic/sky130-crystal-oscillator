"""Regrade run 2 from record 03 and the compact measurements. No PDK needed."""
import argparse
import csv
import gzip
import hashlib
import io
import math
import tempfile
from collections import Counter
from pathlib import Path

import campaign
from campaign import HERE, SOURCE, load, pvt

import pvt_record as grade


def verify(directory):
    for line in (directory / "SHA256SUMS").read_text().splitlines():
        expected, name = line.split()
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"changed input {directory.name}/{name}")


def baseline(required):
    """Bind the archived unit reference to the CSV's full ten-field condition and run."""
    measured = load(SOURCE / "startup-cases.json.gz")
    standby = load(SOURCE / "standby-cases.json.gz")
    stops = pvt.standby_cases()
    seen = set()
    with gzip.open(SOURCE / "coverage.csv.gz", "rt") as stream:
        for r in csv.DictReader(stream):
            c = pvt.condition(*(r[k] for k in pvt.margin.CONDITION_KEYS))
            key = pvt.key(c)
            if r["kind"] == "startup":
                uid, expected, case = key, required[key], measured.get(key, {})
            else:
                uid = r["kind"].removeprefix("standby-") + "_" + key
                expected, case = stops[uid], standby[uid]
            ref = case.get("input", {})
            if (c != expected or uid in seen or r["evidence"] != case.get("evidence", "")
                    or (r["job_id"], r["deck_sha256"]) != (ref.get("job_id", ""), ref.get("deck_sha256", ""))):
                raise ValueError(f"{uid}: archived evidence mismatch")
            seen.add(uid)
    if seen != required.keys() | stops.keys():
        raise ValueError("archived coverage differs from the required conditions")
    return measured, standby


def verify_measurements(units):
    """Bind each passive orbit point to the real-Q receipt that supplied its grid."""
    for uid, unit in units.items():
        kind, info = unit["kind"], unit["provenance"]
        campaign.check_receipt(kind, unit, info)
        if kind != "passive-orbit":
            continue
        key = pvt.key(unit["condition"])
        seed = unit.get("passive_seed")
        if "passive_seed" not in unit and info["job_id"] == "local-54-passive-orbit":
            # The original local reductions predate per-deck seed metadata.
            seed = load(HERE / "passive-seeds.json").get(key)
        trial = units.get(key)
        if not trial or trial["kind"] != "passive" or seed != campaign.passive_seed(trial):
            raise ValueError(f"{uid}: passive orbit seed differs from the measured real-Q input")
        grid = campaign.orbit_grid(seed["irms_a"])
        div = unit["div"]
        points = {f"{key}_i{i}_t{div}": current for i, current in enumerate(grid)}
        if (seed["condition"] != unit["condition"] or div not in pvt.periodic.DIVS
                or unit["grid_a"] != grid or uid not in points or unit["current_a"] != points[uid]):
            raise ValueError(f"{uid}: forced current or grid differs from the passive orbit seed")


def pack_measurements(cache):
    """Keep numerical measurements. Fold the full-cycle envelopes against their named reference."""
    if not cache.is_dir():
        raise ValueError(f"{cache}: reduction cache is not a directory")
    units = {}
    for path in sorted(cache.glob("*/*.json.gz")):
        unit = load(path)
        uid = unit["uid"]
        if uid in units:
            raise ValueError(f"duplicate unit {uid}")
        units[uid] = unit
    if not units:
        raise ValueError(f"{cache}: reduction cache is empty")
    verify_measurements(units)
    for unit in units.values():
        if "cycles" not in unit:
            continue
        c = unit["condition"]
        cycles = [dict(t_end=t, vpp=v, irms=i) for t, v, i in unit.pop("cycles")]
        orbit = grade.orbit_of(c, units, None)
        if "interval" in orbit and orbit["pair"]["agrees"]:
            reference = {k: orbit["interval"][k] for k in ("vpp_v", "irms_a")}
            times = pvt.periodic.start_times(cycles, reference)
            earliest = times["t_settled_earliest_s"]
            previous = 0.
            for row in cycles:
                if row["t_end"] == earliest:
                    break
                previous = row["t_end"]
            unit["startup_measurement"] = dict(reference=reference, orbit_inputs=orbit["inputs"],
                                               earliest_cycle_start_s=previous if earliest is not None else None,
                                               times=times, whole_cycles=len(cycles))
    return units


def pack(cache, directory):
    """Validate a packed record in staging and publish all its files together."""
    directory = directory.resolve()
    if directory == HERE or (directory.exists() and (not directory.is_dir() or any(directory.iterdir()))):
        raise ValueError(f"{directory}: packing requires a separate new or empty output directory")
    units = pack_measurements(cache)
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".pack-", dir=directory.parent) as scratch:
        staged = Path(scratch) / "record"
        inputs = staged / "measurements.json.gz"
        pvt.run.dump(inputs, units)
        regrade(staged, inputs)
        staged.rename(directory)


def compare_arrival(unit, reference):
    comparisons = {}
    for name in ("linearized_tail", "tail_cycles"):
        trace = grade.trace_of({"tail_cycles": unit.get(name)})
        tail = trace["tail_cycles"]
        deviations = {k: max(abs(v / r - 1) for v in tail[k] for r in reference[k])
                      for k in ("irms_a", "vpp_v")} if tail else {}
        comparisons[name] = {"arrives": pvt.periodic.arrives(trace, reference),
                             "largest_relative_deviation": deviations}
    return comparisons


def frequency(c, coarse, fine, orbit):
    units = (coarse, fine)
    clocks = [u.get("clock", {}) for u in units]
    pair = grade.pair_agrees(*clocks)
    pair.update(condition=c, verdict="incomplete", inputs=[pvt.input_ref(u) for u in units],
                orbit_inputs=orbit.get("inputs", {}),
                corrected_ppm=[clock.get("corrected_error_ppm") for clock in clocks],
                crossing_bounds_ppm=[clock.get("f_uncertainty_ppm") for clock in clocks])
    if (any(u["condition"] != c for u in units) or fine["div"] != 2 * coarse["div"]
            or coarse["stop_s"] != fine["stop_s"]):
        raise ValueError(f"{pvt.key(c)}: incompatible repeat")
    reference = orbit.get("interval", {})
    if reference.get("frequency_error_ppm"):
        pair["forced_orbit_error_ppm"] = reference["frequency_error_ppm"]
    pair["settled_windows"] = [
        bool(reference and orbit["pair"]["agrees"] and grade.settled_clock(u, reference,
             pvt.periodic.arrives(grade.trace_of(u), reference))) for u in units]
    problems = [f"{u['uid']}: {u['record_problem']}" for u in units if u.get("record_problem")]
    if problems:
        pair["reason"] = " | ".join(problems)
    elif not all(pair["settled_windows"]):
        pair["reason"] = orbit.get("error", "both windows must reach the agreeing reference")
    elif not pair["agrees"]:
        pair.setdefault("reason", "repeat including both crossing bounds exceeds 10 ppm")
    else:
        interval = grade.frequency_interval(coarse["clock"], pair["step_bound_ppm"], pair)
        pair["frequency_interval_ppm"] = interval
        pair["verdict"] = pvt.verdicts.grade_interval(interval, floor=-grade.FREQ_LIMIT_PPM, ceiling=grade.FREQ_LIMIT_PPM)
        if pair["verdict"] == "incomplete":
            pair["reason"] = "bounded interval crosses the frequency limit"
    return pair


def startup(c, units):
    case = grade.grade_case(c, units)
    case["freq_reason"] = "no qualified frequency comparison for this transient"
    return case


def coverage(path, required, cases, standby, targets, pairs):
    """Keep each obligation, its issue-54 group and the separate clock-pair evidence on one row."""
    grade.write_coverage(path, required, cases, standby)
    rows = csv.DictReader(io.StringIO(gzip.decompress(path.read_bytes()).decode()))
    buffer = io.StringIO()
    fields = ["issue54_group", "frequency_base_unit", "frequency_half_unit", "frequency_job_id",
              "frequency_base_deck_sha256", "frequency_half_deck_sha256", "frequency_orbit_job_ids",
              "rows_using_clock_pair"]
    writer = csv.DictWriter(buffer, [*rows.fieldnames, *fields], lineterminator="\n")
    writer.writeheader()
    frequencies = {pvt.key(p["condition"]): p for p in pairs.values() if "units" in p}
    for row in rows:
        c = pvt.condition(*(row[k] for k in pvt.margin.CONDITION_KEYS))
        uid = pvt.key(c)
        if row["kind"] != "startup":
            uid = row["kind"].removeprefix("standby-") + "_" + uid
        row["issue54_group"] = ",".join(label for label, ids in targets.items() if uid in ids)
        if uid in frequencies:
            pair = frequencies[uid]
            row["frequency_base_unit"], row["frequency_half_unit"] = pair["units"]
            row["frequency_job_id"] = ",".join(sorted({r["job_id"] for r in pair["inputs"]}))
            row["frequency_base_deck_sha256"], row["frequency_half_deck_sha256"] = [
                r["deck_sha256"] for r in pair["inputs"]]
            row["frequency_orbit_job_ids"] = ",".join(sorted({r["job_id"] for r in pair["orbit_inputs"].values()}))
            row["rows_using_clock_pair"] = ",".join(cases[uid]["rows_using_clock_pair"])
        writer.writerow(row)
    path.write_bytes(gzip.compress(buffer.getvalue().encode(), mtime=0))


def clock_pairs(prior, units, orbits, cases):
    pairs = {}
    for name, selection in prior["archived_nominal_step_pairs"].items():
        if not name.endswith(("_typical", "_worst")):
            continue
        c = selection["condition"]
        uid = pvt.key(c)
        ids = [f"{uid}_f{d}" for d in (200, 400)]
        if not all(k in units for k in ids):
            pairs[name] = {"condition": c, "verdict": "incomplete", "reason": "missing local repeat"}
            continue
        pair = pairs[name] = frequency(c, *(units[k] for k in ids), orbits.get(uid, {}))
        pair["units"] = ids
        case = cases[uid]
        case.update(frequency_units=ids, frequency_interval_ppm=pair.get("frequency_interval_ppm"),
                    rows_using_clock_pair=["FREQ"])
        case["verdict"]["FREQ"] = pair["verdict"]
        case["freq_reason"] = pair.get("reason", "")
        if c["crystal"] != "S":
            observed = grade.overall([grade.grade_crystal(units[k].get("clock", {})) for k in ids])
            if observed != "incomplete":
                case["verdict"]["CRYSTAL"] = observed
                case.pop("crystal_reason", None)
                case["rows_using_clock_pair"].append("CRYSTAL")
            if case["verdict"]["DRIVE"] == "incomplete" and all(pair["settled_windows"]):
                case["verdict"]["DRIVE"] = grade.grade_drive(orbits[uid]["interval"]["irms_a"], pvt.xtal(c).r_m)
                case["rows_using_clock_pair"].append("DRIVE")
                case["drive_orbit_inputs"] = orbits[uid]["inputs"]
                if uid not in units:
                    case["reason"] = "START lacks an attributable full start-up timing measurement"
    for x in ("N", "H", "S"):
        selected = [pairs[f"{x}_{where}"] for where in ("typical", "worst")]
        if not all(p.get("agrees") and all(p["settled_windows"]) for p in selected):
            for pair in selected:
                if pair["verdict"] != "incomplete":
                    pair.update(verdict="incomplete", reason="typical and worst comparisons have not both qualified")
                    case = cases[pvt.key(pair["condition"])]
                    case["verdict"]["FREQ"] = "incomplete"
                    case["freq_reason"] = pair["reason"]
    return pairs


def control_results(units):
    controls = {}
    known = {"interval": {"irms_a": [math.sqrt(0.5)] * 2, "vpp_v": [2.] * 2}, "pair": {"agrees": True}}
    for error in (0, 200):
        ids = [f"lc{error}_t{div}" for div in (200, 400)]
        if all(k in units for k in ids):
            controls[f"LC {error:+} ppm"] = dict(frequency(pvt.condition("H"), *(units[k] for k in ids), known),
                                                 units=ids)
    for x in ("N", "H"):
        uid = "fail_" + x
        if uid in units:
            unit = units[uid]
            controls[uid] = {"condition": unit["condition"], "esr_ohm": unit["esr_ohm"], "input": pvt.input_ref(unit),
                             **({"verdict": "incomplete", "reason": unit["record_problem"]}
                                if unit.get("record_problem") else {"decay": unit["decay"]})}
    return controls


def regrade(directory, inputs):
    verify(SOURCE)
    verify(pvt.AC_RECORD)
    original = HERE.parent / "2026-12-31-01"
    verify(original)
    required, passive = pvt.required_cases()
    measured, standby = baseline(required)
    prior = load(SOURCE / "summary.json")
    old_standby = load(original / "standby-cases.json")
    unbracketed = {uid for uid, s in measured.items() if "no stable root" in s["reason"]}
    missed = {uid for uid, s in measured.items() if "does not arrive" in s["reason"]}
    missing_passive = passive.keys() - measured.keys()
    fleet_attempt = load(HERE / "fleet-attempt.json")
    standby_targets = {uid for uid, case in old_standby.items() if case["reason"] == "not shown settled when EN fell"}
    units = load(inputs)
    verify_measurements(units)
    orbits = {}
    for uid, u in units.items():
        c = u["condition"]
        key = pvt.key(c)
        if (u["uid"] != uid or c != required[key]
                or any(u["provenance"][k] != prior["provenance"][k] for k in ("netlist_sha256", "pdk_stamp", "engine_version"))):
            raise ValueError(f"{uid}: incompatible unit identity, condition or provenance")
        if u["kind"] in ("orbit", "passive-orbit"):
            orbits.setdefault(key, None)
    for key in orbits:
        orbits[key] = grade.orbit_of(required[key], units, None)

    cases = {}
    for uid, c in required.items():
        if uid in units:
            cases[uid] = startup(c, units)
        elif uid in measured:
            case = cases[uid] = measured[uid]
            if uid in unbracketed and uid in orbits:
                o = orbits[uid]
                case["orbit_inputs"] = o["inputs"]
                if "interval" in o:
                    case.update(orbit=o["interval"], orbit_pair=o["pair"], orbit_provenance_verified=True,
                                archived_window_within_band=pvt.periodic.amplitude_agrees(
                                    case["clock"]["window_amplitude"], o["interval"]))
                case["reason"] = o.get("error") or (
                    "archived start-up job lacks a worker model stamp for comparison with the local orbit"
                    if o["pair"]["agrees"] else "local orbit pair disagrees")
        else:
            case = cases[uid] = grade.grade_case(c, {})
            case["reason"] = "not run because the fleet submit profile was unavailable and this condition was outside the local real-Q trials"
            if c == fleet_attempt["condition"]:
                case["reason"] = f"not run because {fleet_attempt['attempted_job_id']} stopped during input upload (missing submit profile)"

    cutoff = HERE / "partial-runs.json"
    unfinished = load(cutoff)["unfinished"] if cutoff.exists() else {}
    standby_conditions = pvt.standby_cases()
    for uid, c in standby_conditions.items():
        if uid in units:
            standby[uid] = grade.grade_standby_case(uid, units, orbits)
        elif uid in standby_targets:
            if uid not in unfinished:
                standby[uid]["reason"] += (" | local repeat not started before the campaign cutoff" if cutoff.exists()
                                           else " | no completed local repeat in this record")
            if pvt.key(c) in orbits:
                standby[uid]["orbit_inputs"] = orbits[pvt.key(c)]["inputs"]

    pairs = clock_pairs(prior, units, orbits, cases)
    for uid, partial in unfinished.items():
        case = standby[uid] if uid in standby else cases[uid]
        condition = standby_conditions[uid] if uid in standby else required[uid]
        if partial["condition"] != condition:
            raise ValueError(f"{uid}: unfinished job conflicts with the graded evidence")
        if uid in units:
            continue
        case["partial_run"] = partial
        case["reason"] += " | local simulation interrupted at the recorded campaign cutoff"
    controls = control_results(units)
    summary = grade.summarize(required, passive, cases, standby)
    for name, row in summary["rows"].items():
        if row["counts"].get("fail"):
            row["failing_cases"] = ([uid for uid, s in standby.items() if s["verdict"] == "fail"]
                                    if name == "SUPPLY / EN" else
                                    [uid for uid, s in cases.items() if s["verdict"].get(name) == "fail"])
        if row["not_run"] or row["counts"].get("incomplete"):
            row["verdict"] = "incomplete"
    summary.update(source_record=SOURCE.name, ac_source=prior["ac_source"],
                   inherited_controls=SOURCE.name + "/controls.json",
                   netlist_sha256=campaign.NETLIST_SHA256, frequency_pairs=pairs,
                   controls=controls, local_units=dict(Counter(u["kind"] for u in units.values())),
                   scope={"unbracketed": sorted(unbracketed), "non_arrivals": sorted(missed),
                          "standby": sorted(standby_targets), "previously_unrun_passive": len(missing_passive),
                          "new_passive_results": sorted(missing_passive & units.keys())})
    waveform_problems = {}
    for uid, unit in units.items():
        reason = unit.get("record_problem") or unit.get("tail_problem") or " | ".join(
            f"{name}: {problem}" for name, problem in unit.get("window_problems", {}).items())
        if reason:
            waveform_problems[uid] = {"kind": unit["kind"], "input": pvt.input_ref(unit), "reason": reason}
    if waveform_problems:
        summary["waveform_problems"] = waveform_problems
    outcomes = Counter()
    for uid in unbracketed:
        orbit = orbits.get(uid, {})
        state = orbit.get("error", "no new grid")
        if "pair" in orbit:
            state = "agree" if orbit["pair"]["agrees"] else "disagree"
        outcomes[state] += 1
    summary["unbracketed_followup"] = dict(outcomes)
    summary["unbracketed_case_grades"] = {
        row: dict(Counter(cases[uid]["verdict"][row] for uid in unbracketed))
        for row in ("DRIVE", "START", "DUTY / LEVEL")}
    summary["target_standby_grades"] = dict(Counter(standby[uid]["verdict"] for uid in standby_targets))
    summary["arrival_comparisons"] = {}
    # Every case whose export envelope misses an orbit its native cycles are graded against.
    envelope_misses = {uid for uid, u in units.items()
                       if "startup_measurement" in u and orbits.get(uid, {}).get("pair", {}).get("agrees")
                       and not compare_arrival(u, orbits[uid]["interval"])["linearized_tail"]["arrives"]}
    summary["export_envelope_misses"] = sorted(envelope_misses)
    for uid in sorted((missed & units.keys()) | envelope_misses):
        result = {"condition": required[uid], "input": pvt.input_ref(units[uid])}
        if uid in missed:
            result["archived_reference_diagnostic"] = compare_arrival(units[uid], measured[uid]["orbit"])
        if orbits.get(uid, {}).get("pair", {}).get("agrees"):
            result["local_reference"] = compare_arrival(units[uid], orbits[uid]["interval"])
        summary["arrival_comparisons"][uid] = result
    for x in ("N", "H", "S"):
        clocks = [u for u in units.values() if u["kind"] in ("startup", "passive", "frequency")
                  and u["condition"]["crystal"] == x and u.get("clock", {}).get("complete")]
        if clocks:
            worst = max(clocks, key=lambda u: abs(u["clock"]["corrected_error_ppm"]))
            summary.setdefault("largest_local_reading", {})[x] = {
                "condition": worst["condition"], "unit": worst["uid"],
                "corrected_ppm": worst["clock"]["corrected_error_ppm"]}
    pvt.run.dump(directory / "summary.json", summary)
    pvt.run.dump(directory / "startup-cases.json.gz", {k: v for k, v in cases.items() if v["evidence"]})
    pvt.run.dump(directory / "standby-cases.json.gz", standby)
    coverage(directory / "coverage.csv.gz", required, cases, standby,
             {"unbracketed": unbracketed, "non-arrival": missed, "standby-pre-fall": standby_targets,
              "previously-unrun-passive": missing_passive}, pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, help="first pack the verified per-unit reductions from this cache")
    parser.add_argument("--out", type=Path, help="output directory (required and new or empty with --pack)")
    args = parser.parse_args()
    if args.pack is None:
        regrade(args.out or HERE, HERE / "measurements.json.gz")
    else:
        if args.out is None:
            parser.error("--pack requires --out")
        try:
            pack(args.pack, args.out)
        except (OSError, ValueError) as exc:
            parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
