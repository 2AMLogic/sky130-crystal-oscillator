#!/usr/bin/env python3
"""Settled values from an independently solved periodic orbit, and start-up
times measured against them (method: ``harness/orbit.py``).

    periodic.py decks   GRID DIR              forced-branch decks + request.json
    klt sim DIR/request.json -o DIR/out --wait-for-capacity 600 --report-out DIR/report.json
    periodic.py collect GRID DIR RECORD_DIR --report DIR/report.json
    periodic.py start   UNIT DIR RECORD_DIR   times of one run.py transient

GRID is a key of ``GRIDS``. ``collect`` writes ``orbit.json`` for N/H and
``orbit-s.json`` for S; ``start`` reads the corresponding reference and writes
``start-UNIT.json``. All at tt, 25 C, 1.80 V, nominal pads.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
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
S_CURRENTS = (0.6e-3, 0.8e-3, 1.0e-3, 1.2e-3)
#: S has no earlier transient: a dense grid, of which :func:`solve` uses the
#: :data:`NEAREST` points around the root.
S_GRID_CURRENTS = (0.45e-3, 0.55e-3, 0.62e-3, 0.68e-3, 0.75e-3, 0.85e-3, 1.0e-3)
NEAREST = 4
#: name: {crystal: (source frequency Hz, [current amplitudes A], [divs])}.
#: The source frequency only sets where the port impedance is sampled; the
#: orbit frequency is solved from the measured reactance.
GRIDS: dict = {
    # S has no earlier transient to start from: a wide scan first.
    "scan": {"S": (24.0e6, S_CURRENTS, (DIVS[0],))},
    "s": {"S": (24.0e6, S_GRID_CURRENTS, DIVS)},
    # N and H: about +/-2 % around the amplitude of record 2026-12-28-01's
    # transients, to allow for the netlist change since.
    "nh": {
        "N": (24_001_450.0, [648e-6, 661e-6, 674e-6], list(DIVS)),
        "H": (24_000_900.0, [892e-6, 908e-6, 924e-6], list(DIVS)),
    },
}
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
    directory.mkdir(parents=True, exist_ok=True)
    spiceinit = [
        line for line in (run.SIM / "spiceinit").read_text().splitlines()
        if line and not line.startswith("*")
    ]
    spiceinit.append("set num_threads=1")
    decks = []
    for uid, (name, current, f, div) in unit_ids(grid).items():
        (directory / f"{uid}.spice").write_text(forced_deck(pdk, name, current, f, div))
        decks.append({"id": uid, "deck": f"{uid}.spice", "outputs": ["out.raw"],
                      "timeout_s": 3500})
    request = {
        "backend": "batch",
        "models": {"pdk": "sky130A"},
        "decks": decks,
        "options": {"ngspice_init": spiceinit, "max_workers": min(len(decks), 16)},
        "batch": {"image_profile": "simlong", "job_timeout_s": 7150, "max_job_seconds": 7200},
    }
    (directory / "request.json").write_text(json.dumps(request, indent=2) + "\n")


def measure_unit(w: dict, name: str, current: float, f: float) -> dict:
    """Figures of one forced run over its last window, and how much the
    window before it differs."""
    fixture = fixtures.FIXTURES[name]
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
        t=t, vd=w["vd"], im=im, clk=w["clock"], charge=w["charge"], vdd=1.8,
        t_end=end, tmax=period))[-WINDOW:]
    out["vpp_v"] = math.fsum(r["vpp"] for r in rows) / len(rows)
    rises, falls = measure.clock_edges(t, w["clock"], 1.8)
    rises = [r for r in rises if r >= end - WINDOW * period]
    duties = []
    for a, b in zip(rises, rises[1:]):
        between = [x for x in falls if a < x < b]
        if len(between) != 1:
            raise ValueError("the clock does not toggle once per source period")
        duties.append((between[0] - a) / (b - a))
    if len(duties) < WINDOW - 2:
        raise ValueError(f"only {len(duties)} clock cycles in the window")
    out["duty_min"], out["duty_max"] = min(duties), max(duties)
    tail = t.index(next(x for x in t if x >= end - WINDOW * period))
    out["clk_low_v"], out["clk_high_v"] = min(w["clock"][tail:]), max(w["clock"][tail:])
    return out


def around_root(units: list[dict], r_m: float) -> list[dict]:
    """The :data:`NEAREST` units about the current where ``R_port`` falls
    through ``r_m``; all of them when the grid is no larger or has no root
    (the solver then reports that)."""
    pts = sorted(units, key=lambda u: u["current_a"])
    if len(pts) <= NEAREST:
        return pts
    for k in range(len(pts) - 1):
        if pts[k]["r_port_ohm"] >= r_m > pts[k + 1]["r_port_ohm"]:
            lo = min(max(0, k + 1 - NEAREST // 2), len(pts) - NEAREST)
            return pts[lo:lo + NEAREST]
    return pts


def solve(name: str, units: list[dict]) -> dict:
    """The orbit of one crystal at one step from its current grid."""
    fixture = fixtures.FIXTURES[name]
    units = around_root(units, fixture.r_m)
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


def intervals(name: str, coarse: dict, fine: dict) -> dict:
    """Settled-value intervals from the halved-step pair of orbits, and the
    pair's agreement against spec section 4."""
    fixture = fixtures.FIXTURES[name]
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
        "frequency": verdicts.grade_interval(
            out["frequency_error_ppm"], floor=-100.0, ceiling=100.0),
        "drive": verdicts.grade_interval(out["drive_w"], ceiling=100e-6),
        "duty": verdicts.grade_interval(duty, floor=0.45, ceiling=0.55),
    }
    if name == "S":  # spec section 2: S is used for FREQ only
        verdict = {"frequency": verdict["frequency"]}
    else:
        verdict["i_act"] = verdicts.grade_interval(
            out["i_supply_a"], ceiling=600e-6 if name == "N" else 1.2e-3)
    if not pair["agrees"]:
        verdict = dict.fromkeys(verdict, "incomplete")
    return {"interval": out, "pair": pair, "verdict": verdict}


def collect(grid: str, directory: Path) -> dict:
    units = {}
    ids = unit_ids(grid)
    for uid, (name, current, f, _) in ids.items():
        try:
            raw = run.read_raw(run.unit_dir(directory / "out", uid) / "out.raw")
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
            entry.update(intervals(name, solved[keys[0]], solved[keys[1]]))
        result["crystals"][name] = entry
    return result


def start_times(rows: list[dict], reference: dict, hold: int = 32) -> dict:
    """Spec section 4 "Startup" against the settled-value intervals."""
    refs = {"vpp": reference["vpp_v"], "irms": reference["irms_a"]}
    lo, hi = (verdicts.first_hold(rows, "vpp", 0.9 * v, hold) for v in refs["vpp"])
    earliest, latest = verdicts.settled_time_bounds(rows, refs, 0.01)
    last = rows[-hold:]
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


#: Settled ``CLK_OUT`` periods spec section 5 takes ``f_out`` from.
CLOCK_PERIODS = 256


def tail_clock(t: list[float], clk: list[float], vdd: float, div: int,
               periods: int = CLOCK_PERIODS) -> dict:
    """Frequency and duty of the last ``periods`` whole clock periods of a
    transient. ``frequency_step_corrected_hz`` removes the trapezoidal shift
    ``-(2*pi/div)^2/12``. It is a cross-check on the orbit, not a bound."""
    rises, falls = measure.clock_edges(t, clk, vdd)
    if len(rises) <= periods:
        return {"periods": max(0, len(rises) - 1), "error": "too few clock periods"}
    rises = rises[-periods - 1:]
    duties = []
    for a, b in zip(rises, rises[1:]):
        between = [x for x in falls if a < x < b]
        if len(between) != 1:
            return {"periods": periods, "error": "the clock does not toggle once per period"}
        duties.append((between[0] - a) / (b - a))
    f = periods / (rises[-1] - rises[0])
    return {"periods": periods, "window_s": [rises[0], rises[-1]], "frequency_hz": f,
            "frequency_step_corrected_hz": f * (1.0 + (2.0 * math.pi / div) ** 2 / 12.0),
            "duty_min": min(duties), "duty_max": max(duties)}


def start(uid: str, directory: Path, record: Path) -> dict:
    name, esr, div, _, _ = run.TRANSIENTS[uid]
    w = run.waveforms(directory / "out", uid)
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
    reference = json.loads(orbit_path.read_text())["crystals"][name]["interval"]
    result["tail_clock"] = tail_clock(w.t, w.clk, w.vdd, div)
    result.update(start_times(rows, reference))
    result["verdict"] = grade_start(name, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("decks", "collect", "start"))
    parser.add_argument("name")
    parser.add_argument("directory", type=Path)
    parser.add_argument("record", type=Path, nargs="?")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.action == "decks":
        write_decks(args.name, args.directory)
        return 0
    if args.action == "collect":
        data = collect(args.name, args.directory)
        path = args.record / ("orbit.json" if args.name == "nh" else f"orbit-{args.name}.json")
    else:
        data = start(args.name, args.directory, args.record)
        path = args.record / f"start-{args.name}.json"
    data["provenance"] = run.provenance(args.directory, args.report)
    run.dump(path, data)
    if args.action == "collect" and any("error" in unit for unit in data["units"].values()):
        print(f"Some orbit units could not be measured. See {path}.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
