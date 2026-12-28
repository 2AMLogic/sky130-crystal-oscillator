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


def main() -> int:
    record = Path(sys.argv[1])
    op = record / "op.json"
    if op.is_file():
        data = json.loads(op.read_text())
        print(headroom(data), nodes(data), disabled(data), sep="\n\n")
    neg = record / "neg.json"
    if neg.is_file():
        print()
        print(negative_resistance(json.loads(neg.read_text())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
