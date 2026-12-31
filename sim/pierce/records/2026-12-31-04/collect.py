"""Reduce local and fleet simulations, verifying source, condition and waveform identities."""
import argparse
import hashlib
import json
import math
import os
import tempfile
from bisect import bisect_left, bisect_right
from itertools import pairwise
from pathlib import Path

import campaign
from campaign import pvt


def waveform(w, meta, *, from_enable=False):
    c = meta["condition"]
    period = 1 / (c["f_mhz"] * 1e6)
    t = w["time"]
    step = period / meta["div"]
    problem = pvt.verdicts.record_problem(t, [w[k] for k in ("vd", "im", "clock")], meta["stop_s"])
    if problem or (from_enable and not 0 <= t[0] <= step):
        raise ValueError(problem or "trace does not start at enable")
    if max(b - a for a, b in pairwise(t)) > step * (1 + 1e-6):
        raise ValueError("gap in solver-point record")
    return pvt.verdicts.Waveforms(t, w["vd"], w["im"], w["clock"], None, c["vdd"], t[-1], step)


def duty_suffix(w, rows):
    """Continuous suffix whose every complete clock period is proven inside both limits."""
    t, clk = w.t, w.clk
    rises, falls = pvt.measure.clock_edges(t, clk, w.vdd)
    if len(rises) < 2 or not falls or not rows:
        return {"complete": False}
    crystal = [r["t_start"] for r in rows] + [rows[-1]["t_end"]]
    start = rises[0]
    last_fail = None
    count = 0
    worst_lo, worst_hi, worst_low_rail, worst_high_rail = 1.0, 0.0, -math.inf, math.inf
    for a, b in pairwise(rises):
        i = bisect_right(falls, a)
        one = (bisect_left(falls, b) == i + 1 and bisect_right(crystal, b) - bisect_right(crystal, a) == 1)
        if one:
            f = falls[i]
            ea, ef, eb = (pvt.measure.crossing_bound(t, x) for x in (a, f, b))
        if one and b - a > ea + eb:
            lo, hi = pvt.window.duty_bounds(a, f, b, ea, ef, eb)
            values = clk[bisect_left(t, a):bisect_right(t, b)]
            low, high = min(values, default=w.vdd / 2), max(values, default=w.vdd / 2)
            if hi < 0.45 or lo > 0.55 or low > 0.1 * w.vdd or high < 0.9 * w.vdd:
                last_fail = {"window_s": [a, b], "duty_bounds": [lo, hi], "rails_v": [low, high]}
            if lo >= 0.45 and hi <= 0.55 and low <= 0.1 * w.vdd and high >= 0.9 * w.vdd:
                count += 1
                worst_lo, worst_hi = min(worst_lo, lo), max(worst_hi, hi)
                worst_low_rail, worst_high_rail = max(worst_low_rail, low), min(worst_high_rail, high)
                continue
        start, count = b, 0
        worst_lo, worst_hi, worst_low_rail, worst_high_rail = 1.0, 0.0, -math.inf, math.inf
    period = rows[-1]["period"]
    return {"complete": t[-1] - min(rises[-1], falls[-1], crystal[-1]) <= period + w.tmax,
            "record_end_s": t[-1], "last_definite_failure": last_fail, "periods": count,
            "passing_window_s": [start, rises[-1]],
            "duty_bounds": [worst_lo, worst_hi] if count else None,
            "worst_cycle_rails_v": [worst_low_rail, worst_high_rail] if count else None}


def clock_unit(raw, meta):
    w = waveform(raw, meta)
    c = meta["condition"]
    clock = pvt.clock_reading(raw, c, meta["div"])
    if clock["complete"]:
        clock["endpoint_step_s"] = [pvt.measure.crossing_bound(w.t, x) for x in clock["window_s"]]
    rows = pvt.verdicts.cycles(w)
    return {"clock": clock, "tail_cycles": pvt.native_tail(w, rows)}


def reduce(path, group, plan):
    uid, deck, meta = plan
    info = campaign.load(path / "receipt.json")
    digest = hashlib.sha256(deck.encode()).hexdigest()
    if (campaign.load(path / "meta.json") != dict(meta, uid=uid, kind=group, deck_sha256=digest)
            or (path / "deck.spice").read_text() != deck or info["deck_sha256"] != digest
            or info["netlist_sha256"] != campaign.NETLIST_SHA256 or info["pdk_stamp"] != pvt.find_pdk().version
            or info["engine_version"] != campaign.ENGINE_VERSION
            or info["job_id"] != "local-54-" + group
            or info["ngspice_init"] != campaign.ngspice_init()
            or (path / ".spiceinit").read_text().splitlines() != info["ngspice_init"]):
        raise ValueError(f"{uid}: input, worker or simulator receipt mismatch")

    campaign.check_receipt(group, meta, info)
    return measure(path, group, uid, meta, info, path / "deck.spice")


def measure_waveforms(path, group, meta, read):
    if group in ("orbit", "passive-orbit"):
        return pvt.orbit_unit(path, meta, read)
    if group == "standby":
        return pvt.standby_unit(path, meta, read)
    if group in ("frequency", "clock-control"):
        return clock_unit(read(path / "tail.raw"), meta)
    data = pvt.start_unit(path, meta, read)
    if group != "control" and not data.get("record_problem"):
        # Compare the old T/20 export with native solver cycles from the very same transient.
        data["linearized_tail"]["last_cycle_end_s"] = data["cycles"][-1][0] if data["cycles"] else None
        w = waveform(read(path / "solver.raw"), meta, from_enable=True)
        rows = pvt.verdicts.cycles(w)
        data.update(tail_cycles=pvt.native_tail(w, rows), duty_suffix=duty_suffix(w, rows),
                    cycles=[[r["t_end"], r["vpp"], r["irms"]] for r in rows])
    return data


class WaveformReadError(ValueError):
    """The waveform could not be authenticated or decoded."""


def measure(path, group, uid, meta, info, deck_path):
    """Numerical measurements of one unit whose inputs have been verified."""
    def read(raw):
        try:
            wave = pvt.run.read_raw(raw, expected_sha256=pvt.waveform_digest(info, raw.name))
        except ValueError as exc:
            raise WaveformReadError(str(exc)) from exc
        if not wave["time"]:
            raise ValueError(f"{raw.name}: empty waveform")
        return wave

    try:
        data = measure_waveforms(path, group, meta, read)
    except WaveformReadError:
        raise
    except ValueError as exc:
        data = {"record_problem": str(exc)}

    if group == "passive-orbit":
        deck = deck_path.read_bytes()
        if hashlib.sha256(deck).hexdigest() != info["deck_sha256"]:
            raise ValueError(f"{uid}: passive orbit deck differs from its receipt")
        title = deck.split(b"\n", 1)[0].decode()
        if title.startswith(campaign.SEED_PREFIX):
            data["passive_seed"] = json.loads(title.removeprefix(campaign.SEED_PREFIX))
        elif info["job_id"] != "local-54-passive-orbit":
            # Untagged decks used the original record's search currents.
            data["passive_seed"] = campaign.load(campaign.HERE / "passive-seeds.json")[pvt.key(meta["condition"])]
    return dict(data, **meta, uid=uid, kind=group, provenance=info)


def store(cache, group, uid, data):
    target = cache / group / (uid + ".json.gz")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as scratch:
        temporary = Path(scratch) / target.name
        pvt.run.dump(temporary, data)
        try:
            os.link(temporary, target)
        except FileExistsError:
            if campaign.load(target) != campaign.load(temporary):
                raise ValueError(f"{target}: conflicting reduction for {uid}; collect the repeat in a fresh cache")
    print(group, uid, flush=True)


def collect_fleet(work, cache, groups):
    """Reduce the returned ``klt sim`` jobs written by ``campaign.write_jobs``."""
    for group in groups:
        for where in sorted((work / group).glob("job-*")):
            if not (where / "report.json").is_file():
                continue
            meta = campaign.load(where / "meta.json")
            report = campaign.load(where / "report.json")
            outputs = {name for unit in meta.values() for name in pvt.waveform_names(group, unit)}
            info, dirs = pvt.run.campaign_inputs(where, group, meta, outputs, report)
            results = {u["id"]: u for u in report["units"]}
            if len(results) != len(report["units"]):
                raise ValueError(f"{where}: duplicate unit in simulator report")
            if (info["netlist_sha256"] != campaign.NETLIST_SHA256 or info["pdk_stamp"] != pvt.find_pdk().version
                    or info["engine_version"] != campaign.ENGINE_VERSION
                    or not (info["job_id"] or "").startswith("klt-sim-")):
                raise ValueError(f"{where}: netlist, worker or simulator mismatch")
            for uid, path in dirs.items():
                result = results.get(uid, {})
                digest = info["deck_sha256"][uid]
                if meta[uid]["deck_sha256"] != digest:
                    raise ValueError(f"{uid}: metadata belongs to another deck")
                if result.get("deck_sha256") != digest:
                    print(group, uid, "not reduced: deck digest missing or different", flush=True)
                    continue
                receipt = {k: info.get(k) for k in (*pvt.PROVENANCE, "job_id")}
                receipt.update(deck_sha256=digest, exit_code=result.get("exit_code"),
                               unit_status=result.get("status"), timed_out=result.get("timed_out"),
                               output_sha256=result.get("output_sha256"))
                try:
                    campaign.check_receipt(group, meta[uid], receipt)
                except ValueError as exc:
                    print(group, uid, "not reduced:", exc, flush=True)
                    continue
                unit_meta = {k: v for k, v in meta[uid].items() if k not in ("uid", "kind", "deck_sha256")}
                store(cache, group, uid, measure(path, group, uid, unit_meta, receipt, where / f"{uid}.spice"))


def collect(work, cache, groups, *, new_only=False):
    for group in groups:
        for plan in campaign.plans(group, work):
            uid = plan[0]
            path = work / group / uid
            target = cache / group / (uid + ".json.gz")
            receipt = path / "receipt.json"
            if not receipt.exists():
                continue
            if new_only and target.exists():
                existing = campaign.load(target)
                if (existing["provenance"] == campaign.load(receipt)
                        and all(existing.get(k) == v for k, v in plan[2].items())):
                    continue
            store(cache, group, uid, reduce(path, group, plan))


def passive_seeds(cache, target):
    selected = campaign.passive_trials(campaign.load(campaign.SOURCE / "startup-cases.json.gz"))
    seeds = {}
    for uid, c in selected.items():
        unit = campaign.load(cache / "passive" / (uid + ".json.gz"))
        if unit["condition"] != c or unit["uid"] != uid or unit["kind"] != "passive":
            raise ValueError(f"{uid}: wrong passive trial")
        campaign.check_receipt("passive", unit, unit["provenance"])
        seeds[uid] = campaign.passive_seed(unit)
    pvt.run.dump(target, seeds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("groups", nargs="+", choices=campaign.GROUPS)
    parser.add_argument("--new-only", action="store_true", help="process new receipts in an ongoing run")
    parser.add_argument("--passive-seeds", type=Path, help="write orbit seeds from the four passive trials")
    parser.add_argument("--fleet", action="store_true", help="work holds returned klt sim jobs")
    args = parser.parse_args()
    if args.fleet:
        collect_fleet(args.work, args.cache, args.groups)
    else:
        collect(args.work, args.cache, args.groups, new_only=args.new_only)
    if args.passive_seeds:
        passive_seeds(args.cache, args.passive_seeds)
