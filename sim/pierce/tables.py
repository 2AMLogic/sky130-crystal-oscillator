#!/usr/bin/env python3
"""Markdown tables of one record directory: ``tables.py RECORD_DIR``.

Every number is read from the JSON files ``run.py collect`` wrote there.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run  # noqa: E402


def headroom(data: dict) -> str:
    """One row per stacked branch. ``slack`` is what a device has left,
    ``|vds| - |vdsat|``; the branch's smallest one is what limits it."""
    out = ["| Flavour | T (°C) | Branch | I (µA) | Top: \\|vgs\\| / \\|vds\\| / \\|vdsat\\| (V) "
           "| Bottom: \\|vgs\\| / \\|vds\\| / \\|vdsat\\| (V) | Smallest slack (V) |",
           "|---|---:|---|---:|---|---|---:|"]
    for flavour in ("01v8", "lvt"):
        for temp in (-40, 125):
            point = data["headroom"][f"{flavour}_ss_{temp}"]
            for branch, (top, bottom) in run.BRANCHES.items():
                cells, slack = [], []
                for name in (top, bottom):
                    m = point["mos"][name]
                    vgs, vds, vdsat = (abs(m[k]) for k in ("vgs", "vds", "vdsat"))
                    cells.append(f"{vgs:.3f} / {vds:.3f} / {vdsat:.3f}")
                    slack.append(vds - vdsat)
                current = abs(point["mos"][bottom]["id"]) * 1e6
                out.append(
                    f"| `{flavour}` | {temp} | {branch} | {current:.3g} | {cells[0]} "
                    f"| {cells[1]} | {min(slack):+.3f} |")
    return "\n".join(out)


def nodes(data: dict) -> str:
    names = ["-i(vdd)", "v(xin)", *(f"v(x1.{n})" for n in run.OP_NODES)]
    keys = list(data["headroom"])
    out = ["| Quantity | " + " | ".join(f"`{k}`" for k in keys) + " |",
           "|---|" + "---:|" * len(keys)]
    for name in names:
        out.append(f"| `{name}` | " + " | ".join(
            f"{data['headroom'][k]['nodes'][name]:.4g}" for k in keys) + " |")
    return "\n".join(out)


def disabled(data: dict) -> str:
    out = ["| Process | T (°C) | VDD (V) | I(VDD) (nA) | V(XIN) (V) | V(XOUT) (V) |",
           "|---|---:|---:|---:|---:|---:|"]
    for key, row in data["disabled"].items():
        process, temp, vdd = key.split("_")
        out.append(f"| {process} | {temp} | {vdd} | {row['i_vdd_a'] * 1e9:.4g} "
                   f"| {row['v_xin']:.2g} | {row['v_xout']:.2g} |")
    return "\n".join(out)


def negative_resistance(data: dict) -> str:
    rows = {(r["crystal"], r["process"], r["temp_c"], r["vdd"]): r for r in data["rows"]}
    out = ["| Process | T (°C) | VDD (V) | N: R_neg (Ω) | N: ratio | H: R_neg (Ω) | H: ratio |",
           "|---|---:|---:|---:|---:|---:|---:|"]
    for process, temp, vdd in run.POINTS:
        cells = []
        for crystal in ("N", "H"):
            r = rows[(crystal, process, temp, vdd)]
            if r["r_neg_ohm"] is None:
                cells += ["no root", "—"]
            else:
                cells += [f"{r['r_neg_ohm']:.0f}", f"{r['ratio']:.2f}"]
        out.append(f"| {process} | {temp} | {vdd:.2f} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def point_key(point: tuple) -> str:
    return run.point_id(*point)


def enabled_headroom(data: dict, base: dict) -> str:
    """Sense-stage slack at every point, on this netlist and on ``base``."""
    out = ["| Process | T (°C) | VDD (V) | V(sense) (V) | `xmsensp` (V) | `xmsensn` (V) "
           "| baseline `xmsensp` (V) | baseline `xmsensn` (V) |",
           "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for point in run.POINTS:
        new, old = (d["enabled"][point_key(point)] for d in (data, base))
        cells = [f"{new['nodes']['v(x1.sense)']:.3f}"]
        cells += [f"{run.slack(x['mos'][n]):+.3f}" for x in (new, old)
                  for n in ("xmsensp", "xmsensn")]
        out.append(f"| {point[0]} | {point[1]} | {point[2]:.2f} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def branch_comparison(data: dict, base: dict) -> str:
    """Smallest slack of each branch over the points, on both netlists.
    ``new misses`` counts points negative here and not negative on ``base``."""
    out = ["| Branch | Smallest slack (V) | Points negative | baseline smallest (V) "
           "| baseline points negative | New misses |",
           "|---|---:|---:|---:|---:|---:|"]
    for branch in run.BRANCHES:
        new, old = ([d["enabled"][point_key(p)]["branch_slack_v"][branch] for p in run.POINTS]
                    for d in (data, base))
        misses = sum(1 for a, b in zip(new, old) if a < 0 <= b)
        out.append(f"| {branch} | {min(new):+.3f} | {sum(v < 0 for v in new)} | {min(old):+.3f} "
                   f"| {sum(v < 0 for v in old)} | {misses} |")
    return "\n".join(out)


def clock(data: list[dict]) -> str:
    out = ["| Process | T (°C) | VDD (V) | Max step | Crystal / clock cycles | One per cycle "
           "| Duty mean (min to max) (%) | Low, highest (V) | High, lowest (V) "
           "| CLK min / max (V) | I_m rms (mA), change |",
           "|---|---:|---:|---|---|---|---|---:|---:|---|---|"]
    for r in (row for d in data for row in d["rows"]):
        cells = [r["process"], str(r["temp_c"]), f"{r['vdd']:.2f}", r["max_step_periods"],
                 f"{r['xtal_cycles']} / {r['clock_cycles']}",
                 "yes" if r["one_per_cycle"] else "**no**"]
        if "duty_mean" in r:
            cells += [f"{r['duty_mean'] * 100:.2f} ({r['duty_min'] * 100:.2f} to "
                      f"{r['duty_max'] * 100:.2f})", f"{r['low_level_max_v']:.3f}",
                      f"{r['high_level_min_v']:.3f}"]
        else:
            cells += ["—", "—", "—"]
        cells.append(f"{r['clk_min_v']:.3f} / {r['clk_max_v']:.3f}")
        cells.append(f"{r['im_rms_a'] * 1e3:.3f}, {r['im_rms_change_rel'] * 100:+.2f} %"
                     if "im_rms_a" in r else "—")
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def _span(value, scale: float, digits: int) -> str:
    """An interval as ``lo to hi``; ``—`` for a missing bound."""
    return " to ".join("—" if v is None else f"{v * scale:.{digits}f}" for v in value)


def orbit_pairs(data: list[dict]) -> str:
    """Both timesteps of every orbit and how far apart they are."""
    out = ["| Crystal | Quantity | T/200 | T/400 | Difference |", "|---|---|---:|---:|---:|"]
    for name, entry in (item for d in data for item in d["crystals"].items()):
        steps = [entry["orbit"].get(k, {"error": "not run"}) for k in ("T/200", "T/400")]
        if any("error" in s for s in steps):
            out.append(f"| {name} | **incomplete** | "
                       + " | ".join(s.get("error", "solved") for s in steps) + " | — |")
            continue
        coarse, fine = steps
        pair = entry["pair"]
        for label, key, scale, fmt, delta in (
                ("Frequency (Hz)", "frequency_hz", 1.0, ".2f", f"{pair['frequency_ppm']:.3f} ppm"),
                ("Motional current, peak (µA)", "current_a", 1e6, ".2f",
                 f"{pair['current_rel'] * 100:.3f} %"),
                ("Drive power (µW)", "drive_w", 1e6, ".4f", f"{pair['drive_rel'] * 100:.3f} %"),
                ("Supply current (µA)", "i_supply_a", 1e6, ".2f",
                 f"{pair['i_supply_rel'] * 100:.3f} %")):
            out.append(f"| {name} | {label} | {coarse[key] * scale:{fmt}} "
                       f"| {fine[key] * scale:{fmt}} | {delta} |")
    return "\n".join(out)


def orbit_intervals(data: list[dict]) -> str:
    out = ["| Crystal | Quantity | Settled interval | Verdict |", "|---|---|---:|---|"]
    for name, entry in (item for d in data for item in d["crystals"].items()):
        if "interval" not in entry:
            out.append(f"| {name} | all | — | incomplete |")
            continue
        for label, key, scale, digits, row in (
                ("Frequency (Hz)", "frequency_hz", 1.0, 1, None),
                ("Frequency error (ppm)", "frequency_error_ppm", 1.0, 2, "frequency"),
                ("Motional current, peak (µA)", "motional_current_peak_a", 1e6, 2, None),
                ("Drive power (µW)", "drive_w", 1e6, 4, "drive"),
                ("Supply current (µA)", "i_supply_a", 1e6, 2, "i_act"),
                ("Differential swing (V p-p)", "vpp_v", 1.0, 4, None),
                ("Duty, shortest cycle (%)", "duty_min", 100.0, 2, "duty"),
                ("Duty, longest cycle (%)", "duty_max", 100.0, 2, "duty")):
            out.append(f"| {name} | {label} | {_span(entry['interval'][key], scale, digits)} "
                       f"| {entry['verdict'].get(row, '—')} |")
    out.append("")
    for name, entry in (item for d in data for item in d["crystals"].items()):
        if "interval" not in entry:
            continue
        reached = entry["reached"]
        basis = "no trace given" if reached is None else (
            f"`{reached['source']}` "
            f"{'arrives at it' if reached['arrives'] else 'does not show that it arrives at it'}")
        out.append(f"- {name}, orbit reached after enable: {basis}.")
    return "\n".join(out)


def startup(data: list[dict]) -> str:
    """Nominal start-up transients against the orbit intervals."""
    out = ["| Unit | Max step | 90 % swing (ms) | Settled within 1 % (ms) | Record (ms) "
           "| Tail swing (V p-p) | Tail I_m rms (µA) | START |",
           "|---|---|---:|---:|---:|---:|---:|---|"]
    for r in data:
        out.append(
            f"| `{r['unit']}` | {r['max_step_periods']} | {_span(r['t90_s'], 1e3, 3)} "
            f"| {_span([r['t_settled_earliest_s'], r['t_settled_s']], 1e3, 3)} "
            f"| {r['record_end_s'] * 1e3:.2f} | {_span([r['tail_vpp_v']], 1.0, 4)} "
            f"| {_span([r['tail_irms_a']], 1e6, 2)} "
            f"| {'— (FREQ only)' if r['crystal'] == 'S' else r['verdict']} |")
    out += ["", "| Unit | `CLK_OUT` periods / crystal cycles | Periods after settled "
            "| f raw (Hz) | f, step shift removed (Hz) | Duty, single cycles (%) "
            "| One rise per crystal cycle |",
            "|---|---:|---:|---:|---:|---:|---|"]
    for r in data:
        tail = r["clock_tail"]
        if not tail["complete"]:
            out.append(f"| `{r['unit']}` | {tail['periods']} (incomplete) | — | — | — | — | — |")
            continue
        after = r["clock_periods_after_settled"]
        out.append(
            f"| `{r['unit']}` | {tail['periods']} / {tail['xtal_cycles']} "
            f"| {'—' if after is None else after} | {tail['f_raw_hz']:.1f} "
            f"| {tail['f_step_corrected_hz']:.1f} "
            f"| {_span([tail['duty_min'], tail['duty_max']], 100.0, 2)} "
            f"| {'yes' if tail['one_per_cycle'] else '**no**'} |")
    return "\n".join(out)


def high_esr(data: list[dict]) -> str:
    out = ["| Unit | ESR (Ω) | State | Record (ms) | Tail I_m peak (A) | Tail CLK swing (V) |",
           "|---|---:|---|---:|---:|---:|"]
    for r in data:
        out.append(f"| `{r['unit']}` | {r['esr_ohm']:.2f} | {r['state']} "
                   f"| {r['record_end_s'] * 1e3:.2f} | {r['tail_im_peak_a']:.3g} "
                   f"| {r['tail_clk_swing_v']:.3g} |")
    return "\n".join(out)


def main() -> int:
    record = Path(sys.argv[1])
    op = record / "op.json"
    if op.is_file():
        data = json.loads(op.read_text())
        print(headroom(data), nodes(data), disabled(data), sep="\n\n")
        base = record / "op-base.json"
        if base.is_file():
            old = json.loads(base.read_text())
            print()
            print(enabled_headroom(data, old), branch_comparison(data, old), sep="\n\n")
    neg = record / "neg.json"
    if neg.is_file():
        print()
        print(negative_resistance(json.loads(neg.read_text())))
    clocks = [json.loads(p.read_text()) for p in sorted(record.glob("clk-*.json"))]
    if clocks:
        print()
        print(clock(clocks))
    orbits = [json.loads(p.read_text()) for p in sorted(record.glob("orbit*.json"))]
    if orbits:
        print()
        print(orbit_pairs(orbits), orbit_intervals(orbits), sep="\n\n")
    starts = [json.loads(p.read_text()) for p in sorted(record.glob("start-*.json"))]
    nominal = [s for s in starts if "esr_ohm" not in s]
    if nominal:
        print()
        print(startup(nominal))
    if len(starts) > len(nominal):
        print()
        print(high_esr([s for s in starts if "esr_ohm" in s]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
