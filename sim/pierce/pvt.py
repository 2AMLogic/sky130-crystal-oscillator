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
from harness import measure, passives, verdicts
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
I_TYPICAL = {"N": 0.92e-3, "H": 1.13e-3}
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


def slice_lines(name: str, first: str, last: str) -> list[str]:
    """Write solver points ``first..last`` (index expressions) to ``name``."""
    return [
        "setplot tran1", f"let ka = {first}", f"let kb = {last}", "setplot new",
        "let time = tran1.time[tran1.ka, tran1.kb]", "setscale time",
        "let vd = tran1.vd[tran1.ka, tran1.kb]", "let im = tran1.im[tran1.ka, tran1.kb]",
        "let clock = tran1.clock[tran1.ka, tran1.kb]",
        "let vin = tran1.vin[tran1.ka, tran1.kb]", "let vout = tran1.vout[tran1.ka, tran1.kb]",
        "let charge = tran1.charge[tran1.ka, tran1.kb]",
        f"write {name} vd im clock vin vout charge",
    ]


VECTORS = ["let vd = v(xin)-v(xout)", "let im = i(l.xx.lm)", "let clock = v(clk)",
           "let vin = v(xin)", "let vout = v(xout)", "let charge = v(qsupply)"]
SAVE = ".save v(xin) v(xout) i(l.xx.lm) v(clk) v(qsupply)"


def start_deck(pdk, c: dict, div: int, stop: float, netlist: str, esr: float | None = None) -> str:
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
#: must-fail standby runs at typical: the same three fields, then ``en_low``.
STANDBY_CONTROLS = {
    "ctl-clkhigh": (None, None, ("Vhold clk 0 1.8",), True),
    "ctl-enabled": (None, None, (), False),
    "ctl-noclamp-xin": ("xin", "XMCLIN ", (), True),
    "ctl-noclamp-xout": ("xout", "XMCLOUT ", (), True),
}


def standby_deck(pdk, c: dict, times: tuple[float, float], netlist: str, pin=None,
                 removed=None, extra=(), en_low=True) -> str:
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
    en = (f"Ven en 0 pwl(0 0 10n {vdd} {t_off!r} {vdd} {t_off + 10e-9!r} 0)" if en_low
          else f"Ven en 0 pwl(0 0 10n {vdd})")
    source = ([f"Idist 0 {pin} pulse(0 10u {quiet_from - 10e-6!r} 10n 10n 1 2)"] if pin else [])
    index = "floor(mean(time lt {!r}) * length(time))"
    return "\n".join([
        *circuit(pdk, "run 2 standby", c, netlist),
        en, *source, *extra,
        *run.seeded_crystal(fixture),
        "Xx xin xout xtal",
        *verdicts.charge_integrator_lines("Vdd"),
        ".options method=trap", SAVE,
        ".control",
        f"tran {period / EXPORT!r} {stop!r} 0 {period / STANDBY_DIV!r}",
        *VECTORS,
        *slice_lines("fall.raw", index.format(t_off - 12e-6), index.format(t_off + 111e-6)),
        *slice_lines("window.raw", index.format(quiet_from - 1e-6), "length(tran1.time) - 1"),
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
        run.dump(where / "meta.json", {u: units[u][2] for u in mine})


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

    def add(uid, c, run_name, spec, en_low=True):
        pin, removed, extra = spec
        times = standby_times(c, sigma)
        units[uid] = (standby_deck(pdk, c, times, netlist, pin, removed, extra, en_low),
                      ["fall.raw", "window.raw"],
                      {"condition": c, "run": run_name, "pin": pin, "t_off_s": times[0],
                       "stop_s": times[1], "div": STANDBY_DIV})

    for p, t, v in pvt():
        c = condition(STANDBY_CRYSTAL, process=p, temp_c=t, vdd=v)
        for name, spec in STANDBY_RUNS.items():
            add(f"{name}_{key(c)}", c, name, spec)
    c = condition(STANDBY_CRYSTAL)
    for name, (pin, removed, extra, en_low) in STANDBY_CONTROLS.items():
        add(name, c, name, (pin, removed, extra), en_low)
    return units


def orbit_cases() -> list[dict]:
    return [c for c in startup_cases() if c["crystal"] != "S"]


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
        for i, factor in enumerate(AROUND):
            for div in periodic.DIVS:
                units[f"{key(c)}_i{i}_t{div}"] = (
                    forced_deck(pdk, c, root * factor, div, netlist), ["out.raw"],
                    {"condition": c, "current_a": root * factor, "div": div})
    return units


def write_decks(kind: str, directory: Path, scan: Path | None) -> None:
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
        for path in sorted(scan.glob("*.json")):
            row = json.loads(path.read_text())
            found.setdefault(key(row["condition"]), []).append(row)
        write_jobs(directory, kind, orbit_units(pdk, netlist, found), 96, source)


# -- reduce one unit ---------------------------------------------------------------

def start_unit(unit: Path, meta: dict) -> dict:
    c, stop = meta["condition"], meta["stop_s"]
    w = run.read_raw(unit / "out.raw")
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
    out["tail_cycles"] = run.tail_cycles(rows, t, w["clock"], vdd)
    # Compact per-cycle envelope: START is graded after the orbit is known.
    out["cycles"] = [[float(f"{r['t_end']:.9g}"), float(f"{r['vpp']:.6g}"),
                      float(f"{r['irms']:.6g}")] for r in rows]
    a = bisect_left(t, t[-1] - 50e-6)
    out["i_supply_tail_a"] = (w["charge"][-1] - w["charge"][a]) / (t[-1] - t[a])

    tail = run.read_raw(unit / "tail.raw")
    problem = verdicts.record_problem(
        tail["time"], [tail[k] for k in ("vd", "im", "clock")], stop * (1 - 2e-6))
    out["tail_problem"] = problem
    if problem:
        return out
    reading = periodic.freq_reading(tail["time"], tail["im"], tail["clock"], vdd, meta["div"],
                                    vd=tail["vd"])
    if reading["complete"]:
        f_mark = c["f_mhz"] * 1e6
        reading["raw_error_ppm"] = (reading["f_raw_hz"] / f_mark - 1) * 1e6
        reading["corrected_error_ppm"] = (reading["f_step_corrected_hz"] / f_mark - 1) * 1e6
        # Minimum and maximum of each measured clock period.
        tt, clk = tail["time"], tail["clock"]
        rises = measure.clock_edges(tt, clk, vdd)[0]
        lows, highs = [], []
        for x, y in pairwise(rises[-reading["periods"] - 1:]):
            samples = clk[bisect_left(tt, x):bisect_right(tt, y)]
            lows.append(min(samples))
            highs.append(max(samples))
        reading["cycle_low_v"] = [min(lows), max(lows)]
        reading["cycle_high_v"] = [min(highs), max(highs)]
    out["clock"] = reading
    return out


def standby_figures(fall: dict, window: dict, meta: dict) -> dict:
    """The SUPPLY / EN figures of one standby run, VDD-independent."""
    c, t_off = meta["condition"], meta["t_off_s"]
    start = t_off + t_q(xtal(c))

    def span(w, key_, a, b):
        t = w["time"]
        i, j = bisect_left(t, a), bisect_right(t, b)
        ends = [measure.interpolate(t, w[key_], x) for x in (a, b)]
        values = [ends[0], *w[key_][i:j], ends[1]]
        return [min(values), max(values)]

    t = fall["time"]
    if (t[0] > t_off - 10e-6 or t[-1] < t_off + 110e-6 or window["time"][0] > start
            or window["time"][-1] < (start + 100e-6) * (1 - 1e-9)):
        return {"record_problem": "a saved window does not cover its interval"}
    before = [measure.interpolate(t, fall["charge"], x) for x in (t_off - 10e-6, t_off)]
    w = window["time"]
    charge = [measure.interpolate(w, window["charge"], min(x, w[-1]))
              for x in (start, start + 100e-6)]
    rows = measure.cycle_rms_windows(t, fall["im"], t_start=t_off - 10e-6, t_end=t_off)
    swings = [span(fall, "vd", a, b) for a, b, _ in rows]
    return {
        "record_problem": None,
        "clk_10_110us_max_v": span(fall, "clock", t_off + 10e-6, t_off + 110e-6)[1],
        "xin_v": span(window, "vin", start, start + 100e-6),
        "xout_v": span(window, "vout", start, start + 100e-6),
        "window_s": [start, start + 100e-6],
        "i_off_a": (charge[1] - charge[0]) / 100e-6,
        "before_fall": {
            "cycles": len(rows),
            "irms_a": [min(r[2] for r in rows), max(r[2] for r in rows)] if rows else None,
            "vpp_v": ([min(b - a for a, b in swings), max(b - a for a, b in swings)]
                      if swings else None),
            "i_supply_a": (before[1] - before[0]) / 10e-6,
        },
    }


def grade_standby(figures: dict, vdd: float, pin: str | None) -> dict:
    """``{check: pass|fail|incomplete}`` against the SUPPLY / EN limits."""
    if figures.get("record_problem") is not None:
        return {"clock": "incomplete", "pins": "incomplete"}
    limit = LOW * vdd
    ok = figures["clk_10_110us_max_v"] <= limit
    pins = []
    for name in ("xin", "xout"):
        lo, hi = figures[f"{name}_v"]
        # "within 0.1 VDD of VSS"; when quiet also at most that peak to peak.
        # A disturbed run judges both pins on their level.
        pins.append(-limit <= lo and hi <= limit and (pin is not None or hi - lo <= limit))
    return {"clock": "pass" if ok else "fail", "pins": "pass" if all(pins) else "fail"}


def standby_unit(unit: Path, meta: dict) -> dict:
    figures = standby_figures(run.read_raw(unit / "fall.raw"), run.read_raw(unit / "window.raw"),
                              meta)
    return {**figures, "verdict": grade_standby(figures, meta["condition"]["vdd"], meta["pin"])}


def orbit_unit(unit: Path, meta: dict) -> dict:
    c = meta["condition"]
    return periodic.measure_unit(run.read_raw(unit / "out.raw"), c["crystal"], meta["current_a"],
                                 c["f_mhz"] * 1e6, fixture=xtal(c), vdd=c["vdd"])


REDUCE = {"start": start_unit, "standby": standby_unit, "scan": orbit_unit, "orbit": orbit_unit}


def reduce_one(job: tuple) -> None:
    kind, uid, unit, meta, info, target = job
    try:
        data = REDUCE[kind](unit, meta)
    except (OSError, KeyError, ValueError, IndexError, ZeroDivisionError) as exc:
        data = {"error": f"{type(exc).__name__}: {exc}"}
    data.update(meta, uid=uid, provenance=info)
    target.write_text(json.dumps(data))


def collect(kind: str, directory: Path, work: Path) -> None:
    work.mkdir(parents=True, exist_ok=True)
    jobs = []
    for where in sorted(d for d in directory.glob(f"*{kind}*") if (d / "report.json").is_file()):
        meta = json.loads((where / "meta.json").read_text())
        outputs = ("out.raw", "fall.raw")
        info, units = run.campaign_inputs(where, kind, meta, outputs)
        info = {k: info.get(k) for k in ("netlist_sha256", "job_id", "engine_version",
                                         "klt_version", "pdk_stamp", "instance_type")}
        for uid, unit in units.items():
            target = work / f"{uid}.json"
            if not target.exists():
                jobs.append((kind, uid, unit, meta[uid], info, target))
    with ProcessPoolExecutor(max_workers=2) as pool:
        list(pool.map(reduce_one, jobs))
    print(f"{kind}: reduced {len(jobs)} units")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("decks", "collect", "record"))
    parser.add_argument("kind")
    parser.add_argument("directory", type=Path)
    parser.add_argument("work", type=Path, nargs="?")
    parser.add_argument("--scan", type=Path)
    args = parser.parse_args()
    if args.action == "decks":
        write_decks(args.kind, args.directory, args.scan)
    elif args.action == "collect":
        collect(args.kind, args.directory, args.work)
    else:
        import pvt_record
        pvt_record.record(Path(args.kind), args.directory)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
