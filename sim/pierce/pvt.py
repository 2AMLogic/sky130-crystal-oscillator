#!/usr/bin/env python3
"""Spec run 2: large-signal PVT start-up and standby campaign.

    pvt.py decks   start|standby|scan DIR          one klt request per batch job
    pvt.py decks   orbit DIR --scan SCANDIR        paired-step orbits about the scan
    klt sim DIR/JOB/request.json -o DIR/JOB/out --report-out DIR/JOB/report.json \\
        --backend batch --wait-for-capacity 600     (each JOB)
    pvt.py collect start|standby|orbit DIR WORK    reduce each unit to WORK/*.json
    pvt.py record  WORK RECORD_DIR                 verdicts and coverage

A start-up unit returns two things from one real-Q transient: the whole trace
linearized at ``EXPORT`` samples per period (envelope, START) and its last
periods at the solver's own time points (``CLK_OUT``: FREQ, DUTY / LEVEL).
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import os
import re
import tempfile
import sys
from bisect import bisect_left, bisect_right
from concurrent.futures import ProcessPoolExecutor
from itertools import pairwise
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import margin
import periodic
import run
import window
from harness import measure, orbit, passives, verdicts
from harness.pdk import find_pdk

#: The run 1 record that selects the off-typical cases.
AC_RECORD = HERE / "records" / "2026-12-30-06"
EXPORT = 20
RMS_BIAS = math.sqrt((2.0 + math.cos(2.0 * math.pi / EXPORT)) / 3.0)
#: Periods (at T/div points each) of the solver-point tail that is kept.
TAIL_PERIODS = 420
OFF_PADS = ((1, 1), (1, 3), (3, 1), (3, 3))
RATED = {"N": 10, "H": 12, "S": 8}
#: Maximum step T/div of the base start-up run.
DIV = {"N": 200, "H": 100, "S": 200}
STANDBY_DIV = 50
#: Fixture of the standby runs (see the record): shortest ring-down, t_q 3.0 ms.
STANDBY_CRYSTAL = "H"
#: EN-low limit of CLK_OUT and of each pin, as a fraction of VDD (spec section 5).
LOW = 0.1
UNIT_TIMEOUT = 3400
JOB_TIMEOUT = 3500
#: Orbit current scan, as multiples of the typical amplitude scaled by f.
SCAN = (0.55, 0.75, 0.95, 1.15, 1.4, 1.7)
I_TYPICAL = {"N": 0.92e-3, "H": 1.13e-3, "S": 0.91e-3}
#: Orbit grid about the scanned root.
AROUND = (0.98, 1.0, 1.02)


# -- conditions ----------------------------------------------------------------

def condition(crystal, f_mhz=24, cl_pf=None, process="tt", res="nom", cap="nom",
              temp_c=25, vdd=1.8, pad_xin=2, pad_xout=2) -> dict:
    return {"crystal": crystal, "f_mhz": int(f_mhz), "cl_pf": int(cl_pf or RATED[crystal]),
            "process": process, "res": res, "cap": cap, "temp_c": int(temp_c),
            "vdd": float(vdd), "pad_xin": int(pad_xin), "pad_xout": int(pad_xout)}


def key(c: dict) -> str:
    """Every condition field, so reuse needs all of them to match."""
    return (f"{c['crystal']}_f{c['f_mhz']}_cl{c['cl_pf']}_{c['process']}_r{c['res']}_"
            f"c{c['cap']}_t{c['temp_c']}_v{round(c['vdd'] * 100)}_p{c['pad_xin']}{c['pad_xout']}")


def pvt() -> list[tuple[str, int, float]]:
    return [(p, t, v) for p in margin.PROCESSES for t in margin.TEMPS for v in margin.VDDS]


def nominal_cases(crystals=("N", "H", "S")) -> list[dict]:
    return [condition(x, process=p, temp_c=t, vdd=v) for x in crystals for p, t, v in pvt()]


def selected_cases(summary: dict) -> list[dict]:
    """``least_margin`` and ``slowest_growth`` of each N/H x 16/32 x 8/12 group,
    each at the four off-nominal pad pairs."""
    out: dict[str, dict] = {}
    for g in summary["margin"]["groups"]:
        if g["f_mhz"] not in (16, 32) or g["cl_pf"] not in (8, 12):
            continue
        for reason in ("least_margin", "slowest_growth"):
            r = g[reason]
            for p1, p2 in OFF_PADS:
                c = condition(g["crystal"], g["f_mhz"], g["cl_pf"], r["process"], r["res"],
                              r["cap"], r["temp_c"], r["vdd"], p1, p2)
                out[key(c)] = c
    return list(out.values())


def passive_rows() -> list[dict]:
    text = gzip.decompress((AC_RECORD / "passive-below-typical.csv.gz").read_bytes()).decode()
    return [condition(*(r[k] for k in margin.CONDITION_KEYS))
            for r in csv.DictReader(io.StringIO(text))]


def startup_cases() -> list[dict]:
    summary = json.loads((AC_RECORD / "summary.json").read_text())
    cases = {key(c): c for c in [*nominal_cases(), *selected_cases(summary)]}
    return list(cases.values())


def required_cases() -> tuple[dict, dict]:
    """All distinct start-up obligations, and the required passive subset."""
    passive = {key(c): c for c in passive_rows()}
    return {**{key(c): c for c in startup_cases()}, **passive}, passive


def growth_rates() -> dict[str, float]:
    """``sigma`` of run 1 for every condition, 1/s."""
    text = gzip.decompress((AC_RECORD / "margin.csv.gz").read_bytes()).decode()
    return {key(condition(*(r[k] for k in margin.CONDITION_KEYS))): float(r["sigma_per_s"])
            for r in csv.DictReader(io.StringIO(text))}


def stop_time(c: dict, sigma: dict[str, float]) -> float:
    """Record length, s: the typical settled time of the crystal (record
    2026-12-30-06) scaled by the run 1 growth rate, with slack. A record that
    proves too short grades ``incomplete``; it cannot grade ``pass``."""
    x = "N" if c["crystal"] == "S" else c["crystal"]
    ref = key(condition(x))
    own = key({**c, "crystal": x, "cl_pf": RATED[x] if c["crystal"] == "S" else c["cl_pf"]})
    ratio = sigma[ref] / sigma[own]
    floor, settled, slack = {"N": (1.1e-3, 0.70e-3, 1.5), "H": (1.7e-3, 1.21e-3, 1.4),
                             "S": (0.7e-3, 0.28e-3, 2.0)}[c["crystal"]]
    return round(min(6e-3, max(floor, settled * slack * ratio)), 6)


def t_q(fixture) -> float:
    return 7 * 2 * fixture.l_m / fixture.r_m


def xtal(c: dict):
    return margin.fixture(c["crystal"], c["f_mhz"], c["cl_pf"])


# -- decks -----------------------------------------------------------------------

def circuit(pdk, title: str, c: dict, netlist: str) -> list[str]:
    return [
        *run.head(title, pdk, passives.section_name(c["process"], c["res"], c["cap"]),
                  c["temp_c"], c["vdd"], "01v8", netlist=netlist),
        "X1 vdd 0 xin xout en clk pierce_osc",
        f"Ce1 xin 0 {margin.pin_capacitance(c['cl_pf'], c['pad_xin'])!r}",
        f"Ce2 xout 0 {margin.pin_capacitance(c['cl_pf'], c['pad_xout'])!r}",
    ]


def slice_lines(name: str, first: str, last: str, *, save_en=False) -> list[str]:
    """Write solver points ``first..last`` (index expressions) to ``name``."""
    return [
        "setplot tran1", f"let ka = {first}", f"let kb = {last}", "setplot new",
        "let time = tran1.time[tran1.ka, tran1.kb]", "setscale time",
        "let vd = tran1.vd[tran1.ka, tran1.kb]", "let im = tran1.im[tran1.ka, tran1.kb]",
        "let clock = tran1.clock[tran1.ka, tran1.kb]",
        "let vin = tran1.vin[tran1.ka, tran1.kb]", "let vout = tran1.vout[tran1.ka, tran1.kb]",
        "let charge = tran1.charge[tran1.ka, tran1.kb]",
        *(["let en_pin = tran1.en_pin[tran1.ka, tran1.kb]"] if save_en else []),
        f"write {name} vd im clock vin vout charge" + (" en_pin" if save_en else ""),
    ]


VECTORS = ["let vd = v(xin)-v(xout)", "let im = i(l.xx.lm)", "let clock = v(clk)",
           "let vin = v(xin)", "let vout = v(xout)", "let charge = v(qsupply)"]
SAVE = ".save v(xin) v(xout) i(l.xx.lm) v(clk) v(qsupply)"


def start_deck(pdk, c: dict, div: int, stop: float, netlist: str, esr: float | None = None,
               *, save_solver: bool = False) -> str:
    fixture = xtal(c)
    if esr:
        fixture = fixture.with_esr(esr)
    period = 1.0 / (c["f_mhz"] * 1e6)
    return "\n".join([
        *circuit(pdk, "run 2 start-up", c, netlist),
        f"Ven en 0 pwl(0 0 10n {c['vdd']})",
        *run.seeded_crystal(fixture),
        "Xx xin xout xtal",
        *verdicts.charge_integrator_lines("Vdd"),
        ".options method=trap", SAVE,
        ".control",
        f"tran {period / EXPORT!r} {stop!r} 0 {period / div!r}",
        *VECTORS,
        *(["write solver.raw vd im clock"] if save_solver else []),
        *slice_lines("tail.raw", f"length(time) - {TAIL_PERIODS * div}", "length(time) - 1"),
        "setplot tran1",
        "linearize vd im clock charge",
        "write out.raw vd im clock charge",
        ".endc", ".end", "",
    ])


def standby_times(c: dict, sigma: dict[str, float]) -> tuple[float, float]:
    """``(EN falling edge, stop)``."""
    t_off = stop_time(c, sigma)
    return t_off, t_off + t_q(xtal(c)) + 110e-6


#: run name: (pin the 10 uA goes into, netlist line removed, extra deck lines)
STANDBY_RUNS = {"quiet": (None, None, ()), "xin": ("xin", None, ()), "xout": ("xout", None, ())}
#: Must-fail standby runs at typical.
STANDBY_CONTROLS = {
    "ctl-clkhigh": (None, None, ("Vhold clk 0 1.8",)),
    "ctl-enabled": (None, None, ()),
    "ctl-noclamp-xin": ("xin", "XMCLIN ", ()),
    "ctl-noclamp-xout": ("xout", "XMCLOUT ", ()),
}


def standby_cases() -> dict[str, dict]:
    return {f"{name}_{key(c)}": c for c in nominal_cases((STANDBY_CRYSTAL,))
            for name in STANDBY_RUNS}


def standby_deck(pdk, c: dict, times: tuple[float, float], netlist: str, pin=None,
                 removed=None, extra=(), *, stuck_enabled=False) -> str:
    t_off, stop = times
    fixture = xtal(c)
    period = 1.0 / (c["f_mhz"] * 1e6)
    quiet_from = t_off + t_q(fixture)
    if removed:
        kept = [x for x in netlist.splitlines() if not x.startswith(removed)]
        if len(kept) != len(netlist.splitlines()) - 1:
            raise ValueError(f"netlist has no single {removed!r} line")
        netlist = "\n".join(kept) + "\n"
    vdd = c["vdd"]
    en = f"Ven en 0 pwl(0 0 10n {vdd} {t_off!r} {vdd} {t_off + 10e-9!r} 0)"
    if stuck_enabled:
        # Break the enable connection inside X1. The internal gate rises normally
        # from the disabled operating point and stays asserted after the pin falls.
        header = ".subckt pierce_osc VDD VSS XIN XOUT EN CLK_OUT"
        if netlist.splitlines().count(header) != 1:
            raise ValueError("cannot locate the oscillator enable pin")
        netlist = netlist.replace(header, header.replace(" EN ", " EN_PIN ") +
                                  f"\nVstuck EN VSS pwl(0 0 10n {vdd})")
    source = ([f"Idist 0 {pin} pulse(0 10u {quiet_from - 10e-6!r} 10n 10n 1 2)"] if pin else [])
    index = "floor(mean(time lt {!r}) * length(time))"
    return "\n".join([
        *circuit(pdk, "run 2 standby", c, netlist),
        en, *source, *extra,
        *run.seeded_crystal(fixture),
        "Xx xin xout xtal",
        *verdicts.charge_integrator_lines("Vdd"),
        ".options method=trap", SAVE + (" v(en)" if stuck_enabled else ""),
        ".control",
        f"tran {period / EXPORT!r} {stop!r} 0 {period / STANDBY_DIV!r}",
        *VECTORS,
        *(["let en_pin = v(en)"] if stuck_enabled else []),
        *slice_lines("fall.raw", index.format(t_off - 12e-6), ("length(time) - 1" if stuck_enabled else index.format(t_off + 111e-6)),
                     save_en=stuck_enabled),
        *([] if stuck_enabled else slice_lines("window.raw", index.format(quiet_from - 1e-6),
                                              "length(tran1.time) - 1")),
        ".endc", ".end", "",
    ])


def forced_deck(pdk, c: dict, current: float, div: int, netlist: str) -> str:
    fixture = xtal(c)
    f = c["f_mhz"] * 1e6
    period, cycles, window = 1.0 / f, periodic.CYCLES, periodic.WINDOW
    return "\n".join([
        *circuit(pdk, "run 2 forced orbit", c, netlist),
        f"Ven en 0 pwl(0 0 10n {c['vdd']})",
        f"C0 xin xout {fixture.c_0!r}",
        f"Im xin xout sin(0 {current!r} {f!r})",
        *verdicts.charge_integrator_lines("Vdd"),
        ".options method=trap",
        ".save v(xin) v(xout) v(clk) v(qsupply)",
        ".control",
        f"tran {period / div!r} {cycles * period!r} {(cycles - 2 * window - 8) * period!r} "
        f"{period / div!r}",
        "let vd = v(xin)-v(xout)", "let clock = v(clk)", "let charge = v(qsupply)",
        "write out.raw vd clock charge",
        ".endc", ".end", "",
    ])


def write_jobs(directory: Path, kind: str, units: dict[str, tuple[str, list[str], dict]],
               per_job: int, netlist: bytes) -> None:
    """``units`` is ``{id: (deck, outputs, meta)}``, longest first in each job."""
    ids = list(units)
    jobs = math.ceil(len(ids) / per_job)
    for j in range(jobs):
        mine = ids[j::jobs]
        where = directory / f"{kind}-{j:02d}"
        request = {u: (units[u][0], units[u][1], UNIT_TIMEOUT) for u in mine}
        hashes = run.write_request(where, request, max_workers=16,
                                   batch={"job_timeout_s": JOB_TIMEOUT})
        run.write_inputs(where, kind, netlist, hashes)
        run.dump(where / "meta.json", {u: {**units[u][2], "deck_sha256": hashes[u]} for u in mine})


def slowest(sigma: dict[str, float], crystal: str) -> dict:
    """The nominal-pad PVT corner with the smallest run 1 growth rate."""
    x = "N" if crystal == "S" else crystal
    p, t, v = min(pvt(), key=lambda q: sigma[key(condition(x, process=q[0], temp_c=q[1],
                                                           vdd=q[2]))])
    return condition(crystal, process=p, temp_c=t, vdd=v)


def start_units(pdk, sigma, netlist: str) -> dict:
    units = {}

    def add(uid, c, div, stop, esr=None, **meta):
        units[uid] = (start_deck(pdk, c, div, stop, netlist, esr), ["out.raw", "tail.raw"],
                      {"condition": c, "div": div, "stop_s": stop, "esr_ohm": esr, **meta})

    for c in startup_cases():
        add(key(c), c, DIV[c["crystal"]], stop_time(c, sigma))
    for x in ("N", "H", "S"):
        for c in (condition(x), slowest(sigma, x)):
            add(f"half_{key(c)}", c, 2 * DIV[x], stop_time(c, sigma))
    for x in ("N", "H"):
        add(f"fail_{x}", condition(x), 200, 0.4e-3, run.ESR_CONTROL[x])
    return units


def standby_units(pdk, sigma, netlist: str) -> dict:
    units = {}

    def add(uid, c, run_name, spec):
        pin, removed, extra = spec
        times = standby_times(c, sigma)
        stuck = run_name == "ctl-enabled"
        if stuck:  # This control challenges the 10–110 µs clock check.
            times = times[0], times[0] + 111e-6
        units[uid] = (standby_deck(pdk, c, times, netlist, pin, removed, extra,
                                   stuck_enabled=stuck),
                      ["fall.raw"] if stuck else ["fall.raw", "window.raw"],
                      {"condition": c, "run": run_name, "pin": pin, "t_off_s": times[0],
                       "stop_s": times[1], "div": STANDBY_DIV})

    for uid, c in standby_cases().items():
        name = uid.split("_", 1)[0]
        add(uid, c, name, STANDBY_RUNS[name])
    c = condition(STANDBY_CRYSTAL)
    for name, spec in STANDBY_CONTROLS.items():
        add(name, c, name, spec)
    return units


def orbit_cases() -> list[dict]:
    # S also needs an independent settled reference for its FREQ window.
    return startup_cases()


def scan_units(pdk, netlist: str) -> dict:
    units = {}
    for c in orbit_cases():
        for i, factor in enumerate(SCAN):
            current = factor * I_TYPICAL[c["crystal"]] * c["f_mhz"] / 24
            units[f"{key(c)}_s{i}"] = (forced_deck(pdk, c, current, 200, netlist), ["out.raw"],
                                       {"condition": c, "current_a": current, "div": 200})
    return units


def orbit_units(pdk, netlist: str, scan: dict[str, dict]) -> dict:
    """``scan`` is ``{case key: scanned units}``; a case with no root is left out."""
    units = {}
    for c in orbit_cases():
        rows = [u for u in scan.get(key(c), []) if "error" not in u]
        try:
            root = periodic.solve(c["crystal"], rows, xtal(c))["current_a"]
        except (ValueError, IndexError, KeyError):
            print(f"no scan root: {key(c)}", file=sys.stderr)
            continue
        grid = [root * factor for factor in AROUND]
        for i, current in enumerate(grid):
            for div in periodic.DIVS:
                units[f"{key(c)}_i{i}_t{div}"] = (
                    forced_deck(pdk, c, current, div, netlist), ["out.raw"],
                    {"condition": c, "grid_a": grid, "current_a": current, "div": div})
    return units


def write_decks(kind: str, directory: Path, scan: Path | None, selection: Path | None = None) -> None:
    pdk, source = find_pdk(), run.NETLIST.read_bytes()
    summary = json.loads((AC_RECORD / "summary.json").read_text())
    if hashlib.sha256(source).hexdigest() != summary["margin"]["provenance"]["netlist_sha256"]:
        raise ValueError("the netlist is not the one the AC record selected the cases on")
    netlist, sigma = source.decode(), growth_rates()
    if kind == "start":
        write_jobs(directory, kind, start_units(pdk, sigma, netlist), 16, source)
    elif kind == "standby":
        write_jobs(directory, kind, standby_units(pdk, sigma, netlist), 16, source)
    elif kind == "scan":
        write_jobs(directory, kind, scan_units(pdk, netlist), 96, source)
    else:
        found: dict[str, list] = {}
        for row in load_units(scan, selection).values():
            if row["kind"] != "scan":
                raise ValueError(f"{row['uid']}: expected a scan reduction")
            found.setdefault(key(row["condition"]), []).append(row)
        write_jobs(directory, kind, orbit_units(pdk, netlist, found), 96, source)


# -- reduce one unit ---------------------------------------------------------------

def native_tail(waves: verdicts.Waveforms, rows: list[dict]) -> dict:
    """Arrival on whole motional cycles at solver points, through the final partial cycle."""
    tail = run.tail_cycles(rows, waves.t, waves.clk, waves.vdd)
    tail["last_cycle_end_s"] = rows[-1]["t_end"] if rows else None
    tail["reaches_end"] = bool(rows and waves.t[-1] - rows[-1]["t_end"] <= rows[-1]["period"] + waves.tmax)
    return tail


def start_unit(unit: Path, meta: dict, read_raw=run.read_raw) -> dict:
    c, stop = meta["condition"], meta["stop_s"]
    w = read_raw(unit / "out.raw")
    t, vdd = w["time"], c["vdd"]
    out: dict = {"record_problem": verdicts.record_problem(
        t, [w[k] for k in ("vd", "im", "clock", "charge")], stop * (1 - 2e-6))}
    if out["record_problem"]:
        return out
    waves = verdicts.Waveforms(t=t, vd=w["vd"], im=w["im"], clk=w["clock"], charge=w["charge"],
                               vdd=vdd, t_end=t[-1], tmax=1 / (c["f_mhz"] * 1e6) / meta["div"])
    rows = verdicts.cycles(waves)
    for row in rows:
        row["irms"] /= RMS_BIAS
    if meta["esr_ohm"]:
        out["decay"] = margin.decay(t, w["im"], w["clock"], vdd, t[-1], vd=w["vd"],
                                    export_step=1 / (c["f_mhz"] * 1e6) / EXPORT)
        return out
    # The quadratic swing estimate on the T/20 export can overshoot the native
    # extrema by more than the 1% arrival band. Retain it for comparison only.
    out["linearized_tail"] = run.tail_cycles(rows, t, w["clock"], vdd)
    # Compact per-cycle envelope: START is graded after the orbit is known.
    out["cycles"] = [[float(f"{r['t_end']:.9g}"), float(f"{r['vpp']:.6g}"),
                      float(f"{r['irms']:.6g}")] for r in rows]
    a = bisect_left(t, t[-1] - 50e-6)
    out["i_supply_tail_a"] = (w["charge"][-1] - w["charge"][a]) / (t[-1] - t[a])

    tail = read_raw(unit / "tail.raw")
    problem = verdicts.record_problem(
        tail["time"], [tail[k] for k in ("vd", "im", "clock")], stop * (1 - 2e-6))
    out["tail_problem"] = problem
    if problem:
        return out
    max_step = 1 / (c["f_mhz"] * 1e6) / meta["div"]
    if any(b - a > max_step * (1 + 1e-6) for a, b in pairwise(tail["time"])):
        out["tail_problem"] = "gap in solver-point clock tail"
        return out
    native = verdicts.Waveforms(tail["time"], tail["vd"], tail["im"], tail["clock"], None,
                                vdd, tail["time"][-1], max_step)
    out["tail_cycles"] = native_tail(native, verdicts.cycles(native))
    out["clock"] = clock_reading(tail, c, meta["div"])
    return out


def clock_reading(tail: dict, c: dict, div: int) -> dict:
    reading = periodic.freq_reading(tail["time"], tail["im"], tail["clock"], c["vdd"], div,
                                    vd=tail.get("vd"), keep_periods=True)
    if reading["complete"]:
        f_mark = c["f_mhz"] * 1e6
        f_raw = reading["f_raw_hz"]
        shift = window.step_shift_ppm(tail["time"], *reading["window_s"], f_raw)
        reading["step_shift_ppm"] = shift
        reading["f_step_corrected_hz"] = f_raw / (1 + shift * 1e-6)
        reading["raw_error_ppm"] = (f_raw / f_mark - 1) * 1e6
        reading["corrected_error_ppm"] = (reading["f_step_corrected_hz"] / f_mark - 1) * 1e6
    return reading


def window_problem(w: dict, signals: tuple, a: float, b: float, max_step: float) -> str | None:
    """Validate the solver samples, including both bracketing steps, before interpolating."""
    t = w["time"]
    problem = verdicts.record_problem(t, [], b)
    if problem:
        return problem
    if t[0] > a or t[-1] < b:
        return "saved samples do not bracket the window"
    first, last = bisect_right(t, a) - 1, bisect_left(t, b)
    if any(t[i] - t[i - 1] > max_step * (1 + 1e-6) for i in range(first + 1, last + 1)):
        return "gap exceeds the deck maximum timestep"
    for name in signals:
        y = w.get(name, ())
        if len(y) != len(t) or not all(math.isfinite(y[i]) for i in range(first, last + 1)):
            return f"missing or non-finite {name} sample"
    return None


def standby_figures(fall: dict, window: dict, meta: dict) -> dict:
    """Measure each standby check only on its own fully sampled interval."""
    c, off = meta["condition"], meta["t_off_s"]
    start = off + t_q(xtal(c))
    end = start + 100e-6
    a, b = off + 10e-6, off + 110e-6
    step = 1 / (c["f_mhz"] * 1e6 * meta["div"])
    problems = {
        "clock": window_problem(fall, ("clock",), a, b, step),
        "pins": window_problem(window, ("vin", "vout"), start, end, step),
        "current": window_problem(window, ("charge",), start, end, step),
        "before_fall": window_problem(fall, ("im", "vd", "charge"), off - 10e-6, off, step),
    }
    figures = {"record_problem": None, "window_s": [start, end],
               "window_problems": {k: v for k, v in problems.items() if v}}
    t = fall["time"]
    if not problems["clock"]:
        figures["clk_10_110us_max_v"] = max(orbit.window(t, fall["clock"], a, b)[1])
    if not problems["pins"]:
        for pin, signal in (("xin_v", "vin"), ("xout_v", "vout")):
            _, values = orbit.window(window["time"], window[signal], start, end)
            figures[pin] = [min(values), max(values)]
    if not problems["current"]:
        first, last = (measure.interpolate(window["time"], window["charge"], x) for x in (start, end))
        figures["i_off_a"] = (last - first) / (end - start)
    if not problems["before_fall"]:
        rows = measure.cycle_rms_windows(t, fall["im"], t_start=off - 10e-6, t_end=off)
        swings = []
        for left, right, _ in rows:
            _, vd = orbit.window(t, fall["vd"], left, right)
            swings.append(max(vd) - min(vd))
        first, last = (measure.interpolate(t, fall["charge"], x) for x in (off - 10e-6, off))
        figures["before_fall"] = {
            "cycles": len(rows),
            "first_cycle_start_s": rows[0][0] if rows else None,
            "last_cycle_end_s": rows[-1][1] if rows else None,
            "longest_period_s": max((right - left for left, right, _ in rows), default=None),
            "irms_a": [min(r[2] for r in rows), max(r[2] for r in rows)] if rows else None,
            "vpp_v": [min(swings), max(swings)] if swings else None,
            "i_supply_a": (last - first) / 10e-6,
        }
    return figures


def grade_standby(figures: dict, vdd: float, pin: str | None) -> dict:
    """Grade the clock and pin windows independently against the SUPPLY / EN limits."""
    grades = {"clock": "incomplete", "pins": "incomplete"}
    if figures.get("record_problem"):
        return grades
    limit = LOW * vdd
    if "clk_10_110us_max_v" in figures:
        grades["clock"] = "pass" if figures["clk_10_110us_max_v"] <= limit else "fail"
    if "xin_v" in figures and "xout_v" in figures:
        pins_ok = all(-limit <= lo and hi <= limit and (pin is not None or hi - lo <= limit)
                      for lo, hi in (figures["xin_v"], figures["xout_v"]))
        grades["pins"] = "pass" if pins_ok else "fail"
    return grades


def enabled_fault_figures(fall: dict, meta: dict) -> dict:
    t, off = fall["time"], meta["t_off_s"]
    a, b = off + 10e-6, off + 110e-6
    step = 1 / (meta["condition"]["f_mhz"] * 1e6 * meta["div"])
    problem = window_problem(fall, ("en_pin", "im", "clock"), off, b, step)
    if problem:
        return {"record_problem": problem,
                "verdict": {"clock": "incomplete"}}
    vdd = meta["condition"]["vdd"]
    _, en = orbit.window(t, fall["en_pin"], a, b)
    tt, clk = orbit.window(t, fall["clock"], a, b)
    _, im = orbit.window(t, fall["im"], a, b)
    clock_rises = measure.clock_edges(tt, clk, vdd)[0]
    crystal_rises = measure.threshold_edges(tt, im, 0.0)[0]
    peak = max(clk)
    return {"record_problem": None, "window_s": [a, b],
            "en_before_fall_v": measure.interpolate(t, fall["en_pin"], off),
            "en_low_window_v": [min(en), max(en)],
            "clock_rises_en_low": len(clock_rises), "motional_rises_en_low": len(crystal_rises),
            "longest_gap_en_low_s": max(y - x for edges in (clock_rises, crystal_rises)
                                        for x, y in pairwise([a, *edges, b])),
            "clk_10_110us_max_v": peak,
            "verdict": {"clock": "fail" if peak > LOW * vdd else "pass"}}


def standby_unit(unit: Path, meta: dict, read_raw=run.read_raw) -> dict:
    fall = read_raw(unit / "fall.raw")
    if meta["run"] == "ctl-enabled":
        return enabled_fault_figures(fall, meta)
    quiet = read_raw(unit / "window.raw")
    figures = standby_figures(fall, quiet, meta)
    return {**figures, "verdict": grade_standby(figures, meta["condition"]["vdd"], meta["pin"])}


def orbit_unit(unit: Path, meta: dict, read_raw=run.read_raw) -> dict:
    c = meta["condition"]
    wave = read_raw(unit / "out.raw")
    return periodic.measure_unit(wave, c["crystal"], meta["current_a"],
                                 c["f_mhz"] * 1e6, fixture=xtal(c), vdd=c["vdd"])


REDUCE = {"start": start_unit, "standby": standby_unit, "scan": orbit_unit, "orbit": orbit_unit}


def waveform_names(kind: str, meta: dict) -> tuple[str, ...]:
    if kind in ("frequency", "clock-control"):
        return ("tail.raw",)
    if kind in ("startup", "passive"):
        return ("out.raw", "tail.raw", "solver.raw")
    if kind == "standby":
        return ("fall.raw",) if meta["run"] == "ctl-enabled" else ("fall.raw", "window.raw")
    if kind == "start" and not meta.get("esr_ohm"):
        return ("out.raw", "tail.raw")
    return ("out.raw",)


def waveform_digest(info: dict, name: str) -> str:
    hashes = info.get("output_sha256")
    digest = hashes.get(name) if isinstance(hashes, dict) else None
    if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError(f"{name}: missing waveform digest in simulator report")
    return digest


def check_report(kind: str, meta: dict, info: dict) -> None:
    if info.get("unit_status") != "pass":
        raise ValueError(f"simulator report unit status: {info.get('unit_status')}")
    if info.get("timed_out") or info.get("exit_code") not in (0, None):
        raise ValueError("simulator report records a timeout or unsuccessful exit")
    for name in waveform_names(kind, meta):
        waveform_digest(info, name)


def reduce_one(job: tuple) -> None:
    kind, uid, unit, meta, info, target = job

    def verified_raw(path):
        return run.read_raw(path, expected_sha256=waveform_digest(info, path.name))

    try:
        check_report(kind, meta, info)
        if unit is None:
            raise ValueError("reported output files unavailable")
        data = REDUCE[kind](unit, meta, verified_raw)
    except (OSError, KeyError, ValueError, IndexError, ZeroDivisionError) as exc:
        data = {"error": f"{type(exc).__name__}: {exc}"}
    data.update(meta, uid=uid, kind=kind, provenance=info, has_output=unit is not None)
    # Concurrent collectors publish only complete reductions. Recollecting also
    # retries failed reads and re-runs the current reducer on legacy outputs.
    with tempfile.NamedTemporaryFile("w", dir=target.parent, delete=False) as f:
        try:
            json.dump(data, f)
            f.close()
            os.replace(f.name, target)
        finally:
            Path(f.name).unlink(missing_ok=True)


def verify_forced_input(deck: Path, meta: dict) -> None:
    if "deck_sha256" in meta:
        return
    # Legacy metadata has no digest. Verify the current and step the reducer
    # will use against the deck the worker reported.
    f = meta["condition"]["f_mhz"] * 1e6
    drive = f"Im xin xout sin(0 {meta['current_a']!r} {f!r})"
    lines = deck.read_text().splitlines()
    steps = [float(line.split()[-1]) for line in lines if line.startswith("tran ")]
    if drive not in lines or steps != [(1 / f) / meta["div"]]:
        raise ValueError(f"{deck}: forced deck differs from reduction metadata")


def collect(kind: str, directory: Path, work: Path) -> None:
    work.mkdir(parents=True, exist_ok=True)
    jobs = []
    for where in sorted(d for d in directory.glob(f"*{kind}*") if (d / "report.json").is_file()):
        meta = json.loads((where / "meta.json").read_text())
        outputs = ("out.raw", "fall.raw")
        report = json.loads((where / "report.json").read_text())
        info, units = run.campaign_inputs(where, kind, meta, outputs, report)
        hashes = info["deck_sha256"]
        results = {u["id"]: u for u in report["units"]}
        if len(results) != len(report["units"]):
            raise ValueError(f"{where}: duplicate unit in simulator report")
        info = {k: info.get(k) for k in (*PROVENANCE, "job_id")}
        if not info["job_id"] or not re.fullmatch(r"[\w.-]+", info["job_id"]):
            raise ValueError(f"{where}: missing or invalid fleet job ID")
        for uid in meta:
            unit = units.get(uid)
            result = results.get(uid, {})
            if result and result.get("deck_sha256") != hashes[uid]:
                raise ValueError(f"{uid}: deck digest missing or different in simulator report")
            if meta[uid].get("deck_sha256", hashes[uid]) != hashes[uid]:
                raise ValueError(f"{uid}: reduction metadata belongs to a different deck")
            if kind in ("orbit", "scan"):
                verify_forced_input(where / f"{uid}.spice", meta[uid])
            provenance = {**info, "deck_sha256": hashes[uid], "unit_status": result.get("status"),
                          "exit_code": result.get("exit_code"), "timed_out": result.get("timed_out"),
                          "output_sha256": result.get("output_sha256", {})}
            target = work / f"{uid}--{info['job_id']}--{hashes[uid]}.json"
            jobs.append((kind, uid, unit, meta[uid], provenance, target))
    with ProcessPoolExecutor(max_workers=2) as pool:
        list(pool.map(reduce_one, jobs))
    print(f"{kind}: reduced {len(jobs)} units")


PROVENANCE = ("netlist_sha256", "pdk_stamp", "engine_version", "klt_version")


def input_ref(row: dict) -> dict:
    return {k: row["provenance"][k] for k in ("job_id", "deck_sha256")}


def load_units(work: Path, selection: Path | None = None) -> dict:
    """Select one verified reduction per logical unit. Never pick by read order."""
    choices = json.loads(selection.read_text()) if selection else {}
    selected = {}
    ac = json.loads((AC_RECORD / "summary.json").read_text())["margin"]["provenance"]
    for path in sorted(work.glob("*.json")):
        if selection and path.resolve() == selection.resolve():
            continue
        row = json.loads(path.read_text())
        uid, info = row["uid"], row["provenance"]
        if not info.get("job_id") or not re.fullmatch("[0-9a-f]{64}", info.get("deck_sha256") or ""):
            raise ValueError(f"{path}: missing deck or job identity; recollect the unit")
        if uid in choices and input_ref(row) != choices[uid]:
            continue
        if not row.get("error"):
            if "unit_status" not in info or "output_sha256" not in info:
                raise ValueError(f"{path}: missing simulator receipt; recollect the unit")
            check_report(row["kind"], row, info)
        if any(not info.get(k) or info[k] == "unknown" for k in PROVENANCE):
            raise ValueError(f"{path}: incomplete simulation provenance")
        if any(info[k] != ac[k] for k in ("netlist_sha256", "pdk_stamp")):
            raise ValueError(f"{path}: incompatible with AC netlist or model provenance")
        if uid in selected:
            raise ValueError(f"{uid}: multiple reductions; select a job_id and deck_sha256")
        selected[uid] = row
    if choices.keys() - selected.keys():
        raise ValueError(f"selected inputs missing: {sorted(choices.keys() - selected.keys())}")
    if len({tuple(r["provenance"][k] for k in PROVENANCE) for r in selected.values()}) > 1:
        raise ValueError("incompatible simulation provenance in selected units")
    return selected


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("decks", "collect", "record"))
    parser.add_argument("kind")
    parser.add_argument("directory", type=Path)
    parser.add_argument("work", type=Path, nargs="?")
    parser.add_argument("--scan", type=Path)
    parser.add_argument("--selection", type=Path, help="JSON mapping duplicate unit IDs to job_id and deck_sha256")
    args = parser.parse_args()
    if args.action == "decks":
        write_decks(args.kind, args.directory, args.scan, args.selection)
    elif args.action == "collect":
        collect(args.kind, args.directory, args.work)
    else:
        import pvt_record
        pvt_record.record(Path(args.kind), args.directory, args.selection)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
