#!/usr/bin/env python3
"""Settled clock windows at typical: FREQ and DUTY with per-period evidence.

    window.py decks   GROUP DIR     write the decks and request.json
    klt sim DIR/request.json -o DIR/out --report-out DIR/report.json --wait-for-capacity 600
    window.py collect GROUP DIR RECORD_DIR --report DIR/report.json
    window.py collect archive DIR RECORD_DIR --report DIR/report.json --units fn200,...
    window.py grade   RECORD_DIR NAME --orbit orbit.json --orbit orbit-s.json UNIT...

GROUP is ``h`` (crystal H) or ``ns`` (crystals N and S), one fleet job each, or
``repeat400``: the T/400 H and S decks of job ``klt-sim-7533f947896b``, which
need ``--netlist`` with the netlist of that job (before #40). Every unit is the circuit of ``run.py``'s ``freq`` runs: a real-Q start-up from
enable that keeps its end at the solver's own time points. ``archive`` reads
freq units out of an earlier ``run.py`` job.

``collect`` writes ``window-UNIT.json`` and ``periods-UNIT.csv`` (one row per
clock period). ``grade`` reads the halved-step pair of each crystal named by
``UNIT...``, all on one netlist, against the independent orbit and writes
``NAME.json``.

**Step correction.** A trapezoidal step ``h`` turns a sinusoid of angular
frequency ``w`` by ``2*atan(w*h/2)``, not ``w*h``. The solver takes uneven
steps, so the shift is summed over the steps actually taken inside the counted
window, not assumed to be that of the maximum step everywhere.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from bisect import bisect_left, bisect_right
from itertools import pairwise
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import periodic  # noqa: E402
import run  # noqa: E402

from harness import fixtures, measure, verdicts  # noqa: E402
from harness import orbit as hb  # noqa: E402
from harness.pdk import find_pdk  # noqa: E402

#: Stop time per crystal, s. Record 2026-12-30-04 has N, H and S within 1 % of
#: the orbit by 0.75, 1.67 and 0.28 ms; each window is checked again here.
STOP = {"n": 1.2e-3, "h": 2.0e-3, "s": 1.0e-3}
#: Halved-step pair of the clock, T/div.
DIVS = (200, 400)
GROUPS = {"h": ("h",), "ns": ("n", "s"), "repeat400": ()}


def units(group: str) -> dict[str, tuple]:
    """``{unit id: run.TRANSIENTS-style spec}``."""
    if group == "repeat400":  # same ids and stop times, hence the same deck bytes
        return {uid: run.TRANSIENTS[uid] for uid in ("fh400", "fs400")}
    return {f"w{x}{div}": (x.upper(), None, div, STOP[x], "freq")
            for x in GROUPS[group] for div in DIVS}


def write_decks(group: str, directory: Path) -> None:
    pdk = find_pdk()
    netlist = run.NETLIST.read_bytes()
    # N and S finish inside the default profile's hour; H at T/400 does not.
    batch, timeout = (({"job_timeout_s": 3500}, 3400) if group == "ns"
                      else (run.SIMLONG_BATCH, 7000))
    decks = {uid: (run.tran_deck(pdk, uid, spec), ["out.raw"], timeout)
             for uid, spec in units(group).items()}
    hashes = run.write_request(directory, decks, max_workers=16, batch=batch)
    run.write_inputs(directory, f"window-{group}", netlist, hashes)


VDD = 1.8
#: Spec section 4: halved-step frequency agreement, and "settled".
PAIR_PPM, SETTLED_BAND = 10.0, 0.01
#: Spec FREQ row, ppm of the marked frequency.
FREQ_LIMIT_PPM = 100.0
COLUMNS = ("period", "rise_s", "fall_s", "next_rise_s", "rise_err_s", "fall_err_s",
           "next_rise_err_s", "duty", "duty_lo", "duty_hi", "vpp_v", "irms_a")


def step_shift_ppm(t: list[float], t0: float, t1: float, f: float) -> float:
    """Frequency shift, ppm, that trapezoidal integration gives a sinusoid at
    ``f`` over the solver steps covering ``[t0, t1]``."""
    a, b = bisect_right(t, t0) - 1, bisect_left(t, t1)
    w = 2.0 * math.pi * f
    steps = [y - x for x, y in pairwise(t[a:b + 1])]
    turned = math.fsum(2.0 * math.atan(w * h / 2.0) - w * h for h in steps)
    return turned / (w * math.fsum(steps)) * 1e6


def duty_bounds(a, fall, b, ea, ef, eb) -> tuple[float, float]:
    """Duty of one period with each of its three crossings moved against it."""
    high, period = fall - a, b - a
    return (high - ea - ef) / (period + ea + eb), (high + ea + ef) / (period - ea - eb)


def period_rows(t, im, vd, clk, periods: int = periodic.FREQ_PERIODS) -> list[dict]:
    """One row per clock period of the last ``periods`` whole ones."""
    rises, falls = measure.clock_edges(t, clk, VDD)
    used = rises[-periods - 1:]
    pulses = run.clock_pulses(used, falls)
    if len(used) != periods + 1 or len(pulses) != periods:
        raise ValueError(f"no {periods} whole clock periods with one fall each")
    rows = []
    for k, (a, fall, b) in enumerate(pulses):
        ea, ef, eb = (measure.crossing_bound(t, x) for x in (a, fall, b))
        lo, hi = duty_bounds(a, fall, b, ea, ef, eb)
        _, volts = hb.window(t, vd, a, b)
        rows.append({
            "period": k, "rise_s": a, "fall_s": fall, "next_rise_s": b,
            "rise_err_s": ea, "fall_err_s": ef, "next_rise_err_s": eb,
            "duty": (fall - a) / (b - a), "duty_lo": lo, "duty_hi": hi,
            "vpp_v": max(volts) - min(volts), "irms_a": measure.rms_between(t, im, a, b),
        })
    return rows


def duty_violations(rows: list[dict]) -> list[dict]:
    """Periods whose own duty interval lies wholly outside the limits."""
    return [{"period": r["period"], "duty_bounds": [r["duty_lo"], r["duty_hi"]]}
            for r in rows
            if verdicts.grade_interval([r["duty_lo"], r["duty_hi"]],
                                       floor=periodic.DUTY_LIMITS[0],
                                       ceiling=periodic.DUTY_LIMITS[1]) == "fail"]


def reading(w: dict, name: str, div: int) -> tuple[dict, list[dict]]:
    """FREQ, DUTY and amplitude figures of one unit, and its period rows."""
    t, im, vd, clk = w["time"], w["im"], w["vd"], w["clock"]
    base = periodic.freq_reading(t, im, clk, VDD, div)
    if not base["complete"]:
        raise ValueError("fewer than 256 whole periods up to the end of the record")
    rows = period_rows(t, im, vd, clk)
    first, last = rows[0]["rise_s"], rows[-1]["next_rise_s"]
    span = last - first
    f_raw = len(rows) / span
    f_mark = fixtures.FIXTURES[name].f_mark
    ppm = lambda f: (f / f_mark - 1.0) * 1e6  # noqa: E731
    shift = step_shift_ppm(t, first, last, f_raw)
    u = (rows[0]["rise_err_s"] + rows[-1]["next_rise_err_s"]) / span * 1e6
    half = len(rows) // 2
    mean = {key: [math.fsum(r[key] for r in part) / half
                  for part in (rows[:half], rows[half:])] for key in ("vpp_v", "irms_a")}
    low = min(rows, key=lambda r: r["duty_lo"])
    high = max(rows, key=lambda r: r["duty_hi"])
    out = {key: base[key] for key in (
        "periods", "one_per_cycle", "toggles_once_per_period", "window_one_per_cycle",
        "xtal_cycles", "saved_window_s", "clk_min_v", "clk_max_v",
        "high_level_min_v", "low_level_max_v", "half_difference_ppm")}
    out.update({
        "crystal": name, "max_step_periods": f"T/{div}",
        "window_s": [first, last], "solver_points_in_window":
            bisect_right(t, last) - bisect_left(t, first),
        "max_step_s": max(b - a for a, b in pairwise(t)),
        "f_raw_hz": f_raw, "raw_error_ppm": ppm(f_raw),
        "step_shift_ppm": shift, "nominal_step_shift_ppm": periodic.trap_shift_ppm(div),
        "f_corrected_hz": f_raw / (1.0 + shift * 1e-6),
        "corrected_error_ppm": ppm(f_raw / (1.0 + shift * 1e-6)),
        "nominal_corrected_error_ppm": ppm(f_raw / (1.0 + periodic.trap_shift_ppm(div) * 1e-6)),
        "crossing_uncertainty_ppm": u,
        "duty_measured": [min(r["duty"] for r in rows), max(r["duty"] for r in rows)],
        "duty_bounds": [low["duty_lo"], high["duty_hi"]],
        "duty_limiting_periods": [low["period"], high["period"]],
        "duty_violations": duty_violations(rows),
        "vpp_v": [min(r["vpp_v"] for r in rows), max(r["vpp_v"] for r in rows)],
        "irms_a": [min(r["irms_a"] for r in rows), max(r["irms_a"] for r in rows)],
        "half_window_change_rel": {k: v[1] / v[0] - 1.0 for k, v in mean.items()},
    })
    return out, rows


def collect(uid: str, unit: Path, spec: tuple, record: Path, info: dict, *,
            digest: str | None = None) -> None:
    name, _, div, tstop, _ = spec
    raw = unit / "out.raw"
    w = run.read_raw(raw, expected_sha256=digest)
    problem = verdicts.record_problem(
        w["time"], [w[k] for k in ("vd", "im", "clock", "charge")], tstop)
    if not problem and max(b - a for a, b in pairwise(w["time"])) > run.PERIOD / div * 1.000001:
        problem = f"samples farther apart than T/{div}"
    if problem:
        raise ValueError(f"{uid}: {problem}")
    out, rows = reading(w, name, div)
    out.update(unit=uid, stop_s=tstop, provenance=info,
               waveform_sha256=digest or hashlib.sha256(raw.read_bytes()).hexdigest())
    run.dump(record / f"window-{uid}.json", out)
    with (record / f"periods-{uid}.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def check_waveforms(report: Path, verified: dict, ids) -> dict[str, str]:
    """Refuse a rawfile that is not the one the simulator report names.
    Returns the validated digest of each unit."""
    reported = {u["id"]: (u.get("output_sha256") or {}).get("out.raw")
                for u in json.loads(report.read_text())["units"]}
    digests = {}
    for uid in ids:
        if uid not in verified:
            raise ValueError(f"no verified output for unit {uid}")
        digest = hashlib.sha256((verified[uid] / "out.raw").read_bytes()).hexdigest()
        if digest != reported.get(uid):
            raise ValueError(f"{uid}: out.raw is {digest}, the report has {reported.get(uid)}")
        digests[uid] = digest
    return digests


def archived_spec(directory: Path, uid: str) -> tuple:
    """``run.TRANSIENTS``-style spec of an archived freq unit, its stop time
    read from the deck that was simulated (``run.py`` has since changed some)."""
    name, esr, div, _, kind = run.TRANSIENTS.get(
        uid, (uid[1].upper(), None, int(uid[2:]), None, "freq"))
    if kind != "freq":
        raise ValueError(f"{uid} is not a freq unit")
    tran = next(line for line in (directory / f"{uid}.spice").read_text().splitlines()
                if line.startswith("tran "))
    return name, esr, div, float(tran.split()[2]), kind


def amplitude_distance(extrema: list[float], reference: list[float]) -> float:
    """Farthest any period can be from any value in the orbit interval."""
    return max(abs(extrema[1] / reference[0] - 1.0), abs(extrema[0] / reference[1] - 1.0))


def grade_crystal(coarse: dict, fine: dict, orbit: dict) -> dict:
    """Verdicts of one crystal from its halved-step pair and the orbit
    ``interval`` of the same netlist."""
    if coarse["crystal"] != fine["crystal"]:
        raise ValueError("the pair is of two crystals")
    name = fine["crystal"]
    pair = (coarse, fine)
    distance = {u["unit"]: {key: amplitude_distance(u[key], orbit[key])
                            for key in ("irms_a", "vpp_v")} for u in pair}
    checks = {
        "settled": all(d <= SETTLED_BAND for unit in distance.values() for d in unit.values()),
        "clock": all(u["periods"] == periodic.FREQ_PERIODS and u["one_per_cycle"]
                     and u["toggles_once_per_period"] and u["window_one_per_cycle"]
                     for u in pair),
    }
    lo_c, hi_c, lo_f, hi_f = (
        u["corrected_error_ppm"] + s * u["crossing_uncertainty_ppm"]
        for u in pair for s in (-1, 1))
    repeat = [lo_f - hi_c, hi_f - lo_c]
    nominal = [fine["nominal_corrected_error_ppm"] - coarse["nominal_corrected_error_ppm"]
               + s * (fine["crossing_uncertainty_ppm"] + coarse["crossing_uncertainty_ppm"])
               for s in (-1, 1)]
    ref = orbit["frequency_error_ppm"]
    against = [lo_f - ref[1], hi_f - ref[0]]
    checks["repeat"] = max(map(abs, repeat)) <= PAIR_PPM
    checks["orbit"] = max(map(abs, against)) <= PAIR_PPM
    # The settled value: fine clock and orbit together, widened by the repeat.
    widen = max(map(abs, repeat))
    settled = [min(lo_f, ref[0]) - widen, max(hi_f, ref[1]) + widen]
    valid = all(checks.values())
    out = {
        "crystal": name, "units": [u["unit"] for u in pair], "checks": checks,
        "amplitude_distance_rel": distance,
        "repeat_fine_minus_coarse_ppm": repeat,
        "repeat_with_nominal_step_correction_ppm": nominal,
        "fine_minus_orbit_ppm": against,
        "orbit_error_ppm": ref,
        "settled_frequency_error_ppm": settled,
        "frequency": verdicts.grade_interval(
            settled, floor=-FREQ_LIMIT_PPM, ceiling=FREQ_LIMIT_PPM)
        if valid else "incomplete",
    }
    if name != "S":  # spec section 2: S is used for FREQ only
        step = [abs(fine["duty_bounds"][i] - coarse["duty_bounds"][i]) for i in (0, 1)]
        bounds = [min(u["duty_bounds"][0] for u in pair) - step[0],
                  max(u["duty_bounds"][1] for u in pair) + step[1]]
        usable = all(checks[k] for k in ("settled", "clock"))
        out["duty_bounds"] = bounds
        # "Every settled cycle": the envelope of all periods cannot tell one
        # definitely failing cycle from one uncertain one.
        failing = [{"unit": u["unit"], **v} for u in pair for v in u["duty_violations"]]
        out["duty_failing_periods"] = failing
        out["duty"] = "incomplete" if not usable else "fail" if failing else (
            verdicts.grade_interval(bounds, floor=periodic.DUTY_LIMITS[0],
                                    ceiling=periodic.DUTY_LIMITS[1]))
    return out


def grade(record: Path, name: str, unit_names: list[str], orbit_paths: list[Path]) -> dict:
    units = [json.loads((record / f"window-{u}.json").read_text()) for u in unit_names]
    netlists = {u["provenance"]["netlist_sha256"] for u in units}
    orbits, sources = {}, {}
    for path in orbit_paths:
        data = json.loads(path.read_text())
        netlists.add(data["provenance"]["netlist_sha256"])
        for crystal, entry in data["crystals"].items():
            if not entry["pair"]["agrees"]:
                raise ValueError(f"{path}: {crystal} orbit steps disagree")
            orbits[crystal] = entry["interval"]
            source = path.resolve()
            if source.is_relative_to(run.REPO):
                source = source.relative_to(run.REPO)
            sources[crystal] = {"file": source.as_posix(),
                                "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    if len(netlists) != 1:
        raise ValueError(f"mixed netlists: {sorted(netlists)}")
    crystals = {}
    for crystal in ("N", "H", "S"):
        mine = sorted((u for u in units if u["crystal"] == crystal),
                      key=lambda u: int(u["max_step_periods"][2:]))
        if not mine:
            continue
        steps = [int(u["max_step_periods"][2:]) for u in mine]
        if len(mine) != 2 or steps[1] != 2 * steps[0]:
            crystals[crystal] = {"units": [u["unit"] for u in mine],
                                 "frequency": "incomplete", "missing": "halved-step pair"}
            continue
        crystals[crystal] = grade_crystal(*mine, orbits[crystal])
    result = {"netlist_sha256": netlists.pop(), "orbit": sources, "crystals": crystals}
    run.dump(record / f"{name}.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    decks = actions.add_parser("decks")
    decks.add_argument("group", choices=tuple(GROUPS))
    decks.add_argument("directory", type=Path)
    decks.add_argument("--netlist", type=Path)
    col = actions.add_parser("collect")
    col.add_argument("group", choices=(*GROUPS, "archive"))
    col.add_argument("directory", type=Path)
    col.add_argument("record", type=Path)
    col.add_argument("--report", type=Path)
    col.add_argument("--units", help="archive only: freq units of the job")
    gr = actions.add_parser("grade")
    gr.add_argument("record", type=Path)
    gr.add_argument("name")
    gr.add_argument("units", nargs="+")
    gr.add_argument("--orbit", type=Path, action="append", required=True)
    args = parser.parse_args()
    if args.action == "decks":
        if args.netlist:
            run.NETLIST = args.netlist.resolve()
        write_decks(args.group, args.directory)
    elif args.action == "collect":
        manifest = json.loads((args.directory / "inputs.json").read_text())
        if args.group == "archive":
            campaign, ids = manifest["campaign"], manifest["deck_sha256"]
            specs = {u: archived_spec(args.directory, u) for u in args.units.split(",")}
        else:
            campaign, specs = f"window-{args.group}", units(args.group)
            ids = specs
        info, verified = run.campaign_inputs(
            args.directory, campaign, ids, ("out.raw",), args.report)
        # Every waveform is checked before any evidence is written.
        digests = check_waveforms(
            args.report or args.directory / "report.json", verified, specs)
        args.record.mkdir(parents=True, exist_ok=True)
        for uid, spec in specs.items():
            collect(uid, verified[uid], spec, args.record, info, digest=digests[uid])
    else:
        result = grade(args.record, args.name, args.units, args.orbit)
        for crystal, entry in result["crystals"].items():
            print(crystal, "FREQ", entry["frequency"], "DUTY", entry.get("duty", "-"),
                  entry.get("checks", entry.get("missing")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
