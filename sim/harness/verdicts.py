"""Transient verdicts: oscillation, settling, halved step and the graded rows.

BLOCK-SPECIFIC. Pure functions over sample lists. One transient is one
:class:`Waveforms`; :func:`analyze` turns it into numbers and
:func:`evaluate` grades it against a second run at half the maximum step.
Limits and step bounds are explicit inputs with no defaults: this block's
target table is not ratified, and nothing here may stand in for it.

Verdicts are ``pass``, ``fail`` or ``incomplete``. A row passes or fails only
when the oscillator is shown to be oscillating, both runs cover their whole
window and pass the settling check, the halved-step run exists, is really
halved and agrees within the row's bound. Anything else is ``incomplete``.

:func:`evaluate` grades point values behind a settling *screen*; it does not
meet spec section 4 "Settled values". Settled figures are graded as intervals
(:func:`grade_interval`), solved by ``orbit.py``.

**Settling** (:func:`settling`) compares four consecutive sub-windows of the
final record. Two adjacent windows that agree are not enough: a slow
exponential changes very little per window while still having far to go, so
a one-directional drift is extrapolated to its end, and one that is not
visibly decaying is unsettled. A finite record cannot see a drift smaller
than ``floor`` per sub-window; that is the check's resolution.

**Supply current** is never taken from the exported current samples, which
alias anything finer than the export grid. The simulator integrates the feed
current on its own time steps (:func:`charge_integrator_lines`) and the mean
is the charge difference between two exported samples divided by their time
difference. Without the charge vector the row is ``incomplete``.

The drift extrapolation, per-cycle envelope, hold rule and interval ceiling
follow ``sim/harness/dut.py`` in 2AMLogic/gf180-oscillator (Apache-2.0) at
commit bae034a9d32c5af6f27b270c9798ac831cbe4b53. The charge-based current,
the halved-step verdict and the unresolved-drift rule are new here.
"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from itertools import pairwise

from . import measure

#: Sub-windows the settling check compares.
SUB_WINDOWS = 4
#: Largest ratio of successive drift steps that counts as visibly decaying.
#: Near 1 the ratio cannot be read reliably and the extrapolation, which grows
#: as ``q/(1-q)``, would understate what is left.
MAX_DECAY_RATIO = 0.9
#: Graded rows.
ROWS = ("startup", "drive", "duty", "frequency", "supply_current")


@dataclass(frozen=True)
class Limits:
    """What the rows are graded against."""

    t_start_max_s: float  # swing reaches 90 % of its settled value by then
    p_xtal_max_w: float
    duty_min: float
    duty_max: float
    f_target_hz: float
    pull_ppm_max: float
    i_supply_max_a: float


@dataclass(frozen=True)
class StepBounds:
    """Largest accepted change of each row when the maximum step is halved."""

    t_start_rel: float
    p_xtal_rel: float
    duty_abs: float
    frequency_ppm: float
    i_supply_rel: float


@dataclass(frozen=True)
class Settings:
    """How a record is windowed and when it counts as oscillating / settled."""

    min_irms_a: float  # motional RMS below this is not an oscillation
    amplitude_band: float  # relative remaining drift of amplitude and current
    period_band_ppm: float  # remaining drift of the period
    cycles_per_window: int = 128
    hold_cycles: int = 32
    floor: float = 1e-6  # relative change per sub-window taken as flat


@dataclass(frozen=True)
class Waveforms:
    """One transient. ``vd`` is V(XIN)-V(XOUT), ``im`` the motional current,
    ``clk`` the clock output, ``charge`` the solver-integrated feed charge in
    coulombs (``None`` if the deck did not export it). ``t_end`` is the time
    the deck asked for and ``tmax`` its maximum integration step. ``t = 0``
    is the moment of enable: the start-up time is counted from it."""

    t: list[float]
    vd: list[float]
    im: list[float]
    clk: list[float]
    charge: list[float] | None
    vdd: float
    t_end: float
    tmax: float


def charge_integrator_lines(source: str = "VDD", node: str = "qsupply") -> list[str]:
    """Deck cards that integrate the current delivered by voltage source
    ``source`` on the solver's own steps; export ``v(<node>)``."""
    return [
        f"Bqi {node}_i 0 V = -i({source})",
        f"Aqi {node}_i {node} {node}_int",
        f".model {node}_int int(gain=1.0 out_ic=0.0 out_lower_limit=-1e30 "
        "out_upper_limit=1e30 limit_range=1e-12)",
    ]


def _mean(values: list[float]) -> float:
    return math.fsum(values) / len(values)


def record_problem(t, signals, t_end: float) -> str | None:
    """Check that the sampled signals share a finite, increasing, full time axis."""
    if len(t) < 2 or any(len(c) != len(t) for c in signals):
        return "empty or ragged record"
    if not all(math.isfinite(v) for c in (t, *signals) for v in c):
        return "non-finite sample"
    if any(b <= a for a, b in pairwise(t)):
        return "time does not increase"
    if t[-1] < t_end * (1.0 - 1e-9):
        return f"record ends at {t[-1]:.6g} s, short of the {t_end:.6g} s asked for"
    return None


def settling(values: list[float], band: float, floor: float = 1e-6) -> dict:
    """Is a per-cycle quantity within ``band`` (relative) of where it is going?

    ``values`` is split into :data:`SUB_WINDOWS` equal parts. Changes between
    their means smaller than ``floor`` are flat. A drift in one direction must
    be visibly decaying and its geometric extrapolation must stay within
    ``band``; any other variation must be within ``band`` at twice its size.
    """
    n = len(values) // SUB_WINDOWS
    if n < 1:
        return {"settled": False, "remaining": None, "reason": "record too short"}
    values = values[-SUB_WINDOWS * n:]
    means = [_mean(values[i * n:(i + 1) * n]) for i in range(SUB_WINDOWS)]
    scale = abs(means[-1])
    if scale == 0.0:
        return {"settled": False, "remaining": None, "reason": "zero mean"}
    steps = [(b - a) / scale for a, b in pairwise(means)]
    largest = max(abs(d) for d in steps)
    d1, d2, d3 = steps
    if largest <= floor:
        remaining = largest
    elif d2 * d3 > 0.0:
        # The slower of the two observed ratios, when all three agree in sign.
        q = abs(d3 / d2)
        if d1 * d2 > 0.0:
            q = max(q, abs(d2 / d1))
        if q > MAX_DECAY_RATIO:
            return {"settled": False, "remaining": None, "reason": "drift that is not decaying"}
        remaining = abs(d3) * q / (1.0 - q)
        # The last step itself must also be small against the band.
        remaining = max(remaining, abs(d3))
    else:
        remaining = 2.0 * largest
    settled = remaining <= band
    return {"settled": settled, "remaining": remaining,
            "reason": "" if settled else f"remaining drift {remaining:.3g} exceeds {band:.3g}"}


def _peak(t: list[float], y: list[float], i: int, high: bool) -> float:
    """Extreme of the parabola through sample ``i`` and its neighbours."""
    if not 0 < i < len(y) - 1:
        return y[i]
    h0, h1 = t[i] - t[i - 1], t[i + 1] - t[i]
    d0, d1 = (y[i] - y[i - 1]) / h0, (y[i + 1] - y[i]) / h1
    curvature = (d1 - d0) / (h0 + h1)
    if curvature == 0.0 or (curvature > 0.0) == high:
        return y[i]
    dt = -(h0 + d0 / curvature) / 2.0
    if not -h0 <= dt <= h1:
        return y[i]
    ta = dt + h0
    return y[i - 1] + d0 * ta + curvature * ta * (ta - h0)


def cycles(w: Waveforms) -> list[dict]:
    """Whole motional-current cycles with period, current RMS and swing."""
    rows = []
    for ta, tb, irms in measure.cycle_rms_windows(w.t, w.im):
        k0, k1 = bisect_left(w.t, ta), bisect_right(w.t, tb)
        if k1 - k0 < 8:
            continue
        hi = _peak(w.t, w.vd, max(range(k0, k1), key=w.vd.__getitem__), True)
        lo = _peak(w.t, w.vd, min(range(k0, k1), key=w.vd.__getitem__), False)
        rows.append({"t_start": ta, "t_end": tb, "period": tb - ta, "irms": irms, "vpp": hi - lo})
    return rows


def first_hold(rows: list[dict], key: str, threshold: float, hold: int) -> float | None:
    """End of the first cycle reaching ``threshold`` and staying there for the
    next ``hold`` cycles; ``None`` when the record cannot show it."""
    run = 0
    for k, row in enumerate(rows):
        run = run + 1 if row[key] >= threshold else 0
        if run == hold + 1:
            return rows[k - hold]["t_end"]
    return None


def oscillation_state(rows: list[dict], settings: Settings) -> str:
    """``oscillating``, ``not_oscillating`` or ``undetermined`` (small but
    still growing: the record is too short to say)."""
    if len(rows) < 2 * settings.hold_cycles:
        # A trace that died or never moved has few or no zero crossings.
        small = all(r["irms"] < settings.min_irms_a for r in rows[-settings.hold_cycles:])
        return "not_oscillating" if small else "undetermined"
    early = _mean([r["irms"] for r in rows[:settings.hold_cycles]])
    late = _mean([r["irms"] for r in rows[-settings.hold_cycles:]])
    if late >= settings.min_irms_a:
        return "oscillating" if late >= early * (1.0 - settings.amplitude_band) else "undetermined"
    return "undetermined" if late > early * (1.0 + settings.floor) else "not_oscillating"


def supply_current(w: Waveforms, t0: float, t1: float) -> dict:
    """Mean feed current between the first sample at or after ``t0`` and the
    last at or before ``t1``, from the solver-integrated charge. ``lo`` /
    ``hi`` allow for a window that is not a whole number of current periods."""
    if w.charge is None:
        raise ValueError("no solver-integrated charge: exported current samples can alias")
    a, b = bisect_left(w.t, t0), bisect_right(w.t, t1) - 1
    if b - a < 2:
        raise ValueError("supply-current window holds too few samples")
    span = w.t[b] - w.t[a]
    mean = (w.charge[b] - w.charge[a]) / span
    residual = [w.charge[k] - w.charge[a] - mean * (w.t[k] - w.t[a]) for k in range(a, b + 1)]
    half = (max(residual) - min(residual)) / span
    return {"mean": mean, "lo": mean - half, "hi": mean + half}


def analyze(w: Waveforms, fixture, settings: Settings,
            rows: list[dict] | None = None) -> dict:
    """Measure one transient. ``status`` is ``ok``, ``not_oscillating`` or
    ``incomplete``; ``values`` and ``settled`` are present only for ``ok``.
    ``rows`` is ``cycles(w)`` if the caller already has it; the record is
    validated either way."""
    signals = [w.vd, w.im, w.clk] + ([] if w.charge is None else [w.charge])
    problem = record_problem(w.t, signals, w.t_end)
    if problem:
        return {"status": "incomplete", "reason": problem}
    if rows is None:
        rows = cycles(w)
    state = oscillation_state(rows, settings)
    if state != "oscillating":
        status = "not_oscillating" if state == "not_oscillating" else "incomplete"
        return {"status": status, "reason": "the record shows no sustained oscillation"}
    count = SUB_WINDOWS * settings.cycles_per_window
    if len(rows) < count:
        return {"status": "incomplete", "reason": f"need {count} whole cycles, have {len(rows)}"}
    window = rows[-count:]
    t0, t1 = window[0]["t_start"], window[-1]["t_end"]

    checks = {
        key: settling([r[key] for r in window], settings.amplitude_band, settings.floor)
        for key in ("vpp", "irms")
    }
    checks["period"] = settling(
        [r["period"] for r in window], settings.period_band_ppm * 1e-6, settings.floor
    )
    values: dict = {row: None for row in ROWS}
    notes: dict[str, str] = {}

    elapsed = math.fsum(r["period"] for r in window)
    i_rms = math.sqrt(math.fsum(r["irms"] ** 2 * r["period"] for r in window) / elapsed)
    values["drive"] = measure.drive_power(i_rms, fixture.r_m)

    settled_vpp = _mean([r["vpp"] for r in window])
    values["startup"] = first_hold(rows, "vpp", 0.9 * settled_vpp, settings.hold_cycles)
    if values["startup"] is None:
        notes["startup"] = "the record does not show the swing reaching 90 %"

    rises, falls = measure.clock_edges(w.t, w.clk, w.vdd)
    inside = [r for r in rises if t0 <= r <= t1]
    duties = []
    for ra, rb in pairwise(inside):
        between = falls[bisect_right(falls, ra):bisect_left(falls, rb)]
        duties.append((between[0] - ra) / (rb - ra) if len(between) == 1 else None)
    # The clock must follow the crystal cycle for cycle.
    if not duties or None in duties or abs(len(duties) - count) > 2:
        notes["duty"] = notes["frequency"] = "the clock does not toggle once per crystal cycle"
    else:
        values["duty"] = _mean(duties)
        values["duty_min"], values["duty_max"] = min(duties), max(duties)
        values["frequency"] = (len(inside) - 1) / (inside[-1] - inside[0])

    try:
        current = supply_current(w, t0, t1)
        parts = [
            supply_current(w, window[i]["t_start"],
                           window[i + settings.cycles_per_window - 1]["t_end"])["mean"]
            for i in range(0, count, settings.cycles_per_window)
        ]
    except ValueError as exc:
        notes["supply_current"] = str(exc)
    else:
        values["supply_current"] = current["mean"]
        values["supply_current_lo"], values["supply_current_hi"] = current["lo"], current["hi"]
        checks["supply_current"] = settling(parts, settings.amplitude_band, settings.floor)

    unsettled = [f"{key}: {c['reason']}" for key, c in checks.items() if not c["settled"]]
    return {"status": "ok", "reason": "", "values": values, "notes": notes, "checks": checks,
            "settled": not unsettled, "unsettled": unsettled}


def _step_change(row: str, value: float, half: float, bounds: StepBounds) -> tuple[float, float]:
    """``(observed change, bound)`` of one row between the two runs."""
    if row == "duty":
        return abs(value - half), bounds.duty_abs
    if row == "frequency":
        return abs(value / half - 1.0) * 1e6, bounds.frequency_ppm
    bound = {"startup": bounds.t_start_rel, "drive": bounds.p_xtal_rel,
             "supply_current": bounds.i_supply_rel}[row]
    return (abs(value - half) / abs(half) if half else math.inf), bound


def _grade(row: str, values: dict, limits: Limits) -> str:
    value = values[row]
    if row == "startup":
        return "pass" if value <= limits.t_start_max_s else "fail"
    if row == "drive":
        return "pass" if value <= limits.p_xtal_max_w else "fail"
    if row == "duty":
        inside = limits.duty_min <= values["duty_min"] and values["duty_max"] <= limits.duty_max
        return "pass" if inside else "fail"
    if row == "frequency":
        pull = abs(value / limits.f_target_hz - 1.0) * 1e6
        return "pass" if pull <= limits.pull_ppm_max else "fail"
    if values["supply_current_hi"] <= limits.i_supply_max_a:
        return "pass"
    return "fail" if values["supply_current_lo"] > limits.i_supply_max_a else "incomplete"


def evaluate(
    run: Waveforms,
    half_run: Waveforms | None,
    fixture,
    limits: Limits,
    bounds: StepBounds,
    settings: Settings,
) -> dict:
    """Grade ``run`` (the row values are its own), requiring ``half_run`` at
    half the maximum step or less to confirm every row."""
    base = analyze(run, fixture, settings)
    half = None if half_run is None else analyze(half_run, fixture, settings)

    blocked = ""
    if half_run is None:
        blocked = "no halved-step comparison"
    elif not half_run.tmax <= 0.5 * run.tmax * (1.0 + 1e-9):
        blocked = "the comparison run's maximum step is not halved"
    elif half["status"] != base["status"]:
        blocked = f"halved-step run is {half['status']}, this one is {base['status']}"

    rows = {row: {"verdict": "incomplete", "value": None, "half_value": None,
                  "change": None, "reason": blocked} for row in ROWS}
    result = {"status": base["status"], "rows": rows, "run": base, "half": half}

    if base["status"] != "ok":
        for row in rows.values():
            row["reason"] = blocked or base["reason"]
        # Measured decay is a failure to start, never a pass of any row.
        if base["status"] == "not_oscillating":
            rows["startup"].update(verdict="fail", reason="not oscillating")
        return result

    for name, row in rows.items():
        row["value"] = base["values"][name]
        if half is not None and half["status"] == "ok":
            row["half_value"] = half["values"][name]
        if blocked:
            continue
        note = base["notes"].get(name) or half["notes"].get(name)
        unsettled = base["unsettled"] + half["unsettled"]
        if unsettled:
            row["reason"] = "not settled: " + "; ".join(unsettled)
        elif note or row["value"] is None or row["half_value"] is None:
            row["reason"] = note or "not measured in both runs"
        else:
            change, bound = _step_change(name, row["value"], row["half_value"], bounds)
            row["change"] = change
            if not change <= bound:
                row["reason"] = f"halved step changes it by {change:.3g}, bound {bound:.3g}"
                continue
            row["verdict"] = _grade(name, base["values"], limits)
            # A limit verdict must be the same at both steps.
            if row["verdict"] != _grade(name, half["values"], limits):
                row["verdict"] = "incomplete"
                row["reason"] = "the two steps fall on different sides of the limit"
    return result


# -- Settled values as intervals (spec section 4) --------------------------
#
# ``settling`` above is a screen, not a bound: it extrapolates the drift it can
# see, so a small slow mode under a fast one is reported as almost nothing
# left. It does not qualify as section 4's "justified bound on the remaining
# change". The functions below take the interval as given (from
# ``orbit.py``), or derive one from a stated slowest time constant.


def grade_interval(value: list[float], floor: float | None = None,
                   ceiling: float | None = None) -> str:
    """Section 4: passes only if the whole interval meets the limits, fails
    only if the whole interval misses one, otherwise ``incomplete``."""
    lo, hi = value
    if (floor is not None and hi < floor) or (ceiling is not None and lo > ceiling):
        return "fail"
    if (floor is None or lo >= floor) and (ceiling is None or hi <= ceiling):
        return "pass"
    return "incomplete"


def frequency_error_ppm(f: list[float], f_target: float) -> list[float]:
    """Signed interval of the frequency error, ppm."""
    return [(x / f_target - 1.0) * 1e6 for x in f]


def tail_interval(t: list[float], y: list[float], tau_max: float,
                  span: float) -> list[float]:
    """Interval holding the settled value of a trace whose remaining approach
    is a sum of same-sign exponentials, none slower than ``tau_max``.

    For such a sum the change over the last ``span`` seconds is at least
    ``exp(span/tau_max) - 1`` times what is still to come, so the settled
    value lies between the last sample and that bound beyond it. The bound is
    only as good as the two assumptions, which the trace cannot prove."""
    if not (tau_max > 0 and 0 < span <= t[-1] - t[0]):
        raise ValueError("need tau_max > 0 and a span inside the record")
    k = max(0, bisect_right(t, t[-1] - span) - 1)
    change = y[-1] - y[k]
    beyond = change / math.expm1((t[-1] - t[k]) / tau_max)
    return sorted([y[-1], y[-1] + beyond])


def settled_time(rows: list[dict], references: dict, band: float) -> float | None:
    """Earliest cycle after which settling is guaranteed by the references."""
    return settled_time_bounds(rows, references, band)[1]


def settled_time_bounds(rows: list[dict], references: dict,
                        band: float) -> tuple[float | None, float | None]:
    """Return the first cycle ends from which settling is possible and guaranteed.

    Each quantity must stay within ``band`` of a single steady value for the
    whole suffix. A bound is ``None`` when no such suffix exists in the record.
    """
    if not 0.0 <= band < 1.0:
        raise ValueError("settling band must be in [0, 1)")
    below, above = 1.0 - band, 1.0 + band
    earliest = latest = None
    suffix = {key: (math.inf, -math.inf) for key in references}
    for row in reversed(rows):
        guaranteed = possible = True
        for key, (lo, hi) in references.items():
            low, high = suffix[key]
            low, high = min(low, row[key]), max(high, row[key])
            suffix[key] = low, high
            guaranteed &= hi * below <= low and high <= lo * above
            possible &= max(lo, high / above) <= min(hi, low / below)
        if guaranteed:
            latest = row["t_end"]
        elif not possible:
            break
        earliest = row["t_end"]
    return earliest, latest
