#!/usr/bin/env python3
"""Settled values from an independently solved periodic orbit, and start-up
times measured against them (method: ``harness/orbit.py``).

    periodic.py decks   GRID DIR              forced-branch decks + request.json
    klt sim DIR/request.json -o DIR/out --wait-for-capacity 600 --report-out DIR/report.json
    periodic.py collect GRID DIR RECORD_DIR --report DIR/report.json [--trace JSON]...
    periodic.py start   UNIT DIR RECORD_DIR   times of one run.py transient
    periodic.py freq    UNIT DIR RECORD_DIR   CLK_OUT of one run.py freq run

GRID is a key of ``GRIDS``. ``collect`` writes ``orbit.json`` for N/H and
``orbit-s.json`` for S; ``start`` reads the corresponding reference and writes
``start-UNIT.json``. All at tt, 25 C, 1.80 V, nominal pads.

An orbit alone does not show that it is the one reached after enable. ``--trace``
names a real-Q transient (``tran-*.json`` or ``start-*.json``) of one crystal on
the same netlist; unless it covers its whole record and each of its last cycles
is near the orbit up to the final sample, that crystal's DRIVE, I-ACT and DUTY
are ``incomplete``. DUTY also needs that trace's ``CLK_OUT`` to follow the
crystal inside the limits. FREQ is never graded from an orbit.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from bisect import bisect_left, bisect_right
from itertools import pairwise
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import run  # noqa: E402

from harness import fixtures, measure, verdicts  # noqa: E402
from harness import orbit as hb  # noqa: E402
from harness.pdk import find_pdk  # noqa: E402

#: Forced run: whole source periods simulated; the last ``WINDOW`` of them are
#: measured and the ``WINDOW`` before those show what is still changing.
CYCLES, WINDOW = 2400, 512
#: Halved-step pair of the orbit, as T/div of the source period.
DIVS = (200, 400)
S_CURRENTS = (0.7e-3, 0.85e-3, 1.0e-3, 1.15e-3)
#: name: {crystal: (source frequency Hz, [current amplitudes A], [divs])}.
#: The source frequency only sets where the port impedance is sampled; the
#: orbit frequency is solved from the measured reactance.
GRIDS: dict = {
    # A wide scan first, to bracket each amplitude at T/200.
    "scan": {
        "N": (24.0e6, [700e-6, 850e-6, 1000e-6, 1150e-6], (DIVS[0],)),
        "H": (24.0e6, [900e-6, 1050e-6, 1200e-6, 1350e-6], (DIVS[0],)),
        "S": (24.0e6, S_CURRENTS, (DIVS[0],)),
    },
    "s": {"S": (24.0e6, [902e-6, 911e-6, 920e-6], DIVS)},
    # N and H (and S above): about +/-1 % of the amplitude the scan found.
    "nh": {
        "N": (23_999_900.0, [911e-6, 920e-6, 929e-6], list(DIVS)),
        "H": (24_000_000.0, [1119e-6, 1130e-6, 1141e-6], list(DIVS)),
    },
}
#: Settled ``CLK_OUT`` periods FREQ is read from (spec section 5).
FREQ_PERIODS = 256
#: Harmonics of the port voltage used to bound the neglected branch current.
ORDERS = range(2, 6)
#: Samples per period that run.py's transients export (linear interpolation
#: makes a per-cycle RMS read low by a known factor).
RMS_BIAS = math.sqrt((2.0 + math.cos(2.0 * math.pi / run.EXPORT_PER_PERIOD)) / 3.0)


def unit_ids(grid: str) -> dict[str, tuple[str, float, float, int]]:
    """``{unit id: (crystal, current, frequency, div)}``."""
    return {
        f"{name}_i{round(current * 1e7)}_t{div}": (name, current, f, div)
        for name, (f, currents, divs) in GRIDS[grid].items()
        for current in currents for div in divs
    }


def forced_deck(pdk, name: str, current: float, f: float, div: int) -> str:
    fixture = fixtures.FIXTURES[name]
    period = 1.0 / f
    tmax = period / div
    return "\n".join([
        *run.head(f"forced orbit {name}", pdk, "tt", 25, 1.8, "01v8"),
        "Ven en 0 pwl(0 0 10n 1.8)",
        "X1 vdd 0 xin xout en clk pierce_osc",
        *run.pins(name),
        f"C0 xin xout {fixture.c_0!r}",
        f"Im xin xout sin(0 {current!r} {f!r})",
        *verdicts.charge_integrator_lines("Vdd"),
        ".options method=trap",
        ".save v(xin) v(xout) v(clk) v(qsupply)",
        ".control",
        f"tran {tmax!r} {CYCLES * period!r} {(CYCLES - 2 * WINDOW - 8) * period!r} {tmax!r}",
        "let vd = v(xin)-v(xout)",
        "let clock = v(clk)",
        "let charge = v(qsupply)",
        "write out.raw vd clock charge",
        ".endc", ".end", "",
    ])


def write_decks(grid: str, directory: Path) -> None:
    pdk = find_pdk()
    netlist = run.NETLIST.read_bytes()
    units = {
        uid: (forced_deck(pdk, name, current, f, div), ["out.raw"], 3500)
        for uid, (name, current, f, div) in unit_ids(grid).items()
    }
    hashes = run.write_request(directory, units, max_workers=16, batch=run.SIMLONG_BATCH)
    run.write_inputs(directory, f"orbit-{grid}", netlist, hashes)


def measure_unit(w: dict, name: str, current: float, f: float, *, fixture=None,
                 vdd: float = 1.8) -> dict:
    """Figures of one forced run over its last window, and how much the
    window before it differs."""
    fixture = fixture or fixtures.FIXTURES[name]
    t, period = w["time"], 1.0 / f
    end = CYCLES * period
    out: dict = {"crystal": name, "current_a": current, "f_source_hz": f}
    for label, stop in (("", end), ("_before", end - WINDOW * period)):
        v1 = hb.harmonic(t, w["vd"], f, stop, WINDOW)
        z = hb.port_impedance(v1, current)
        _, q = hb.window(t, w["charge"], stop - WINDOW * period, stop)
        out[f"r_port_ohm{label}"], out[f"x_port_ohm{label}"] = z.real, z.imag
        out[f"i_supply_a{label}"] = (q[-1] - q[0]) / (WINDOW * period)
    out["harmonic_fraction"] = hb.harmonic_fraction(
        [hb.harmonic(t, w["vd"], f, end, WINDOW, k) for k in ORDERS], current, f, fixture)
    im = [current * math.sin(2.0 * math.pi * f * x) for x in t]
    rows = verdicts.cycles(verdicts.Waveforms(
        t=t, vd=w["vd"], im=im, clk=w["clock"], charge=w["charge"], vdd=vdd,
        t_end=end, tmax=period))[-WINDOW:]
    out["vpp_v"] = math.fsum(r["vpp"] for r in rows) / len(rows)
    rises, falls = measure.clock_edges(t, w["clock"], vdd)
    rises = [r for r in rises if r >= end - WINDOW * period]
    pulses = run.clock_pulses(rises, falls)
    if len(pulses) != max(0, len(rises) - 1):
        raise ValueError("the clock does not toggle once per source period")
    if len(pulses) < WINDOW - 2:
        raise ValueError(f"only {len(pulses)} clock cycles in the window")
    duties = [(fall - a) / (b - a) for a, fall, b in pulses]
    out["duty_min"], out["duty_max"] = min(duties), max(duties)
    tail = t.index(next(x for x in t if x >= end - WINDOW * period))
    out["clk_low_v"], out["clk_high_v"] = min(w["clock"][tail:]), max(w["clock"][tail:])
    return out


def solve(name: str, units: list[dict], fixture=None) -> dict:
    """The orbit of one crystal at one step from its current grid."""
    fixture = fixture or fixtures.FIXTURES[name]
    currents = [u["current_a"] for u in units]
    root = hb.solve_current(currents, [u["r_port_ohm"] for u in units], fixture.r_m)
    i = root["current"]
    out: dict = {"current_a": i, "r_slope_ohm_per_a": root["slope"]}
    errors = {"current_a": root["error"]}
    for key in ("x_port_ohm", "i_supply_a", "vpp_v", "duty_min", "duty_max"):
        out[key], errors[key] = hb.at_current(currents, [u[key] for u in units], i)
    out["frequency_hz"] = hb.motional_frequency(out["x_port_ohm"], fixture.l_m, fixture.c_m)
    out["drive_w"] = measure.drive_power(i / math.sqrt(2.0), fixture.r_m)
    out["irms_a"] = i / math.sqrt(2.0)
    # What the forced circuit was still doing, largest over the grid.
    change = {
        key: max(abs(u[key] - u[f"{key}_before"]) for u in units)
        for key in ("r_port_ohm", "x_port_ohm", "i_supply_a")
    }
    errors["current_a"] += change["r_port_ohm"] / abs(root["slope"])
    errors["x_port_ohm"] += change["x_port_ohm"]
    errors["i_supply_a"] += change["i_supply_a"]
    out["harmonic_fraction"] = max(u["harmonic_fraction"] for u in units)
    out["window_change"] = change
    out["errors"] = errors
    return out


#: DUTY limits.
DUTY_LIMITS = (0.45, 0.55)


def read_trace(path: Path, netlist_sha256: str) -> tuple[str, dict]:
    """``(crystal, end of trace)`` of a real-Q transient on the same netlist.

    ``record_ok`` says the trace covers the time its deck asked for;
    ``tail_cycles`` is ``None`` when the file does not keep the extremes of the
    individual cycles at its end."""
    data = json.loads(path.read_text())
    if data["provenance"]["netlist_sha256"] != netlist_sha256:
        raise ValueError(f"{path}: trace is of a different netlist")
    if data.get("esr_ohm") or data.get("esr_override_ohm"):
        raise ValueError(f"{path}: trace is of a high-ESR crystal")
    path = path.resolve()
    root = HERE.parents[1]
    source = path.relative_to(root) if path.is_relative_to(root) else path
    return data["crystal"], {"source": source.as_posix(), **trace_evidence(data)}


def trace_evidence(data: dict) -> dict:
    """Normalize the tail extrema of a collected start-up trace."""
    if "analysis" in data:  # run.collect_tran(): raw per-cycle RMS
        record_ok, bias = data["analysis"]["status"] == "ok", RMS_BIAS
    else:  # start(): already corrected for RMS_BIAS
        record_ok, bias = data.get("record_problem", "not checked") is None, 1.0
    tail = data.get("tail_cycles")
    if (tail and tail.get("count") and tail.get("reaches_end")
            and tail.get("irms") and tail.get("vpp")):
        tail = {"count": tail["count"], "irms_a": [v / bias for v in tail["irms"]],
                "vpp_v": tail["vpp"], "clock": tail.get("clock")}
    else:
        tail = None
    return {"record_ok": record_ok, "tail_cycles": tail}


def arrives(trace: dict, interval: dict, band: float = 0.01) -> bool:
    """Whether every one of the last ``run.TAIL_CYCLES`` cycles of a complete
    trace is within ``band`` of every value in the orbit intervals (the
    guaranteed case of ``verdicts.settled_time_bounds``). Missing or
    unresolved evidence is no."""
    tail = trace["tail_cycles"]
    if not trace["record_ok"] or tail is None or tail["count"] < run.TAIL_CYCLES:
        return False
    return amplitude_agrees(tail, interval, band)


def amplitude_agrees(extrema: dict, interval: dict, band: float = 0.01) -> bool:
    """Check both extrema of every quantity against the full reference interval."""
    for key in ("irms_a", "vpp_v"):
        values = extrema.get(key)
        if not values or len(values) != 2:
            return False
        ref_lo, ref_hi = interval[key]
        if not ref_hi * (1.0 - band) <= values[0] <= values[1] <= ref_lo * (1.0 + band):
            return False
    return True


def clock_follows(trace: dict) -> bool:
    """Whether the trace's own ``CLK_OUT`` rises once per crystal cycle with
    every single-period duty inside the limits. No evidence is no."""
    clock = (trace["tail_cycles"] or {}).get("clock")
    if not clock or not clock["one_per_cycle"] or clock["duty"] is None:
        return False
    lo, hi = clock["duty"]
    return DUTY_LIMITS[0] <= lo and hi <= DUTY_LIMITS[1]


def intervals(name: str, coarse: dict, fine: dict, trace: dict | None = None,
              fixture=None) -> dict:
    """Settled-value intervals from the halved-step pair of orbits, the pair's
    agreement against spec section 4, and the rows they can grade.

    ``trace`` (from ``read_trace``) is the evidence that this orbit is the one
    reached. FREQ is ``f_out`` counted on ``CLK_OUT`` (spec section 5), which
    a forced run does not measure, so it stays ``incomplete`` here."""
    fixture = fixture or fixtures.FIXTURES[name]
    h = fine["harmonic_fraction"]
    dfdx = 1.0 / (4.0 * math.pi * fixture.l_m)  # d f / d X near series resonance

    def span(key: str, extra: float) -> list[float]:
        return hb.interval(fine[key], coarse[key], fine["errors"].get(key, 0.0) + extra)

    f = hb.interval(
        fine["frequency_hz"], coarse["frequency_hz"],
        dfdx * (fine["errors"]["x_port_ohm"] + h * abs(fine["x_port_ohm"])))
    current = span("current_a", h * fine["current_a"])
    out = {
        "frequency_hz": f,
        "frequency_error_ppm": verdicts.frequency_error_ppm(f, fixture.f_mark),
        "motional_current_peak_a": current,
        "irms_a": [c / math.sqrt(2.0) for c in current],
        "drive_w": [measure.drive_power(c / math.sqrt(2.0), fixture.r_m) for c in current],
        "i_supply_a": span("i_supply_a", h * fine["i_supply_a"]),
        "vpp_v": span("vpp_v", h * fine["vpp_v"]),
        "duty_min": span("duty_min", 1.0 / DIVS[1]),
        "duty_max": span("duty_max", 1.0 / DIVS[1]),
    }
    pair = {
        "frequency_ppm": abs(coarse["frequency_hz"] / fine["frequency_hz"] - 1.0) * 1e6,
        "current_rel": abs(coarse["current_a"] / fine["current_a"] - 1.0),
        "drive_rel": abs(coarse["drive_w"] / fine["drive_w"] - 1.0),
        "i_supply_rel": abs(coarse["i_supply_a"] / fine["i_supply_a"] - 1.0),
        "duty_abs": max(abs(coarse[k] - fine[k]) for k in ("duty_min", "duty_max")),
    }
    pair["agrees"] = pair["frequency_ppm"] <= 10.0 and all(
        pair[k] <= 0.05 for k in ("current_rel", "drive_rel", "i_supply_rel"))
    duty = [out["duty_min"][0], out["duty_max"][1]]
    verdict = {
        "drive": verdicts.grade_interval(out["drive_w"], ceiling=100e-6),
        "duty": verdicts.grade_interval(duty, floor=DUTY_LIMITS[0], ceiling=DUTY_LIMITS[1]),
    }
    if name == "S":  # spec section 2: S is used for FREQ only
        verdict = {}
    else:
        verdict["i_act"] = verdicts.grade_interval(
            out["i_supply_a"], ceiling=600e-6 if name == "N" else 1.2e-3)
    reached = None if trace is None else {**trace, "arrives": arrives(trace, out)}
    if not (pair["agrees"] and reached and reached["arrives"]):
        verdict = dict.fromkeys(verdict, "incomplete")
    elif "duty" in verdict and not clock_follows(reached):
        verdict["duty"] = "incomplete"
    verdict["frequency"] = "incomplete"
    return {"interval": out, "pair": pair, "reached": reached, "verdict": verdict}


def collect(grid: str, verified: dict[str, Path], traces: dict | None = None) -> dict:
    """``verified`` is the unit directories ``run.campaign_inputs`` accepted."""
    units = {}
    ids = unit_ids(grid)
    for uid, (name, current, f, _) in ids.items():
        try:
            if uid not in verified:
                raise FileNotFoundError(f"no verified output for unit {uid}")
            raw = run.read_raw(verified[uid] / "out.raw")
            units[uid] = measure_unit(raw, name, current, f)
        except (FileNotFoundError, ValueError) as exc:
            units[uid] = {"error": str(exc)}
    result: dict = {"grid": grid, "units": units, "crystals": {}}
    for name, (_, _, divs) in GRIDS[grid].items():
        solved = {}
        for div in divs:
            mine = [uid for uid, (crystal, _, _, step) in ids.items()
                    if crystal == name and step == div]
            failed = [uid for uid in mine if "error" in units[uid]]
            if failed:
                solved[f"T/{div}"] = {"error": f"could not measure {', '.join(failed)}"}
                continue
            try:
                solved[f"T/{div}"] = solve(name, [units[uid] for uid in mine])
            except ValueError as exc:
                solved[f"T/{div}"] = {"error": str(exc)}
        entry: dict = {"orbit": solved}
        keys = [f"T/{d}" for d in DIVS]
        if all(k in solved and "error" not in solved[k] for k in keys):
            entry.update(intervals(name, solved[keys[0]], solved[keys[1]],
                                   (traces or {}).get(name)))
        result["crystals"][name] = entry
    return result


def start_times(rows: list[dict], reference: dict, hold: int = 32) -> dict:
    """Spec section 4 "Startup" against the settled-value intervals."""
    refs = {"vpp": reference["vpp_v"], "irms": reference["irms_a"]}
    lo, hi = (verdicts.first_hold(rows, "vpp", 0.9 * v, hold) for v in refs["vpp"])
    earliest, latest = verdicts.settled_time_bounds(rows, refs, 0.01)
    last = rows[-hold:]
    if not rows:  # no complete cycle: nothing was observed
        return {"t90_s": [None, None], "t90_observed_through_s": 0.0,
                "t_settled_s": None, "t_settled_earliest_s": None,
                "record_end_s": 0.0, "tail_vpp_v": None, "tail_irms_a": None}
    return {
        "t90_s": [lo, hi],
        "t90_observed_through_s": rows[-hold - 1]["t_end"] if len(rows) > hold else 0.0,
        "t_settled_s": latest,
        "t_settled_earliest_s": earliest,
        "record_end_s": rows[-1]["t_end"],
        "tail_vpp_v": math.fsum(r["vpp"] for r in last) / len(last),
        "tail_irms_a": math.fsum(r["irms"] for r in last) / len(last),
    }


def grade_start(name: str, times: dict) -> str:
    """START: N needs 90 % swing by 2 ms, the others settled by 10 ms."""
    if name == "N":
        lo, hi = times["t90_s"]
        limit, observed = 2e-3, times["t90_observed_through_s"]
    else:
        lo, hi = times["t_settled_earliest_s"], times["t_settled_s"]
        limit, observed = 10e-3, times["record_end_s"]
    if hi is not None and hi <= limit:
        return "pass"
    if (lo is not None and lo > limit) or (lo is None and observed > limit):
        return "fail"
    return "incomplete"


def trap_shift_ppm(div: int) -> float:
    """Frequency shift of trapezoidal integration at a step of T/``div``."""
    return -((2.0 * math.pi / div) ** 2) / 12.0 * 1e6


def freq_reading(t: list[float], im: list[float], clk: list[float], vdd: float,
                 div: int, periods: int = FREQ_PERIODS, *, solver_points: bool = True,
                 vd: list[float] | None = None, keep_periods: bool = False) -> dict:
    """Frequency and duty over the last whole clock periods. Solver-point tails
    also report level extrema and bounds from the samples bracketing each edge."""
    rises, falls = measure.clock_edges(t, clk, vdd)
    if len(rises) <= periods:
        return {"periods": max(0, len(rises) - 1), "complete": False}
    xtal, xtal_falls = measure.threshold_edges(t, im, 0.0)
    if len(xtal) <= periods:
        return {"periods": periods, "complete": False}
    for up, down in ((rises, falls), (xtal, xtal_falls)):
        # Each pair of rises encloses a fall. Both polarities must recur up
        # to the end of the record, within one solver step of an observed period.
        period = (up[-1] - up[-periods - 1]) / periods
        if t[-1] - min(up[-1], down[-1]) > period + run.PERIOD / div:
            return {"periods": periods, "complete": False}

    used = rises[-periods - 1:]
    # A rise belongs to [crystal rise, next crystal rise). Independently
    # interpolated coincident edges can differ by two timestamp ULPs.
    observed = rises if solver_points else used
    cycle_ids = [bisect_right(xtal, rise + 2 * math.ulp(rise)) for rise in observed]
    # Include both bounding clock rises. The crystal cycle at either end may
    # be partial. Consecutive clock rises must still occupy consecutive cycles.
    measured = cycle_ids[-periods - 1:]
    all_pulses = run.clock_pulses(observed, falls)
    pulses = [pulse for pulse in all_pulses if pulse[0] >= used[0]]
    duties = [(fall - a) / (b - a) for a, fall, b in pulses]
    span = used[-1] - used[0]
    f = periods / span
    out = {
        "periods": periods, "complete": True, "window_s": [used[0], used[-1]],
        "f_raw_hz": f, "f_step_corrected_hz": f / (1.0 + trap_shift_ppm(div) * 1e-6),
        "xtal_cycles": measured[-1] - measured[0],
        "one_per_cycle": all(b == a + 1 for a, b in pairwise(measured)),
        "toggles_once_per_period": len(pulses) == periods,
        "duty_min": min(duties, default=None), "duty_max": max(duties, default=None),
    }
    if not solver_points:
        return out

    if keep_periods:
        # Preserve the individual CLK_OUT measurements on the same crossings
        # used for the frequency, duty and crystal-cycle checks above.
        out["rises_s"] = used
        out["falls_s"] = falls[bisect_right(falls, used[0]):bisect_left(falls, used[-1])]
        out["periods_s"] = [b - a for a, b in pairwise(used)]
        lows, highs = [], []
        for a, b in pairwise(used):
            samples = clk[bisect_left(t, a):bisect_right(t, b)]
            lows.append(min(vdd / 2, min(samples)))
            highs.append(max(vdd / 2, max(samples)))
        out["cycle_lows_v"], out["cycle_highs_v"] = lows, highs
        out["cycle_low_v"] = [min(lows), max(lows)]
        out["cycle_high_v"] = [min(highs), max(highs)]

    if vd is not None:
        # Measure arrival on these exact clock periods, including both edges.
        # All channels are solver-point samples of this same real-Q transient.
        currents, swings = [], []
        for a, b in pairwise(used):
            currents.append(measure.rms_between(t, im, a, b))
            _, volts = hb.window(t, vd, a, b)
            swings.append(max(volts) - min(volts))
        out["window_amplitude"] = {
            "window_s": [used[0], used[-1]], "periods": len(currents),
            "irms_a": [min(currents), max(currents)], "vpp_v": [min(swings), max(swings)],
        }

    out["f_uncertainty_ppm"] = (measure.crossing_bound(t, used[0])
                                + measure.crossing_bound(t, used[-1])) / span * 1e6
    half = periods // 2
    first = half / (used[half] - used[0])
    second = (periods - half) / (used[-1] - used[half])
    out["half_difference_ppm"] = (second - first) / f * 1e6
    out["duty_uncertainty"] = max(((measure.crossing_bound(t, a) + measure.crossing_bound(t, fall)
                                    + measure.crossing_bound(t, b)) / (b - a)
                                   for a, fall, b in pulses), default=None)
    out.update(run.clock_levels(t, clk, pulses))
    # Both endpoints are interpolated VDD/2 crossings.
    samples = clk[bisect_left(t, used[0]):bisect_right(t, used[-1])]
    out["clk_min_v"] = min(vdd / 2, min(samples))
    out["clk_max_v"] = max(vdd / 2, max(samples))

    # This separate diagnostic checks all whole crystal cycles in the saved
    # trace, including those before the first measured clock period.
    whole = [i for i in cycle_ids if 0 < i < len(xtal)]
    out["saved_window_s"] = [t[0], t[-1]]
    out["window_one_per_cycle"] = (whole == list(range(1, len(xtal)))
                                   and len(all_pulses) == len(rises) - 1)
    return out


def freq(uid: str, unit: Path) -> dict:
    name, _, div, tstop, kind = run.TRANSIENTS[uid]
    if kind != "freq":
        raise ValueError(f"{uid} is not a freq unit")
    w = run.read_raw(unit / "out.raw")
    problem = verdicts.record_problem(
        w["time"], [w[k] for k in ("vd", "im", "clock", "charge")], tstop)
    if not problem:  # solver points are never farther apart than the deck's step
        gap = max(b - a for a, b in pairwise(w["time"]))
        if gap > run.PERIOD / div * (1.0 + 1e-6):  # rounding of the time points
            problem = f"samples {gap:.6g} s apart, over the maximum step of T/{div}"
    out = {"unit": uid, "crystal": name, "max_step_periods": f"T/{div}",
           "record_problem": problem}
    if problem:  # nothing is read from a damaged, gapped or short record
        return {**out, "complete": False}
    out.update(freq_reading(w["time"], w["im"], w["clock"], 1.8, div, vd=w["vd"]))
    f_mark = fixtures.FIXTURES[name].f_mark
    if out["complete"]:
        out["raw_error_ppm"] = (out["f_raw_hz"] / f_mark - 1.0) * 1e6
        out["corrected_error_ppm"] = (out["f_step_corrected_hz"] / f_mark - 1.0) * 1e6
    return out


def start(uid: str, unit: Path, record: Path, netlist_sha256: str) -> dict:
    """``unit`` is the verified output directory of transient ``uid``."""
    name, esr, div, _, kind = run.TRANSIENTS[uid]
    if kind != "start":  # a tail-only record never saw the start-up
        raise ValueError(f"{uid} is not a startup unit")
    w = run.waveforms(unit, uid)
    rows = verdicts.cycles(w)
    for row in rows:
        row["irms"] /= RMS_BIAS
    result: dict = {"unit": uid, "crystal": name, "max_step_periods": f"T/{div}",
                    "seed_a": run.I_SEED,
                    "first_samples_im_a": [w.im[0], w.im[min(len(w.im) - 1, 8)]]}
    if esr:
        tail = w.t.index(next(x for x in w.t if x >= w.t_end * 0.9))
        clk_low, clk_high = min(w.clk[tail:]), max(w.clk[tail:])
        result.update(
            esr_ohm=esr, state=verdicts.oscillation_state(rows, run.SETTINGS),
            record_end_s=w.t[-1], tail_clk_min_v=clk_low, tail_clk_max_v=clk_high,
            tail_im_peak_a=max(map(abs, w.im[tail:])),
            tail_clk_swing_v=clk_high - clk_low)
        return result
    orbit_path = record / ("orbit-s.json" if name == "S" else "orbit.json")
    orbit = json.loads(orbit_path.read_text())
    if orbit["provenance"]["netlist_sha256"] != netlist_sha256:
        raise ValueError(f"{orbit_path}: orbit is of a different netlist")
    reference = orbit["crystals"][name]["interval"]
    result.update(start_times(rows, reference))
    result["record_problem"] = verdicts.record_problem(
        w.t, [w.vd, w.im, w.clk] + ([] if w.charge is None else [w.charge]), w.t_end)
    result["tail_cycles"] = run.tail_cycles(rows, w.t, w.clk, w.vdd)
    if not result["record_problem"] and not result["tail_cycles"]["reaches_end"]:
        result["record_problem"] = "the whole cycles stop before the end of the record"
        # Times and tail figures of cycles that did not last are not settled values.
        result.update(t_settled_s=None, t_settled_earliest_s=None,
                      tail_vpp_v=None, tail_irms_a=None)
    if name == "S":  # spec section 2: S is used for FREQ only
        result["verdict"] = "not_applicable"
    elif result["record_problem"]:
        result["verdict"] = "incomplete"
    else:
        result["verdict"] = grade_start(name, result)
    result["clock_tail"] = freq_reading(w.t, w.im, w.clk, w.vdd, div, solver_points=False)
    settled = result["t_settled_s"]
    result["clock_periods_after_settled"] = None if settled is None else max(
        0, sum(r >= settled for r in measure.clock_edges(w.t, w.clk, w.vdd)[0]) - 1)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("decks", "collect", "start", "freq"))
    parser.add_argument("name")
    parser.add_argument("directory", type=Path)
    parser.add_argument("record", type=Path, nargs="?")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--trace", type=Path, action="append", default=[])
    args = parser.parse_args()
    if args.action == "decks":
        write_decks(args.name, args.directory)
        return 0
    # Provenance is that of the simulated decks, not of the checkout now.
    manifest = json.loads((args.directory / "inputs.json").read_text())
    campaign = f"orbit-{args.name}" if args.action == "collect" else manifest["campaign"]
    ids = unit_ids(args.name) if args.action == "collect" else manifest["deck_sha256"]
    info, verified = run.campaign_inputs(
        args.directory, campaign, ids, ("out.raw",), args.report)
    netlist = info["netlist_sha256"]
    if args.action == "collect":
        data = collect(args.name, verified,
                       dict(read_trace(p, netlist) for p in args.trace))
        path = args.record / ("orbit.json" if args.name == "nh" else f"orbit-{args.name}.json")
    else:
        if args.name not in verified:
            raise ValueError(f"{args.directory}: no verified output for transient {args.name}")
        if args.action == "freq":
            data = freq(args.name, verified[args.name])
            data["provenance"] = info
            run.dump(args.record / f"freq-{args.name}.json", data)
            return 0
        data = start(args.name, verified[args.name], args.record, netlist)
        path = args.record / f"start-{args.name}.json"
    data["provenance"] = info
    run.dump(path, data)
    if args.action == "collect" and any("error" in unit for unit in data["units"].values()):
        print(f"Some orbit units could not be measured. See {path}.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
