#!/usr/bin/env python3
"""Verdicts of the run 3 mismatch campaign (``mismatch.py``).

    mismatch_record.py pack RECORD CACHE [CACHE ...]   keep the measurements, then grade;
                                     RECORD is new, and a CACHE may be an older record
    mismatch_record.py grade RECORD [--out DIR]        regrade RECORD/units.json.gz
    mismatch_record.py follow CACHE [CACHE ...] > units.json
                                     follow-up units the returned draws call for

The graders are those of run 2 (``pvt_record.py``), applied to one draw at a
time. A draw with a missing unit, a failed simulation, or decks that do not all
hold the same devices is incomplete.

A halved-step pair counts only if both runs were made. Draws without their own
T/400 orbit use an estimated step error for the settled reference; DRIVE and
I-ACT then need the measured pairs of the nominal circuit and of a draw reading
at least as far out.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import mismatch  # noqa: E402
import periodic  # noqa: E402
import pvt  # noqa: E402
import pvt_record as grade  # noqa: E402
import run  # noqa: E402
from harness import verdicts  # noqa: E402
from harness.pdk import find_pdk  # noqa: E402

ROWS = {"MARGIN": ("N", "H"), "START": ("N", "H"), "DRIVE": ("N", "H"),
        "DUTY / LEVEL": ("N", "H"), "FREQ": ("N", "H", "S"), "I-ACT": ("N", "H"),
        "I-OFF": ("quiet",), "SUPPLY / EN": tuple(pvt.STANDBY_RUNS)}
I_ACT_LIMIT = {"N": 600e-6, "H": 1.2e-3}
I_OFF_LIMIT = 1e-6
STEP_REL = 0.05
#: Cycles that must stay above 90 % (spec section 4).
HOLD = 32
SAME = ("netlist_sha256", "pdk_stamp", "engine_version")
#: How far beyond the orbit solved at packing a later reference may lie and still
#: be timed from the kept cycles. The T/400 orbits moved it by under 0.05 %.
TIMING_SPAN = 0.0015
#: Per-edge lists that no grader reads.
BULK = ("rises_s", "falls_s", "cycle_lows_v", "cycle_highs_v")


# -- units -----------------------------------------------------------------------

def problem_of(unit: dict) -> str | None:
    return unit.get("error") or unit.get("record_problem") or unit.get("tail_problem")


def usable(unit: dict | None) -> bool:
    return bool(unit) and not problem_of(unit)


def expected_uid(unit: dict) -> str:
    """The identifier that the unit's own inputs give it."""
    kind, draw = unit["kind"], f"d{unit['draw']:03d}"
    if kind == "ac":
        return f"{draw}_ac"
    if kind == "orbit":
        i = unit["grid_a"].index(unit["current_a"])
        return f"{draw}_orbit_{unit['crystal']}_i{i}_t{unit['div']}"
    if kind == "standby":
        tag = "" if unit["div"] == pvt.STANDBY_DIV else f"_t{unit['div']}"
        return f"{draw}_standby_{unit['run']}{tag}"
    if kind == "esr":
        return f"{draw}_esr_{unit['crystal']}"
    return f"{draw}_{kind}_{unit['crystal']}_t{unit['div']}"


def identity_problem(uid: str, unit: dict) -> str | None:
    """Why the unit is not the one its identifier names."""
    try:
        if unit["uid"] != uid or expected_uid(unit) != uid:
            return "inputs are not those of its identifier"
        if unit["kind"] != "ac" and unit["condition"] != mismatch.condition(unit["draw"], unit["crystal"]):
            return "condition is not that of run 3"
        if bool(unit.get("esr_ohm")) != (unit["kind"] == "esr"):
            return "crystal resistance is not that of its kind"
    except (KeyError, ValueError) as exc:
        return f"incomplete inputs: {exc}"
    return None


def accept(units: dict) -> tuple[dict, dict]:
    """``(units that are what they are named, {uid: why not})``. Two units of one
    deck cannot both be right, and nothing says which is, so neither counts."""
    decks = Counter(u["provenance"]["deck_sha256"] for u in units.values())
    rejected = {}
    for uid, unit in units.items():
        problem = identity_problem(uid, unit)
        if not problem and decks[unit["provenance"]["deck_sha256"]] > 1:
            problem = "shares its deck with another unit"
        if problem:
            rejected[uid] = problem
    return {uid: u for uid, u in units.items() if uid not in rejected}, rejected


def check_decks(units: dict, pdk, netlist: str) -> None:
    """Rebuild every deck from the unit's recorded inputs. An equal digest ties
    those inputs, the timestep among them, to what was simulated."""
    digest = hashlib.sha256(netlist.encode()).hexdigest()
    for uid, unit in units.items():
        if unit["provenance"]["netlist_sha256"] != digest:
            raise ValueError(f"{uid}: simulated on another netlist")
        deck = mismatch.build(pdk, unit["draw"], unit["kind"], unit, netlist)
        if hashlib.sha256(deck.encode()).hexdigest() != unit["provenance"]["deck_sha256"]:
            raise ValueError(f"{uid}: recorded inputs do not give the simulated deck")


def receipt_of(path: Path) -> tuple[str, Path | None]:
    """``(job id, run.json)`` of a collected reduction. ``repo-script-submit.py
    --collect`` keeps shard ``s00`` of group ``rs-...`` as ``rs-.../s00/``."""
    for parent in path.parents:
        if parent.name.startswith("rs-"):
            return parent.name, parent / "run.json"
        if parent.parent.name.startswith("rs-"):
            return f"{parent.parent.name}-{parent.name}", parent / "run.json"
    return "local", None


def reductions(directory: Path):
    """``(job id, run.json, unit)`` of every reduction returned to a cache."""
    if not directory.is_dir():
        raise ValueError(f"{directory}: not a directory")
    for path in sorted(directory.rglob("d[0-9]*.json.gz")):
        unit = mismatch.campaign.load(path)
        job, receipt = receipt_of(path)
        if job != "local":  # the instance does not know its job
            unit["provenance"]["job_id"] = job
        yield job, receipt, unit


def packed(directory: Path) -> dict:
    path = directory / "units.json.gz"
    return mismatch.campaign.load(path) if path.is_file() else {}


def load_cache(directories: list[Path]) -> dict:
    """One reduction per unit, from fleet caches and packed records. A later
    directory replaces only a failed unit."""
    units: dict = {}
    for directory in directories:
        for unit in [*packed(directory).values(), *(u for _, _, u in reductions(directory))]:
            uid = unit["uid"]
            if uid in units and usable(units[uid]):
                if usable(unit) and unit["provenance"]["deck_sha256"] != units[uid]["provenance"]["deck_sha256"]:
                    raise ValueError(f"{uid}: two usable runs of different decks")
                continue
            units[uid] = unit
    return units


def leaves(x, at: str = ""):
    """Every measured value of a reduction, without its provenance."""
    if isinstance(x, dict):
        for k, v in x.items():
            if k != "provenance":
                yield from leaves(v, f"{at}/{k}")
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from leaves(v, f"{at}/{i}")
    else:
        yield at, x


def evidence(directories: list[Path]) -> dict:
    """Which fleet job returned what, every failed attempt, and how the units
    measured in two jobs compare. The raw file digests of two runs differ by
    ngspice's date line, so the comparison is over every value the reduction keeps.
    A packed record contributes its own manifest."""
    jobs: dict = {}
    seen: dict = {}
    failed, earlier = [], []
    for directory in directories:
        if (directory / "fleet-jobs.json").is_file():
            earlier.append(json.loads((directory / "fleet-jobs.json").read_text()))
        for job, receipt, unit in reductions(directory):
            entry = jobs.setdefault(job, {"units": 0, "draws": set(), "source_commit":
                                          unit["provenance"].get("source_commit")})
            entry["units"] += 1
            entry["draws"].add(unit["draw"])
            if receipt and receipt.exists() and "instance_type" not in entry:
                run_ = json.loads(receipt.read_text())
                entry.update({k: run_.get(k) for k in ("instance_type", "image_id", "started_at",
                                                       "wall_seconds", "exit_code")})
            if usable(unit):
                seen.setdefault(unit["uid"], []).append(
                    (job, unit["seed"], unit["provenance"], dict(leaves(unit))))
            else:
                failed.append({"uid": unit["uid"], "seed": unit["seed"], "job": job,
                               "deck_sha256": unit["provenance"].get("deck_sha256"),
                               "problem": problem_of(unit)})
    repeats = {}
    for uid, runs in sorted(seen.items()):
        if len(runs) > 1:
            (_, seed, first, values), *others = runs
            repeats[uid] = {
                "seed": seed, "jobs": [job for job, *_ in runs], "values": len(values),
                "same_deck": all(p["deck_sha256"] == first["deck_sha256"] for _, _, p, _ in others),
                "same_devices": all(p["devices_sha256"] == first["devices_sha256"]
                                    for _, _, p, _ in others),
                "identical": all(v == values for *_, v in others)}
    out = {"jobs": {k: {**v, "draws": sorted(v["draws"])} for k, v in jobs.items()},
           "repeated_units": repeats, "failed_attempts": failed}
    for old in earlier:
        out["jobs"] = {**old["jobs"], **out["jobs"]}
        out["repeated_units"] = {**old["repeated_units"], **out["repeated_units"]}
        out["failed_attempts"] += [x for x in old.get("failed_attempts", ())
                                   if x not in out["failed_attempts"]]
    return out


def by_condition(draw: int, units: dict) -> dict:
    """The draw's units under the identifiers the run 2 graders look up."""
    prefix, out = f"d{draw:03d}_", {}
    keys = {x: pvt.key(mismatch.condition(draw, x)) for x in mismatch.CRYSTALS}
    for x, name in (("N", "start_N_t200"), ("H", "start_H_t100"), ("S", "warm_S_t200")):
        if prefix + name in units:
            out[keys[x]] = units[prefix + name]
    for name in pvt.STANDBY_RUNS:
        if f"{prefix}standby_{name}" in units:
            out[f"{name}_{keys['H']}"] = units[f"{prefix}standby_{name}"]
    return out


def timing_evidence(cycles: list[dict], reference: dict) -> dict | None:
    """The cycles that decide the start-up times for any settled reference within
    ``TIMING_SPAN`` of this one, so that an orbit solved later can be timed
    exactly. ``None`` if the record does not settle for all of those."""
    covers = {k: [reference[name][0] * (1 - TIMING_SPAN), reference[name][1] * (1 + TIMING_SPAN)]
              for k, name in (("vpp", "vpp_v"), ("irms", "irms_a"))}
    ends = [r["t_end"] for r in cycles]
    first, last = (verdicts.first_hold(cycles, "vpp", 0.9 * v, HOLD) for v in covers["vpp"])
    earliest, latest = verdicts.settled_time_bounds(cycles, covers, 0.01)
    if None in (first, last, earliest, latest):
        return None
    settled = ends.index(latest)
    suffix = cycles[settled:]

    def rows(a, b):
        return [[r["t_end"], r["vpp"], r["irms"]] for r in cycles[a:b]]

    whole = periodic.start_times(cycles, {"vpp_v": covers["vpp"], "irms_a": covers["irms"]}, HOLD)
    return {"covers": {"vpp_v": covers["vpp"], "irms_a": covers["irms"]},
            # Nothing before the first hold at the lowest threshold can be one.
            "hold": rows(ends.index(first), ends.index(last) + HOLD + 1),
            # From the cycle before settling is possible to where it is certain.
            "settling": rows(max(0, ends.index(earliest) - 1), settled),
            # A suffix enters the settling rule only through its extremes.
            "settled": [[latest, pick(r["vpp"] for r in suffix), pick(r["irms"] for r in suffix)]
                        for pick in (min, max)],
            **{k: whole[k] for k in ("t90_observed_through_s", "record_end_s", "tail_vpp_v",
                                     "tail_irms_a")}}


def measure_start(unit: dict, solved: dict) -> dict | None:
    """Start-up times against a solved orbit, or ``None`` if the kept cycles do
    not decide them."""
    reference = {k: solved["interval"][k] for k in ("vpp_v", "irms_a")}

    def named(rows):
        return [dict(t_end=t, vpp=v, irms=i) for t, v, i in rows]

    if "cycles" in unit:
        cycles = named(unit["cycles"])
        times = periodic.start_times(cycles, reference, HOLD)
    else:
        kept = unit.get("timing")
        if not kept or any(not kept["covers"][k][0] <= reference[k][0] <= reference[k][1]
                           <= kept["covers"][k][1] for k in reference):
            return None
        cycles = named(kept["settling"] + kept["settled"])
        times = {**periodic.start_times(cycles, reference, HOLD),
                 "t90_s": periodic.start_times(named(kept["hold"]), reference, HOLD)["t90_s"],
                 **{k: kept[k] for k in ("t90_observed_through_s", "record_end_s", "tail_vpp_v",
                                         "tail_irms_a")}}
    earliest, previous = times["t_settled_earliest_s"], 0.0
    for row in cycles:
        if row["t_end"] == earliest:
            break
        previous = row["t_end"]
    return {"reference": reference, "orbit_inputs": solved["inputs"], "times": times,
            "earliest_cycle_start_s": previous if earliest is not None else None}


def timed(unit: dict, solved: dict) -> dict:
    """The unit with its times against ``solved``. Without kept cycles, a
    measurement against another orbit is left for the grader to refuse."""
    kept = unit.get("startup_measurement")
    if (not grade.settled_reference(solved)
            or (kept and kept["orbit_inputs"] == solved["inputs"]
                and all(kept["reference"][k] == solved["interval"][k] for k in kept["reference"]))):
        return unit
    measured = measure_start(unit, solved)
    if measured:
        return {**unit, "startup_measurement": measured}
    if "timing" in unit:
        return {**{k: v for k, v in unit.items() if k != "startup_measurement"},
                "timing_problem": "kept cycles do not cover this orbit: pack from the fleet cache again"}
    return unit


def fold(units: dict) -> None:
    """Keep the cycles that decide each cold start's times, with the times
    against the draw's own orbit, and drop the lists no grader reads. Cycles that
    cannot be reduced without loss stay whole."""
    for unit in units.values():
        for name in BULK:
            unit.get("clock", {}).pop(name, None)
        if "cycles" in unit:
            unit["whole_cycles"] = len(unit["cycles"])
    accepted, _ = accept(units)
    ratios: dict = {}
    for unit in accepted.values():
        if unit["kind"] != "start" or not usable(unit):
            continue
        solved = solver(unit["draw"], accepted, ratios)(unit["condition"], None, None)
        unit.update(timed(unit, solved))
        if "cycles" in unit and "startup_measurement" in unit:
            kept = timing_evidence([dict(t_end=t, vpp=v, irms=i) for t, v, i in unit["cycles"]],
                                   unit["startup_measurement"]["reference"])
            if kept:
                del unit["cycles"]
                unit["timing"] = kept


# -- settled references ------------------------------------------------------------

#: Solved orbit figures that carry a step error.
STEPPED = ("current_a", "x_port_ohm", "i_supply_a", "vpp_v", "duty_min", "duty_max",
           "frequency_hz", "drive_w", "irms_a")


def grid_solution(draw: int, crystal: str, div: int, units: dict) -> tuple[dict, dict]:
    """``(solution or {"error"}, inputs)`` of one forced-current grid."""
    ids = [f"d{draw:03d}_orbit_{crystal}_i{i}_t{div}" for i in range(len(pvt.AROUND))]
    rows = [units.get(uid) for uid in ids]
    inputs = {uid: pvt.input_ref(u) for uid, u in zip(ids, rows) if u}
    if not all(map(usable, rows)):
        return {"error": f"orbit units missing or unmeasured at T/{div}"}, inputs
    if any([r["current_a"] for r in rows] != r["grid_a"] for r in rows):
        raise ValueError(f"draw {draw} {crystal}: orbit units of different current grids")
    try:
        return periodic.solve(crystal, rows, pvt.xtal(rows[0]["condition"])), inputs
    except ValueError as exc:
        return {"error": str(exc)}, inputs


def step_ratios(crystal: str, units: dict) -> dict:
    """``{draw: {figure: T/400 value over T/200 value}}`` of every paired draw."""
    out = {}
    for d in sorted({u["draw"] for u in units.values()
                     if u["kind"] == "orbit" and u["crystal"] == crystal and u["div"] == 400}):
        (coarse, _), (fine, _) = (grid_solution(d, crystal, div, units) for div in periodic.DIVS)
        if "error" not in coarse and "error" not in fine:
            out[d] = {k: fine[k] / coarse[k] for k in STEPPED}
    return out


def solver(draw: int, units: dict, cache: dict | None = None):
    """The settled reference of one draw, as ``pvt_record.orbit_of`` gives it.

    A draw without its own T/400 grid takes the step change of the paired draws:
    the middle of their ratios, with the whole range of those ratios added to
    its error. It needs the nominal circuit and at least two drawn pairs. That is
    an estimate (``step_estimated``): it has no measured pair and grades no row
    that needs one."""
    cache = {} if cache is None else cache

    def solve(c: dict, _units, trace) -> dict:
        x = c["crystal"]
        coarse, inputs = grid_solution(draw, x, 200, units)
        fine, more = grid_solution(draw, x, 400, units)
        estimated = None
        if "error" in coarse:
            return {"inputs": inputs, "error": coarse["error"]}
        if more:
            inputs |= more
            if "error" in fine:
                return {"inputs": inputs, "error": fine["error"]}
        else:
            if x not in cache:
                cache[x] = step_ratios(x, units)
            ratios = cache[x]
            if mismatch.NOMINAL not in ratios or len(ratios) < 3:
                return {"inputs": inputs, "error": "too few T/400 orbits to bound the step error"}
            estimated = sorted(ratios)
            fine = {**coarse, "errors": dict(coarse["errors"])}
            for k in STEPPED:
                lo, hi = (f(r[k] for r in ratios.values()) for f in (min, max))
                fine[k] = coarse[k] * (lo + hi) / 2
                fine["errors"][k] = coarse["errors"].get(k, 0.0) + abs(coarse[k]) * (hi - lo)
        out = {**periodic.intervals(x, coarse, fine, trace, fixture=pvt.xtal(c)), "inputs": inputs}
        if estimated:
            out.update(step_estimated=True, verdict=dict.fromkeys(out["verdict"], "incomplete"),
                       pair={"agrees": False, "measured": False, "estimated_from_draws": estimated})
        return out

    return solve


# -- one draw ----------------------------------------------------------------------

def same_devices(draw: int, units: dict) -> dict:
    mine = {uid: u for uid, u in units.items() if u["draw"] == draw}
    hashes = {u["provenance"].get("devices_sha256") for u in mine.values()}
    decks = Counter(u["kind"] for u in mine.values())
    if draw == mismatch.NOMINAL:
        # Section tt multiplies every random term by zero, but the listing still
        # prints the unseeded factor of the resistor bodies.
        return {"same": None, "devices_sha256": None, "decks": dict(decks)}
    ok = len(hashes) == 1 and None not in hashes and all(
        u["seed"] == mismatch.seed_of(draw) for u in mine.values())
    return {"same": ok, "devices_sha256": hashes.pop() if ok else None, "decks": dict(decks)}


def frequency_case(draw: int, crystal: str, units: dict, cache: dict, div: int = 200) -> dict:
    """The CLK_OUT reading FREQ uses at one step, and whether it is settled."""
    name = "start" if crystal == "N" else "warm"
    unit = units.get(f"d{draw:03d}_{name}_{crystal}_t{div}")
    if not usable(unit) or not unit.get("clock", {}).get("complete"):
        return {"clock": {}, "settled": False, "reason": "no complete clock window"}
    solved = solver(draw, units, cache)(unit["condition"], None, grade.trace_of(unit))
    if "error" in solved:
        return {"clock": unit["clock"], "settled": False, "reason": solved["error"]}
    reached = bool(grade.settled_reference(solved) and solved["reached"]["arrives"])
    settled = grade.settled_clock(unit, solved["interval"], reached)
    return {"clock": unit["clock"], "settled": settled,
            "reason": "" if settled else "window not shown settled at the orbit"}


def grade_draw(draw: int, units: dict, ratios: dict) -> dict:
    """Everything but the step-pair rows (DRIVE, I-ACT, FREQ, I-OFF), which need
    the campaign."""
    mine, solve = by_condition(draw, units), solver(draw, units, ratios)
    for x in ("N", "H"):
        key = pvt.key(mismatch.condition(draw, x))
        if usable(mine.get(key)):
            mine[key] = timed(mine[key], solve(mine[key]["condition"], None, None))
    identity = same_devices(draw, units)
    out: dict = {"seed": mismatch.seed_of(draw), **identity, "verdict": {}, "figures": {},
                 "reasons": {}, "reached": {}, "step_error": {}}
    v, figures = out["verdict"], out["figures"]

    ac = units.get(f"d{draw:03d}_ac")
    for x in ("N", "H"):
        row = ac["rows"][x] if usable(ac) else {"status": "incomplete"}
        v[f"MARGIN {x}"] = {"pass": "pass", "miss": "fail"}.get(row["status"], "incomplete")
        figures[f"margin {x}"] = row.get("margin")
        figures[f"r_neg_ohm {x}"] = row.get("r_neg_ohm")

        case = grade.grade_case(mismatch.condition(draw, x), mine, solve)
        for name in ("START", "DUTY / LEVEL"):
            v[f"{name} {x}"] = case["verdict"][name]
        out["reached"][x] = bool(case.get("reached"))
        problem = mine.get(pvt.key(mismatch.condition(draw, x)), {}).get("timing_problem")
        if problem:
            case["reason"] = problem
        if "orbit_pair" in case:
            out["step_error"][x] = ("estimated" if "estimated_from_draws" in case["orbit_pair"]
                                    else "measured")
        reason = " | ".join(filter(None, (case["reason"], case.get("duty_reason"))))
        if reason:
            out["reasons"][x] = reason
        if "orbit" in case:
            figures[f"i_act_a {x}"] = case["orbit"]["i_supply_a"]
            figures[f"drive_w {x}"] = case["orbit"]["drive_w"]
        if "start" in case:
            figures[f"t90_s {x}"] = case["start"]["t90_s"]
            figures[f"t_settled_s {x}"] = case["start"]["t_settled_s"]
        unit = mine.get(pvt.key(mismatch.condition(draw, x)), {})
        figures[f"duty {x}"] = ((unit.get("tail_cycles") or {}).get("clock") or {}).get("duty")

    stopped = mismatch.condition(draw, pvt.STANDBY_CRYSTAL)
    key = pvt.key(stopped)
    cache = {key: solve(stopped, None, None)}
    for name in pvt.STANDBY_RUNS:
        case = grade.grade_standby_case(f"{name}_{key}", mine, cache)
        v[f"SUPPLY / EN {name}"] = case["verdict"]
        if case["reason"]:
            out["reasons"][name] = case["reason"]
        if "clk_10_110us_max_v" in case:
            figures[f"clk_low_max_v {name}"] = case["clk_10_110us_max_v"]
        if "xin_v" in case:
            figures[f"pin_max_v {name}"] = max(abs(x) for x in (*case["xin_v"], *case["xout_v"]))
        if name == "quiet":
            figures["i_off_a"] = case.get("i_off_a")
            out["standby_settled"] = case.get("settled_before_fall", False)
    return out


# -- the campaign -------------------------------------------------------------------

def covered(pairs: dict, d: int, read: dict) -> bool:
    """Whether the halved-step repeats speak for draw ``d``: the nominal circuit
    and a draw reading at least as far out were both repeated, and every repeat
    agreed."""
    repeated = [p for p in pairs.values() if p["repeated"]]
    return (all(p["agrees"] for p in repeated)
            and any(p["draw"] == mismatch.NOMINAL for p in repeated)
            and any(p["draw"] != mismatch.NOMINAL and abs(read[p["draw"]]) >= abs(read[d])
                    for p in repeated))


def pair_places(draws: dict, read: dict, repeated) -> dict:
    """``{name: draw}``: the nominal circuit, the worst draw, and every other
    draw that was repeated."""
    drawn = [d for d in read if d != mismatch.NOMINAL]
    worst = max(drawn, key=lambda d: abs(read[d]), default=None)
    others = {f"draw {d}": d for d in draws
              if d not in (mismatch.NOMINAL, worst) and d in read and repeated(d)}
    return {"nominal": mismatch.NOMINAL, "worst": worst, **others}


def current_rows(draws: dict, units: dict) -> dict:
    """DRIVE and I-ACT. The T/400 orbits that were run give the step pairs, under
    the same rule as FREQ: a draw reading further out than any pair stays
    incomplete, and the largest difference widens a draw without its own pair."""
    out: dict = {}
    for x in ("N", "H"):
        solved = {d: [grid_solution(d, x, div, units)[0] for div in periodic.DIVS] for d in draws}
        for row, key, figure, limit in (("DRIVE", "drive_w", "drive_w", 100e-6),
                                        ("I-ACT", "i_supply_a", "i_act_a", I_ACT_LIMIT[x])):
            name = f"{row} {x}"
            read = {d: s[0][key] for d, s in solved.items()
                    if "error" not in s[0] and draws[d]["reached"][x]}
            pairs = {}
            for where, d in pair_places(draws, read, lambda d: "error" not in solved[d][1]).items():
                base = read.get(d)
                half = solved[d][1].get(key) if d in solved else None
                rel = abs(base / half - 1) if base and half else None
                pairs[where] = {"draw": d, "base": base, "half": half, "relative_change": rel,
                                "repeated": rel is not None,
                                "agrees": rel is not None and rel <= STEP_REL}
            bound = max((p["relative_change"] for p in pairs.values() if p["agrees"]), default=None)
            for d, entry in draws.items():
                verdict = "incomplete"
                if d in read and not covered(pairs, d, read):
                    entry["reasons"][name] = "halved-step comparison incomplete"
                elif d in read:
                    lo, hi = entry["figures"][f"{figure} {x}"]
                    if entry["step_error"][x] == "estimated":
                        lo, hi = lo * (1 - bound), hi * (1 + bound)
                    verdict = verdicts.grade_interval([lo, hi], ceiling=limit)
                entry["verdict"][name] = verdict
            out[name] = {**pairs, "relative_bound": bound}
    return out


def repeat_problem(base: dict | None, half: dict | None) -> str | None:
    """Why ``half`` is not ``base`` run again at half the step."""
    if not usable(base) or not usable(half):
        return "not both measured"
    for key in ("draw", "seed", "kind", "condition", "stop_s", "irms_a", "t_off_s", "run", "pin"):
        if base.get(key) != half.get(key):
            return f"different {key}"
    if half["div"] != 2 * base["div"]:
        return "step is not halved"
    if base["provenance"]["deck_sha256"] == half["provenance"]["deck_sha256"]:
        return "one deck for both steps"
    if (base["draw"] != mismatch.NOMINAL and
            base["provenance"].get("devices_sha256") != half["provenance"].get("devices_sha256")):
        return "different devices"
    if base["kind"] == "standby":
        period = 1 / (base["condition"]["f_mhz"] * 1e6)
        longest = [u.get("max_step_s") for u in (base, half)]
        # Base runs made before the step was kept are tied to it by their deck.
        if longest[1] is None or any(s is not None and s > period / u["div"] * (1 + 1e-6)
                                     for s, u in zip(longest, (base, half))):
            return "measured step is not the stated one"
        return None
    # The shift is summed over the solver's own steps across the clock window.
    coarse, fine = (abs(u.get("clock", {}).get("step_shift_ppm") or math.inf) for u in (base, half))
    wide, narrow = (abs(periodic.trap_shift_ppm(u["div"])) * 1.01 for u in (base, half))
    return None if narrow < coarse <= wide and fine <= narrow else "measured step is not the stated one"


def frequency_rows(draws: dict, units: dict, ratios: dict) -> dict:
    """Halved-step pairs at the nominal circuit, each crystal's worst draw and
    every other repeated draw. The largest bound widens every reading without a
    repeat, and a draw reading further out than any repeat stays incomplete."""
    pairs: dict = {}
    for x in mismatch.CRYSTALS:
        def unit(d, div, x=x):
            return units.get(f"d{d:03d}_{'start' if x == 'N' else 'warm'}_{x}_t{div}")

        def fine(d, unit=unit):
            return usable(unit(d, 400))
        base = {d: frequency_case(d, x, units, ratios) for d in draws}
        read = {d: b["clock"]["corrected_error_ppm"] for d, b in base.items() if b["clock"]}
        mine = {}
        for where, d in pair_places(draws, read, fine).items():
            first = base.get(d) or {"clock": {}, "settled": False}
            half = (frequency_case(d, x, units, ratios, 400) if d is not None
                    else {"clock": {}, "settled": False})
            pair = grade.pair_agrees(first["clock"], half["clock"])
            pair.update(draw=d, settled=[first["settled"], half["settled"]],
                        repeated=bool(d in read and fine(d)),
                        base_corrected_ppm=first["clock"].get("corrected_error_ppm"),
                        half_corrected_ppm=half["clock"].get("corrected_error_ppm"))
            if pair["repeated"]:
                pair["repeat_problem"] = repeat_problem(unit(d, 200), unit(d, 400))
            pair["agrees"] = (pair["agrees"] and all(pair["settled"])
                              and not pair.get("repeat_problem"))
            mine[where] = pair
        bound = max((p["step_bound_ppm"] for p in mine.values() if p["agrees"]), default=None)
        for d, entry in draws.items():
            verdict, name = "incomplete", f"FREQ {x}"
            if d in read:
                entry["figures"][f"freq_error_ppm {x}"] = read[d]
            if not base[d]["settled"]:
                entry["reasons"][name] = base[d]["reason"]
            elif not covered(mine, d, read):
                entry["reasons"][name] = "halved-step comparison incomplete"
            else:
                pair = next((p for p in mine.values() if p["draw"] == d and p["agrees"]), None)
                interval = grade.frequency_interval(base[d]["clock"], bound, pair)
                entry["figures"][f"freq_interval_ppm {x}"] = interval
                verdict = verdicts.grade_interval(interval, floor=-grade.FREQ_LIMIT_PPM,
                                                  ceiling=grade.FREQ_LIMIT_PPM)
            entry["verdict"][name] = verdict
        pairs[x] = {**mine, "step_bound_ppm": bound}
    return pairs


def standby_settled(draw: int, unit: dict, units: dict, ratios: dict) -> bool:
    """Whether a quiet run is complete and was shown settled up to EN falling."""
    c = mismatch.condition(draw, pvt.STANDBY_CRYSTAL)
    uid = f"quiet_{pvt.key(c)}"
    case = grade.grade_standby_case(uid, {uid: unit},
                                    {pvt.key(c): solver(draw, units, ratios)(c, None, None)})
    return bool(case.get("settled_before_fall")) and not unit.get("window_problems")


def standby_current_rows(draws: dict, units: dict, ratios: dict) -> dict:
    """I-OFF with its halved-step repeats, under the same rule as FREQ. Both runs
    of a pair must be shown settled when EN fell."""
    def repeat(d):
        return units.get(f"d{d:03d}_standby_quiet_t{2 * pvt.STANDBY_DIV}")

    def half(d):
        return repeat(d).get("i_off_a") if usable(repeat(d)) else None
    read = {d: e["figures"]["i_off_a"] for d, e in draws.items()
            if e["figures"].get("i_off_a") is not None}
    pairs = {}
    for where, d in pair_places(draws, read, half).items():
        fine, base = half(d) if d is not None else None, read.get(d)
        rel = abs(fine / base - 1) if fine and base else None
        pairs[where] = {"draw": d, "base_a": base, "half_a": fine, "relative_change": rel,
                        "repeated": rel is not None, "settled": [False, False]}
        if rel is not None:
            runs = units[f"d{d:03d}_standby_quiet"], repeat(d)
            pairs[where].update(repeat_problem=repeat_problem(*runs), settled=[
                standby_settled(d, u, units, ratios) for u in runs])
        pairs[where]["agrees"] = (rel is not None and rel <= STEP_REL and all(pairs[where]["settled"])
                                  and not pairs[where]["repeat_problem"])
    bound = max((p["relative_change"] for p in pairs.values() if p["agrees"]), default=None)
    for d, entry in draws.items():
        verdict = "incomplete"
        if d in read and not entry.get("standby_settled"):
            entry["reasons"]["I-OFF"] = "not shown settled when EN fell"
        elif d in read and not covered(pairs, d, read):
            entry["reasons"]["I-OFF"] = "halved-step comparison incomplete"
        elif d in read:
            verdict = verdicts.grade_interval([read[d] * (1 - bound), read[d] * (1 + bound)],
                                              ceiling=I_OFF_LIMIT)
        entry["verdict"]["I-OFF quiet"] = verdict
    return {**pairs, "relative_bound": bound}


def summarize_rows(draws: dict, required=mismatch.DRAWS) -> dict:
    """Every required draw has a place in every row, whatever was returned. A
    draw whose decks differ, or whose seed or devices repeat, cannot pass."""
    seeds = Counter(draws[d]["seed"] for d in required if d in draws)
    circuits = Counter(draws[d]["devices_sha256"] for d in required if d in draws)
    rows = {}
    for row, cases in ROWS.items():
        found = {}
        for d in required:
            entry = draws.get(d)
            sound = (entry is not None and entry["same"] and seeds[entry["seed"]] == 1
                     and circuits[entry["devices_sha256"]] == 1)
            found[d] = grade.overall([entry["verdict"].get(f"{row} {x}", "incomplete") if sound
                                      else "incomplete" for x in cases])
        counts = Counter(found.values())
        rows[row] = {"verdict": {"pass": "pass", "fail": "miss"}.get(
                         grade.overall(list(found.values())), "incomplete"),
                     "draws": len(found), "pass": counts["pass"], "miss": counts["fail"],
                     "incomplete": counts["incomplete"],
                     "missed_draws": [d for d, r in found.items() if r == "fail"],
                     "incomplete_draws": [d for d, r in found.items() if r == "incomplete"]}
    return rows


def spread(draws: dict) -> dict:
    """Extremes and spread of every figure over the 200 draws."""
    values: dict = {}
    for d, entry in draws.items():
        if d == mismatch.NOMINAL:
            continue
        for name, x in entry["figures"].items():
            if x is None or (isinstance(x, list) and None in x):
                continue
            lo, hi = (min(x), max(x)) if isinstance(x, list) else (x, x)
            values.setdefault(name, []).append((lo, hi, d))
    out = {}
    for name, rows in sorted(values.items()):
        mid = [(a + b) / 2 for a, b, _ in rows]
        low, high = min(rows, key=lambda r: r[0]), max(rows, key=lambda r: r[1])
        out[name] = {"draws": len(rows), "min": low[0], "min_draw": low[2], "max": high[1],
                     "max_draw": high[2], "mean": statistics.fmean(mid),
                     "sd": statistics.stdev(mid) if len(mid) > 1 else None}
    return out


def device_spread(units: dict) -> dict:
    """Mean and standard deviation of every drawn device value."""
    tables = [u["devices"] for u in units.values()
              if u["kind"] == "ac" and u["draw"] != mismatch.NOMINAL and "devices" in u]
    if len(tables) < 2:
        return {}
    return {name: {"mean": statistics.fmean(t[name] for t in tables),
                   "sd": statistics.stdev(t[name] for t in tables),
                   "distinct": len({t[name] for t in tables})} for name in tables[0]}


def high_esr(units: dict) -> dict:
    out = {}
    for uid, unit in sorted(units.items()):
        if unit["kind"] != "esr":
            continue
        ac = units.get(f"d{unit['draw']:03d}_ac")
        r_neg = ac["rows"][unit["crystal"]].get("r_neg_ohm") if usable(ac) else None
        decay = unit.get("decay", {}) if usable(unit) else {}
        times = unit["esr_ohm"] / r_neg if r_neg else None
        # The control needs twice the draw's own R_neg, so without the AC sweep
        # the run shows nothing (spec section 4).
        control = ("incomplete" if times is None or times < 2 * (1 - 1e-9)
                   else {"fail": "fails to start", "pass": "starts"}.get(decay.get("verdict"), "incomplete"))
        out[uid] = {"draw": unit["draw"], "crystal": unit["crystal"], "r_m_ohm": unit["esr_ohm"],
                    "times_r_neg": times, "decay": decay, "control": control,
                    "failed_to_start": control == "fails to start"}
    return out


def evaluate(units: dict) -> tuple[dict, dict]:
    failed = {uid: problem_of(u) for uid, u in units.items() if not usable(u)}
    units, rejected = accept(units)
    same = {k: sorted({str(u["provenance"].get(k)) for u in units.values()}) for k in SAME}
    if any(len(v) != 1 for v in same.values()):
        raise ValueError(f"units from different inputs: {same}")
    returned = sorted({u["draw"] for u in units.values()})
    ratios = {x: step_ratios(x, units) for x in mismatch.CRYSTALS}
    draws = {d: grade_draw(d, units, ratios) for d in returned}
    summary = {"current_pairs": current_rows(draws, units),
               "frequency_pairs": frequency_rows(draws, units, ratios),
               "orbit_step_ratios": ratios,
               "standby_current_pairs": standby_current_rows(draws, units, ratios),
               "rows": summarize_rows(draws), "figures": spread(draws),
               "devices": device_spread(units), "high_esr": high_esr(units),
               "provenance": {k: v[0] for k, v in same.items()},
               "failed_units": dict(sorted((failed | rejected).items()))}
    return summary, draws


# -- follow-up units -----------------------------------------------------------------

def follow_up(units: dict) -> list[dict]:
    """Halved-step repeats and high-ESR crystals at the nominal circuit and at
    the draws the campaign selects. A unit that failed is asked for again."""
    summary, draws = evaluate(units)
    units, _ = accept(units)
    plans = []
    for x in mismatch.CRYSTALS:
        solved = {d: grid_solution(d, x, 200, units)[0] for d in draws if d != mismatch.NOMINAL}
        solved = {d: s for d, s in solved.items() if "error" not in s}
        for key in ("current_a", "i_supply_a"):
            for pick in (min, max) if solved else ():
                d = pick(solved, key=lambda n: solved[n][key])
                currents = units[f"d{d:03d}_orbit_{x}_i0_t200"]["grid_a"]
                plans += [(d, p) for p in mismatch.orbit_plan(d, currents, x, (400,))]
    for x in mismatch.CRYSTALS:
        for where in ("nominal", "worst"):
            d = summary["frequency_pairs"][x][where]["draw"]
            name = f"start_{x}" if x == "N" else f"warm_{x}"
            base = units.get(f"d{d:03d}_{name}_t200") if d is not None else None
            if base:
                plans.append((d, mismatch.start_plan(d, x, base["stop_s"], 400) if x == "N"
                              else mismatch.warm_plan(d, x, base["irms_a"], 400)))
    for where in ("nominal", "worst"):
        d = summary["standby_current_pairs"][where]["draw"]
        base = units.get(f"d{d:03d}_standby_quiet") if d is not None else None
        if base:
            plans.append((d, mismatch.standby_plan(d, base["irms_a"], "quiet", 2 * pvt.STANDBY_DIV)))
    for x in ("N", "H"):
        rneg = {d: e["figures"].get(f"r_neg_ohm {x}") for d, e in draws.items()}
        drawn = [d for d, r in rneg.items() if r and d != mismatch.NOMINAL]
        picks = {mismatch.NOMINAL, *(f(drawn, key=rneg.get) for f in (min, max) if drawn)}
        for d in sorted(picks):
            if rneg.get(d):
                plans.append((d, (f"d{d:03d}_esr_{x}", "esr", {
                    "crystal": x, "div": 200, "stop_s": 0.4e-3, "esr_ohm": 2 * max(
                        r for r in rneg.values() if r)})))
    return [{"draw": d, "uid": uid, "kind": kind, "meta": meta}
            for uid, (d, kind, meta) in {u: (d, k, m) for d, (u, k, m) in plans}.items()
            if not usable(units.get(uid))]


def write(record: Path, units: dict) -> None:
    summary, draws = evaluate(units)
    run.dump(record / "summary.json", summary)
    run.dump(record / "draws.json.gz", draws)
    for row, r in summary["rows"].items():
        print(f"{row:14s} {r['verdict']:10s} pass {r['pass']} miss {r['miss']} "
              f"incomplete {r['incomplete']}")


def pack(record: Path, caches: list[Path], pdk=None) -> None:
    """Grade in a staging directory and publish the files together. A record is
    never packed over: results already there stay as they are."""
    record = record.resolve()
    if record.exists() and (not record.is_dir() or any(record.iterdir())):
        raise ValueError(f"{record}: pack needs a new or empty directory")
    units = load_cache(caches)
    if not units:
        raise ValueError("no units in " + ", ".join(map(str, caches)))
    check_decks(units, pdk or find_pdk(), run.NETLIST.read_text())
    fold(units)
    record.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".pack-", dir=record.parent) as scratch:
        staged = Path(scratch) / "record"
        run.dump(staged / "units.json.gz", units)
        run.dump(staged / "fleet-jobs.json", evidence(caches))
        write(staged, mismatch.campaign.load(staged / "units.json.gz"))
        staged.rename(record)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("pack", "grade", "follow"))
    parser.add_argument("paths", type=Path, nargs="+")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.action == "grade":
        units = mismatch.campaign.load(args.paths[0] / "units.json.gz")
        write(args.out or args.paths[0], units)
        return 0
    if args.action == "follow":
        units = load_cache(args.paths)
        fold(units)
        print(json.dumps(follow_up(units), indent=1))
        return 0
    pack(args.paths[0], args.paths[1:])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
