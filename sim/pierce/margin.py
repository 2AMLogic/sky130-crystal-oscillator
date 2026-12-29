#!/usr/bin/env python3
"""Spec run 1: the small-signal negative-resistance sweep at every condition.

The series branch of the crystal is what is removed, so the circuit does not
depend on the marked frequency: one operating point serves all five, each with
its own narrow AC window. A deck holds one composed model set (process,
resistor, MIM) and steps temperature, supply, ``C0``, board capacitor and pads
with ``alter``.

    margin.py decks   margin|removed DIR
    klt sim DIR/request.json -o DIR/out --report-out DIR/report.json \\
        --wait-for-capacity 600
    margin.py collect MARGIN_DIR REMOVED_DIR RECORD_DIR

    margin.py esr-decks   RECORD_DIR DIR     high-ESR transients of chosen conditions
    margin.py esr-collect RECORD_DIR DIR     (after ``klt sim`` as above)
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import itertools
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
sys.path.insert(0, str(SIM))
sys.path.insert(0, str(HERE))

import run  # noqa: E402
from harness import fixtures, measure, passives, verdicts  # noqa: E402
from harness.pdk import find_pdk  # noqa: E402

PROCESSES = ("tt", "ff", "ss", "fs", "sf")
TEMPS = (-40, 25, 125)
VDDS = (1.62, 1.80, 1.98)
#: (resistor, MIM): typical, then the four low/high combinations.
PASSIVES = (("nom", "nom"), ("low", "low"), ("low", "high"), ("high", "low"), ("high", "high"))
CRYSTALS = ("N", "H")
FREQS_MHZ = (16, 20, 24, 28, 32)
#: rated C_L (pF): board capacitor per pin (pF).
BOARD_PF = {8: 5, 10: 9, 12: 13}
#: (XIN, XOUT) pad-and-ESD capacitance, pF.
PADS = ((2, 2), (1, 1), (1, 3), (3, 1), (3, 3))
STRAY_PF = 0.5
#: Half-width of each AC window about the marked frequency, and its points.
SPAN = 0.005
POINTS = 41
#: MARGIN compares with the ESR ceiling for both crystals.
ESR_CEILING = 60.0
REQUIRED = 3.0
#: The "sustaining gain removed" control drops this device.
GAIN_DEVICE = "XMGAINN "

CIRCUITS = tuple(itertools.product(TEMPS, VDDS, CRYSTALS, BOARD_PF, PADS))
CONDITION_KEYS = ("crystal", "f_mhz", "cl_pf", "process", "res", "cap", "temp_c", "vdd",
                  "pad_xin", "pad_xout")
FIELDS = (*CONDITION_KEYS, "status", "f_root_hz", "r_neg_ohm", "margin", "sigma_per_s",
          "i_vdd_a", "v_xin", "v_xout")


def fixture(crystal: str, f_mhz: int, cl_pf: int) -> fixtures.Fixture:
    """Spec section 2: keep R_m, C0, C_m; ``f_s`` and ``L_m`` follow."""
    base = fixtures.FIXTURES[crystal]
    return fixtures.Fixture(crystal, c_load_rated=cl_pf * 1e-12, r_m=base.r_m, c_0=base.c_0,
                            c_m=base.c_m, f_mark=f_mhz * 1e6)


def pin_capacitance(cl_pf: int, pad_pf: float) -> float:
    """Board capacitor + pad + stray, F. ``C_int`` is left to the models."""
    return (BOARD_PF[cl_pf] + pad_pf + STRAY_PF) * 1e-12


def window(f_mhz: int) -> tuple[float, float]:
    f = f_mhz * 1e6
    return f * (1 - SPAN), f * (1 + SPAN)


def unit_id(process: str, res: str, cap: str) -> str:
    return f"{process}_r{res}_c{cap}"


def head(title: str, pdk, process, res, cap, temp, vdd, removed: bool) -> list[str]:
    lines = run.head(title, pdk, passives.section_name(process, res, cap), temp, vdd, "01v8")
    if removed:
        netlist = run.netlist_text()
        kept = [x for x in netlist.splitlines() if not x.startswith(GAIN_DEVICE)]
        if len(kept) != len(netlist.splitlines()) - 1:
            raise ValueError("the netlist does not have exactly one gain device line")
        lines = [("\n".join(kept) + "\n") if x == netlist else x for x in lines]
    return lines


def control(circuits) -> list[str]:
    """The ``.control`` block. Every analysis is tagged with its index and
    followed by ``destroy all``, so a failed one writes no rows."""
    out = [".control", "set numdgt=10", "set appendwrite", "set wr_singlescale"]
    for i, (temp, vdd, crystal, cl, (p1, p2)) in enumerate(circuits):
        out += [
            f"set temp={temp}",
            f"alter vdd dc={vdd}",
            f"alter ven dc={vdd}",
            f"alter c0 {fixtures.FIXTURES[crystal].c_0!r}",
            f"alter ce1 {pin_capacitance(cl, p1)!r}",
            f"alter ce2 {pin_capacitance(cl, p2)!r}",
            "op",
            f"let tag = {i}",
            "let ivdd = -i(vdd)",
            "wrdata op.txt tag ivdd v(xin) v(xout)",
            "destroy all",
        ]
        for j, f_mhz in enumerate(FREQS_MHZ):
            lo, hi = window(f_mhz)
            out += [
                f"ac lin {POINTS} {lo!r} {hi!r}",
                f"let tag = {i * len(FREQS_MHZ) + j} + 0*real(frequency)",
                "wrdata ac.txt tag re(v(xin,xout)) im(v(xin,xout))",
                "destroy all",
            ]
    return [*out, ".endc", ".end", ""]


def deck(pdk, process, res, cap, removed=False, circuits=CIRCUITS) -> str:
    temp, vdd, crystal, cl, (p1, p2) = circuits[0]
    active = [
        f"Ven en 0 {vdd}",
        "X1 vdd 0 xin xout en clk pierce_osc",
        f"Ce1 xin 0 {pin_capacitance(cl, p1)!r}",
        f"Ce2 xout 0 {pin_capacitance(cl, p2)!r}",
    ]
    return "\n".join([
        *head("run 1", pdk, process, res, cap, temp, vdd, removed),
        *fixtures.motional_port_netlist(fixtures.FIXTURES[crystal], active),
        *control(circuits),
    ])


def write_request(directory: Path, units: dict, timeout_s: int, long: bool) -> None:
    """``units`` is ``{id: (deck text, outputs)}``."""
    directory.mkdir(parents=True, exist_ok=True)
    spiceinit = [x for x in (SIM / "spiceinit").read_text().splitlines()
                 if x and not x.startswith("*")] + ["set num_threads=1"]
    decks = []
    for uid, (text, outputs) in units.items():
        (directory / f"{uid}.spice").write_text(text)
        decks.append({"id": uid, "deck": f"{uid}.spice", "outputs": outputs,
                      "timeout_s": timeout_s})
    request = {
        "backend": "batch", "models": {"pdk": "sky130A"}, "decks": decks,
        "options": {"ngspice_init": spiceinit, "max_workers": min(len(decks), 8)},
    }
    # A deck list states its whole-job bound; transients need the long profile.
    request["batch"] = ({"image_profile": "simlong", "job_timeout_s": 7150,
                         "max_job_seconds": 7200} if long else {"job_timeout_s": 3500})
    (directory / "request.json").write_text(json.dumps(request, indent=2) + "\n")


def write_decks(campaign: str, directory: Path) -> None:
    pdk = find_pdk()
    units = {
        unit_id(p, r, c): (deck(pdk, p, r, c, campaign == "removed"), ["op.txt", "ac.txt"])
        for p in PROCESSES for r, c in PASSIVES
    }
    write_request(directory, units, 1200, long=False)


def read_table(path: Path) -> dict[int, list[list[float]]]:
    """``{tag: rows}`` of an appended ``wrdata`` file (scale, tag, values...)."""
    out: dict[int, list[list[float]]] = {}
    if not path.is_file():
        return out
    for line in path.read_text().splitlines():
        row = [float(x) for x in line.split()]
        out.setdefault(int(row[1]), []).append([row[0], *row[2:]])
    return out


def grade(samples: list[list[float]] | None, f_mhz: int, xtal) -> dict:
    """One condition from ``[f, re(Z), im(Z)]`` samples.

    A sweep with no usable output is ``incomplete``; a complete sweep with no
    motional-plane root is a ``miss`` (spec section 4: a missing root fails).
    """
    empty = {"status": "incomplete", "f_root_hz": None, "r_neg_ohm": None, "margin": None,
             "sigma_per_s": None}
    lo, hi = window(f_mhz)
    if (not samples or len(samples) != POINTS
            or not all(math.isfinite(x) for row in samples for x in row)
            or not math.isclose(samples[0][0], lo, rel_tol=1e-6)
            or not math.isclose(samples[-1][0], hi, rel_tol=1e-6)):
        return empty
    freqs = [s[0] for s in samples]
    zs = [complex(s[1], s[2]) for s in samples]
    root = fixtures.motional_root(freqs, zs, xtal)
    if root is None:
        return {**empty, "status": "miss"}
    f, z = root
    r_neg = measure.neg_resistance(z)

    def reactance(k):
        w = math.tau * freqs[k]
        return zs[k].imag + w * xtal.l_m - 1.0 / (w * xtal.c_m)

    # First-order growth rate of the motional loop: net resistance over the
    # slope of its reactance (close to 2 L_m).
    k = max(1, next(i for i, x in enumerate(freqs) if x >= f))
    slope = (reactance(k) - reactance(k - 1)) / (math.tau * (freqs[k] - freqs[k - 1]))
    margin = r_neg / ESR_CEILING
    return {"status": "pass" if margin >= REQUIRED else "miss", "f_root_hz": f,
            "r_neg_ohm": r_neg, "margin": margin, "sigma_per_s": (r_neg - xtal.r_m) / slope}


def unit_rows(directory: Path, process: str, res: str, cap: str,
              circuits=CIRCUITS) -> tuple[list[dict], float]:
    """Every condition of one deck, and the largest ``|Im Z|`` over the
    reactance of the branch at the window edge (below 1: the window brackets)."""
    ac = read_table(directory / "ac.txt")
    op = read_table(directory / "op.txt")
    xtals = {(c, f, cl): fixture(c, f, cl).crystal()
             for c in CRYSTALS for f in FREQS_MHZ for cl in BOARD_PF}
    rows, bracket = [], 0.0
    for i, (temp, vdd, crystal, cl, (p1, p2)) in enumerate(circuits):
        # Dropping the tag leaves [scale, i(vdd), v(xin), v(xout)].
        bias = op.get(i)
        for j, f_mhz in enumerate(FREQS_MHZ):
            xtal = xtals[crystal, f_mhz, cl]
            samples = ac.get(i * len(FREQS_MHZ) + j)
            graded = grade(samples, f_mhz, xtal) if bias else grade(None, f_mhz, xtal)
            if samples:
                for edge in window(f_mhz):
                    w = math.tau * edge
                    xm = abs(w * xtal.l_m - 1.0 / (w * xtal.c_m))
                    bracket = max(bracket, max(abs(s[2]) for s in samples) / xm)
            rows.append({
                "crystal": crystal, "f_mhz": f_mhz, "cl_pf": cl, "process": process,
                "res": res, "cap": cap, "temp_c": temp, "vdd": vdd,
                "pad_xin": p1, "pad_xout": p2, **graded,
                "i_vdd_a": bias[0][1] if bias else None,
                "v_xin": bias[0][2] if bias else None,
                "v_xout": bias[0][3] if bias else None,
            })
    return rows, bracket


def collect_campaign(directory: Path) -> tuple[list[dict], float, dict]:
    rows, bracket = [], 0.0
    for process in PROCESSES:
        for res, cap in PASSIVES:
            uid = unit_id(process, res, cap)
            try:
                unit = run.unit_dir(directory / "out", uid)
            except FileNotFoundError:
                unit = directory / "missing"  # every condition of it is incomplete
            got, b = unit_rows(unit, process, res, cap)
            rows += got
            bracket = max(bracket, b)
    info = run.provenance(directory, directory / "report.json")
    info["units"] = len(PROCESSES) * len(PASSIVES)
    return rows, bracket, info


def write_csv(path: Path, rows: list[dict]) -> None:
    text = io.StringIO()
    writer = csv.DictWriter(text, FIELDS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: (f"{v:.10g}" if isinstance(v, float) else v)
                         for k, v in row.items()})
    path.write_bytes(gzip.compress(text.getvalue().encode(), mtime=0))


def read_csv(path: Path) -> list[dict]:
    ints = ("f_mhz", "cl_pf", "temp_c", "pad_xin", "pad_xout")
    strings = ("crystal", "process", "res", "cap", "status")
    with gzip.open(path, "rt", newline="") as handle:
        return [{k: int(v) if k in ints else v if k in strings else float(v) if v else None
                 for k, v in row.items()} for row in csv.DictReader(handle)]


def overall(rows: list[dict]) -> str:
    """A miss is a miss; otherwise anything omitted or unusable is incomplete."""
    if any(r["status"] == "miss" for r in rows):
        return "miss"
    expected = len(PROCESSES) * len(PASSIVES) * len(CIRCUITS) * len(FREQS_MHZ)
    distinct = {tuple(r[k] for k in CONDITION_KEYS) for r in rows}
    if len(distinct) != expected or any(r["status"] != "pass" for r in rows):
        return "incomplete"
    return "pass"


def brief(row: dict) -> dict:
    return {k: row[k] for k in (*CONDITION_KEYS, "r_neg_ohm", "margin", "sigma_per_s")}


def summarize(rows: list[dict]) -> dict:
    """Counts, and per (crystal, frequency, load) the extremes run 2 needs."""
    groups: dict = {}
    for r in rows:
        groups.setdefault((r["crystal"], r["f_mhz"], r["cl_pf"]), []).append(r)
    out_groups, below = [], []
    for (crystal, f_mhz, cl), members in sorted(groups.items()):
        graded = [r for r in members if r["margin"] is not None]
        if not any(r["res"] == r["cap"] == "nom" for r in graded):
            # Nothing to rank against; the counts still report every row.
            out_groups.append({"crystal": crystal, "f_mhz": f_mhz, "cl_pf": cl,
                               "conditions": len(members), "graded": len(graded)})
            continue
        least = min(graded, key=lambda r: r["margin"])
        slowest = min(graded, key=lambda r: r["sigma_per_s"])
        typical = min((r for r in graded if r["res"] == r["cap"] == "nom"),
                      key=lambda r: r["margin"])
        under = [r for r in graded
                 if (r["res"], r["cap"]) != ("nom", "nom") and r["margin"] < typical["margin"]]
        below += under
        out_groups.append({
            "crystal": crystal, "f_mhz": f_mhz, "cl_pf": cl, "conditions": len(members),
            "least_margin": brief(least), "slowest_growth": brief(slowest),
            "largest_r_neg": brief(max(graded, key=lambda r: r["r_neg_ohm"])),
            "worst_typical_passive": brief(typical), "passive_below_typical": len(under),
        })
    counts = {s: sum(r["status"] == s for r in rows) for s in ("pass", "miss", "incomplete")}
    return {"verdict": overall(rows), "conditions": len(rows), "counts": counts,
            "groups": out_groups}, below


def collect(margin_dir: Path, removed_dir: Path, record: Path) -> None:
    record.mkdir(parents=True, exist_ok=True)
    summary: dict = {}
    for name, directory, stem in (("margin", margin_dir, "margin"),
                                  ("gain_removed", removed_dir, "removed")):
        rows, bracket, info = collect_campaign(directory)
        write_csv(record / f"{stem}.csv.gz", rows)
        data, below = summarize(rows)
        data["window_bracket_ratio_max"] = bracket
        data["provenance"] = info
        graded = [r for r in rows if r["margin"] is not None]
        for key in ("margin", "i_vdd_a", "r_neg_ohm"):
            values = [r[key] for r in graded if r[key] is not None]
            data[f"{key}_range"] = [min(values), max(values)] if values else None
        if stem == "margin":
            write_csv(record / "passive-below-typical.csv.gz", below)
        else:
            del data["groups"]
        summary[name] = data
    run.dump(record / "summary.json", summary)


# --- high-ESR transients ---------------------------------------------------

#: Exported samples and maximum steps per marked period.
ESR_EXPORT = 32
ESR_DIV = 200
ESR_STOP = 0.4e-3


def esr_cases(rows: list[dict]) -> dict[str, dict]:
    """The conditions run in time, per crystal: nominal; the largest R_neg
    (most gain to sustain with); the least margin; the slowest growth; and
    the least margin at 16 and at 32 MHz."""
    cases: dict[str, dict] = {}
    for crystal in CRYSTALS:
        mine = [r for r in rows if r["crystal"] == crystal and r["margin"] is not None]
        rated = {"N": 10, "H": 12}[crystal]
        picks = {
            "nominal": next(r for r in mine if (
                r["f_mhz"], r["cl_pf"], r["process"], r["res"], r["cap"], r["temp_c"],
                r["vdd"], r["pad_xin"], r["pad_xout"])
                == (24, rated, "tt", "nom", "nom", 25, 1.8, 2, 2)),
            "maxrneg": max(mine, key=lambda r: r["r_neg_ohm"]),
            "leastmargin": min(mine, key=lambda r: r["margin"]),
            "slowest": min(mine, key=lambda r: r["sigma_per_s"]),
        }
        for f_mhz in (16, 32):
            picks[f"least{f_mhz}"] = min(
                (r for r in mine if r["f_mhz"] == f_mhz), key=lambda r: r["margin"])
        seen = []
        for name, row in picks.items():
            if row not in seen:  # one run serves several reasons
                seen.append(row)
                reasons = [n for n, other in picks.items() if other == row]
                cases[f"{crystal}_{name}"] = {**brief(row), "reasons": reasons}
        cases[f"{crystal}_nominal_half"] = {
            **brief(picks["nominal"]), "reasons": ["halved step"]}
    return cases


def esr_deck(pdk, case: dict, div: int) -> str:
    """Start-up at one condition with ``R_m`` = twice that condition's R_neg."""
    xtal = fixture(case["crystal"], case["f_mhz"], case["cl_pf"]).with_esr(2 * case["r_neg_ohm"])
    period = 1.0 / (case["f_mhz"] * 1e6)
    vdd = case["vdd"]
    return "\n".join([
        *head("high-ESR", pdk, case["process"], case["res"], case["cap"], case["temp_c"], vdd,
              False),
        f"Ven en 0 pwl(0 0 10n {vdd})",
        "X1 vdd 0 xin xout en clk pierce_osc",
        f"Ce1 xin 0 {pin_capacitance(case['cl_pf'], case['pad_xin'])!r}",
        f"Ce2 xout 0 {pin_capacitance(case['cl_pf'], case['pad_xout'])!r}",
        xtal.crystal().subckt(),
        "Xx xin xout xtal",
        ".options method=trap interp",
        ".save v(xin) v(xout) i(l.xx.lm) v(clk)",
        ".control",
        f"tran {period / ESR_EXPORT!r} {ESR_STOP!r} 0 {period / div!r}",
        "let vd = v(xin)-v(xout)",
        "let im = i(l.xx.lm)",
        "let clock = v(clk)",
        "write out.raw vd im clock",
        ".endc", ".end", "",
    ])


def decay(t, im, clk, vdd: float, stop: float) -> dict:
    """``fail`` (no oscillator: the required result) when the whole record is
    there, the motional current only falls over its second half to under a
    tenth of its peak, and the clock does not toggle in the last quarter."""
    if not t or t[-1] < stop * (1 - 1e-6):
        return {"verdict": "incomplete", "reason": "record ends early"}
    edges = [i * stop / 8 for i in range(9)]
    peaks = []
    for a, b in zip(edges, edges[1:]):
        part = [abs(x) for s, x in zip(t, im) if a <= s <= b]
        peaks.append(max(part))
    rises, falls = measure.clock_edges(t, clk, vdd)
    late = sum(x >= 0.75 * stop for x in (*rises, *falls))
    decays = (all(b < a for a, b in zip(peaks[4:], peaks[5:]))
              and peaks[-1] < 0.1 * max(peaks))
    return {"verdict": "fail" if decays and late == 0 else "not shown",
            "reason": "", "im_peak_a_per_eighth": peaks, "clock_edges_total":
            len(rises) + len(falls), "clock_edges_last_quarter": late}


def esr_decks(record: Path, directory: Path) -> None:
    pdk = find_pdk()
    cases = esr_cases(read_csv(record / "margin.csv.gz"))
    units = {
        uid: (esr_deck(pdk, case, ESR_DIV * (2 if uid.endswith("_half") else 1)), ["out.raw"])
        for uid, case in cases.items()
    }
    write_request(directory, units, 7000, long=True)


def esr_collect(record: Path, directory: Path) -> None:
    cases = esr_cases(read_csv(record / "margin.csv.gz"))
    out = {}
    for uid, case in cases.items():
        div = ESR_DIV * (2 if uid.endswith("_half") else 1)
        result = {**case, "r_m_ohm": 2 * case["r_neg_ohm"], "max_step_periods": f"T/{div}",
                  "stop_s": ESR_STOP}
        try:
            w = run.read_raw(run.unit_dir(directory / "out", uid) / "out.raw")
        except (FileNotFoundError, ValueError):
            result.update(verdict="incomplete", reason="no waveform")
        else:
            result.update(decay(w["time"], w["im"], w["clock"], case["vdd"], ESR_STOP))
            if result["verdict"] != "incomplete":
                # The harness's own transient grade, beside the decay rule.
                waves = verdicts.Waveforms(
                    t=w["time"], vd=w["vd"], im=w["im"], clk=w["clock"], charge=None,
                    vdd=case["vdd"], t_end=ESR_STOP,
                    tmax=1.0 / (case["f_mhz"] * 1e6) / div)
                result["cycle_state"] = verdicts.oscillation_state(
                    verdicts.cycles(waves), run.SETTINGS)
        out[uid] = result
    run.dump(record / "high-esr.json", {
        "cases": out, "provenance": run.provenance(directory, directory / "report.json")})


def checksums(record: Path) -> None:
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}"
             for p in sorted(record.iterdir()) if p.name != "SHA256SUMS"]
    (record / "SHA256SUMS").write_text("\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",
                        choices=("decks", "collect", "esr-decks", "esr-collect", "checksums"))
    parser.add_argument("args", nargs="+")
    ns = parser.parse_args()
    if ns.action == "decks":
        campaign, directory = ns.args
        if campaign not in ("margin", "removed"):
            parser.error("campaign is margin or removed")
        write_decks(campaign, Path(directory))
    elif ns.action == "collect":
        collect(*map(Path, ns.args))
    elif ns.action == "esr-decks":
        esr_decks(*map(Path, ns.args))
    elif ns.action == "esr-collect":
        esr_collect(*map(Path, ns.args))
    else:
        checksums(Path(ns.args[0]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
