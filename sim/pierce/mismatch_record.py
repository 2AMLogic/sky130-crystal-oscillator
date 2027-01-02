#!/usr/bin/env python3
"""Verdicts of the run 3 mismatch campaign (``mismatch.py``).

    mismatch_record.py pack RECORD CACHE [CACHE ...]   keep the measurements, then grade
    mismatch_record.py grade RECORD [--out DIR]        regrade RECORD/units.json.gz
    mismatch_record.py follow CACHE [CACHE ...] > units.json
                                     follow-up units the returned draws call for

The graders are those of run 2 (``pvt_record.py``), applied to one draw at a
time. A draw with a missing unit, a failed simulation, or decks that do not all
hold the same devices is incomplete.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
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

ROWS = {"MARGIN": ("N", "H"), "START": ("N", "H"), "DRIVE": ("N", "H"),
        "DUTY / LEVEL": ("N", "H"), "FREQ": ("N", "H", "S"), "I-ACT": ("N", "H"),
        "I-OFF": ("quiet",), "SUPPLY / EN": tuple(pvt.STANDBY_RUNS)}
I_ACT_LIMIT = {"N": 600e-6, "H": 1.2e-3}
I_OFF_LIMIT = 1e-6
STEP_REL = 0.05
SAME = ("netlist_sha256", "pdk_stamp", "engine_version")
#: Per-edge lists that no grader reads.
BULK = ("rises_s", "falls_s", "cycle_lows_v", "cycle_highs_v")


# -- units -----------------------------------------------------------------------

def usable(unit: dict | None) -> bool:
    return bool(unit) and not (unit.get("error") or unit.get("record_problem")
                               or unit.get("tail_problem"))


def load_cache(directories: list[Path]) -> dict:
    """One reduction per unit. A later directory replaces only a failed unit."""
    units: dict = {}
    for directory in directories:
        for path in sorted(directory.rglob("d[0-9]*.json.gz")):
            unit = mismatch.campaign.load(path)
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
    """Which fleet job returned what, and how every unit that ran in two jobs
    compares. The raw file digests of two runs differ by ngspice's date line, so
    the comparison is over every value the reduction keeps."""
    jobs, seen = {}, {}
    for directory in directories:
        for path in sorted(directory.rglob("d[0-9]*.json.gz")):
            job = next((p for p in path.parts if p.startswith("rs-")), "local")
            unit = mismatch.campaign.load(path)
            entry = jobs.setdefault(job, {"units": 0, "draws": set(), "source_commit":
                                          unit["provenance"].get("source_commit")})
            entry["units"] += 1
            entry["draws"].add(unit["draw"])
            seen.setdefault(unit["uid"], []).append((job, path))
            receipt = next((p / "run.json" for p in path.parents if p.name == job), None)
            if receipt and receipt.exists() and "instance_type" not in entry:
                run_ = json.loads(receipt.read_text())
                entry.update({k: run_.get(k) for k in ("instance_type", "image_id", "started_at",
                                                       "wall_seconds", "exit_code")})
    repeats = {}
    for uid, runs in sorted(seen.items()):
        if len(runs) > 1:
            first, *others = (mismatch.campaign.load(path) for _, path in runs)
            values = dict(leaves(first))
            repeats[uid] = {
                "seed": first["seed"], "jobs": [job for job, _ in runs], "values": len(values),
                "same_deck": all(u["provenance"]["deck_sha256"] == first["provenance"]["deck_sha256"]
                                 for u in others),
                "same_devices": all(u["provenance"]["devices_sha256"]
                                    == first["provenance"]["devices_sha256"] for u in others),
                "identical": all(dict(leaves(u)) == values for u in others)}
    return {"jobs": {k: {**v, "draws": sorted(v["draws"])} for k, v in sorted(jobs.items())},
            "repeated_units": repeats}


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


def fold(units: dict) -> None:
    """Replace each cold start's per-cycle envelope by its timing against the
    draw's own orbit, and drop the lists no grader reads."""
    for unit in units.values():
        for name in BULK:
            unit.get("clock", {}).pop(name, None)
        if "cycles" not in unit:
            continue
        cycles = [dict(t_end=t, vpp=v, irms=i) for t, v, i in unit.pop("cycles")]
        solved = solver(unit["draw"], units)(unit["condition"], None, None)
        if "interval" not in solved or not solved["pair"]["agrees"]:
            continue
        reference = {k: solved["interval"][k] for k in ("vpp_v", "irms_a")}
        times = periodic.start_times(cycles, reference)
        earliest, previous = times["t_settled_earliest_s"], 0.0
        for row in cycles:
            if row["t_end"] == earliest:
                break
            previous = row["t_end"]
        unit["startup_measurement"] = {
            "reference": reference, "orbit_inputs": solved["inputs"], "times": times,
            "earliest_cycle_start_s": previous if earliest is not None else None,
            "whole_cycles": len(cycles)}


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
    its error. It needs the nominal circuit and at least two drawn pairs."""
    cache = {} if cache is None else cache

    def solve(c: dict, _units, trace) -> dict:
        x = c["crystal"]
        coarse, inputs = grid_solution(draw, x, 200, units)
        fine, more = grid_solution(draw, x, 400, units)
        step = "own T/400 grid"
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
            step = f"T/400 grids of draws {sorted(ratios)}"
            fine = {**coarse, "errors": dict(coarse["errors"])}
            for k in STEPPED:
                lo, hi = (f(r[k] for r in ratios.values()) for f in (min, max))
                fine[k] = coarse[k] * (lo + hi) / 2
                fine["errors"][k] = coarse["errors"].get(k, 0.0) + abs(coarse[k]) * (hi - lo)
        return {**periodic.intervals(x, coarse, fine, trace, fixture=pvt.xtal(c)),
                "inputs": inputs, "step": step}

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
    reached = bool(solved["pair"]["agrees"] and solved["reached"]["arrives"])
    settled = grade.settled_clock(unit, solved["interval"], reached)
    return {"clock": unit["clock"], "settled": settled,
            "reason": "" if settled else "window not shown settled at the orbit"}


def grade_draw(draw: int, units: dict, ratios: dict) -> dict:
    """Everything but the step-pair rows (FREQ, I-OFF), which need the campaign."""
    mine, solve = by_condition(draw, units), solver(draw, units, ratios)
    identity = same_devices(draw, units)
    out: dict = {"seed": mismatch.seed_of(draw), **identity, "verdict": {}, "figures": {},
                 "reasons": {}}
    v, figures = out["verdict"], out["figures"]

    ac = units.get(f"d{draw:03d}_ac")
    for x in ("N", "H"):
        row = ac["rows"][x] if usable(ac) else {"status": "incomplete"}
        v[f"MARGIN {x}"] = {"pass": "pass", "miss": "fail"}.get(row["status"], "incomplete")
        figures[f"margin {x}"] = row.get("margin")
        figures[f"r_neg_ohm {x}"] = row.get("r_neg_ohm")

        case = grade.grade_case(mismatch.condition(draw, x), mine, solve)
        for name in ("START", "DRIVE", "DUTY / LEVEL"):
            v[f"{name} {x}"] = case["verdict"][name]
        v[f"I-ACT {x}"] = (verdicts.grade_interval(case["orbit"]["i_supply_a"], ceiling=I_ACT_LIMIT[x])
                           if case.get("reached") else "incomplete")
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


def frequency_rows(draws: dict, units: dict, ratios: dict) -> dict:
    """Halved-step pairs at the nominal circuit, each crystal's worst draw and
    every other repeated draw. The largest bound widens every reading without a
    repeat, and a draw reading further out than any repeat stays incomplete."""
    pairs: dict = {}
    for x in mismatch.CRYSTALS:
        def fine(d, x=x):
            return usable(units.get(f"d{d:03d}_{'start' if x == 'N' else 'warm'}_{x}_t400"))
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
            pair["agrees"] = pair["agrees"] and all(pair["settled"])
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


def standby_current_rows(draws: dict, units: dict) -> dict:
    """I-OFF with its halved-step repeats, under the same rule as FREQ."""
    def half(d):
        unit = units.get(f"d{d:03d}_standby_quiet_t{2 * pvt.STANDBY_DIV}")
        return unit.get("i_off_a") if usable(unit) else None
    read = {d: e["figures"]["i_off_a"] for d, e in draws.items()
            if e["figures"].get("i_off_a") is not None}
    pairs = {}
    for where, d in pair_places(draws, read, half).items():
        fine, base = half(d) if d is not None else None, read.get(d)
        rel = abs(fine / base - 1) if fine and base else None
        pairs[where] = {"draw": d, "base_a": base, "half_a": fine, "relative_change": rel,
                        "repeated": rel is not None,
                        "agrees": rel is not None and rel <= STEP_REL}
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
        ac = units[f"d{unit['draw']:03d}_ac"]["rows"][unit["crystal"]]
        decay = unit.get("decay", {})
        out[uid] = {"draw": unit["draw"], "crystal": unit["crystal"], "r_m_ohm": unit["esr_ohm"],
                    "times_r_neg": unit["esr_ohm"] / ac["r_neg_ohm"], "decay": decay,
                    "failed_to_start": decay.get("verdict") == "fail"}
    return out


def evaluate(units: dict) -> tuple[dict, dict]:
    same = {k: sorted({str(u["provenance"].get(k)) for u in units.values()}) for k in SAME}
    if any(len(v) != 1 for v in same.values()):
        raise ValueError(f"units from different inputs: {same}")
    returned = sorted({u["draw"] for u in units.values()})
    ratios = {x: step_ratios(x, units) for x in mismatch.CRYSTALS}
    draws = {d: grade_draw(d, units, ratios) for d in returned}
    summary = {"frequency_pairs": frequency_rows(draws, units, ratios),
               "orbit_step_ratios": ratios,
               "standby_current_pairs": standby_current_rows(draws, units),
               "rows": summarize_rows(draws), "figures": spread(draws),
               "devices": device_spread(units), "high_esr": high_esr(units),
               "provenance": {k: v[0] for k, v in same.items()},
               "failed_units": {uid: u.get("error") or u.get("record_problem") or u.get("tail_problem")
                                for uid, u in sorted(units.items()) if not usable(u)}}
    return summary, draws


# -- follow-up units -----------------------------------------------------------------

def follow_up(units: dict) -> list[dict]:
    """Halved-step repeats and high-ESR crystals at the nominal circuit and at
    the draws the campaign selects, and cold starts whose record was too short."""
    summary, draws = evaluate(units)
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
            if uid not in units]


def write(record: Path, units: dict) -> None:
    summary, draws = evaluate(units)
    run.dump(record / "summary.json", summary)
    run.dump(record / "draws.json.gz", draws)
    for row, r in summary["rows"].items():
        print(f"{row:14s} {r['verdict']:10s} pass {r['pass']} miss {r['miss']} "
              f"incomplete {r['incomplete']}")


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
    caches = args.paths[1:] if args.action == "pack" else args.paths
    units = load_cache(caches)
    fold(units)
    if args.action == "follow":
        print(json.dumps(follow_up(units), indent=1))
        return 0
    run.dump(args.paths[0] / "units.json.gz", units)
    run.dump(args.paths[0] / "fleet-jobs.json", evidence(caches))
    write(args.paths[0], units)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
