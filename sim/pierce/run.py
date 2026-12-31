#!/usr/bin/env python3
"""Pierce candidate v1: headroom, negative-resistance and transient campaigns.

One deck per unit, composed here on the harness's PDK, passive and fixture
modules and run either locally (one unit, a probe) or as a ``klt sim`` deck
list on the batch fleet.

    run.py decks   CAMPAIGN DIR     write the decks and request.json
    klt sim DIR/request.json -o DIR/out --wait-for-capacity 600 --report-out DIR/report.json
    run.py collect CAMPAIGN DIR RECORD_DIR --report DIR/report.json

``decks`` also writes ``inputs.json``; ``collect`` takes the netlist digest from
it and matches each returned unit to its generated deck.

CAMPAIGN is ``op`` (headroom and disabled-state current), ``neg`` (negative
resistance), ``neg-s`` (the single typical-corner S sweep),
``clk-<group>`` (clock output at the points in ``CLOCK``), or
``tran-<unit>[,<unit>...]`` (one batch job for the selected ``TRANSIENTS``).
Collect one transient at a time. Use ``periodic.py`` for settled values.
Pass ``--netlist FILE`` to run a campaign on a baseline netlist.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
from bisect import bisect_left, bisect_right
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
REPO = SIM.parent
sys.path.insert(0, str(SIM))

from harness import fixtures, measure, passives, rawfile, verdicts  # noqa: E402
from harness.pdk import find_pdk  # noqa: E402

NETLIST = REPO / "design" / "netlist" / "pierce_osc.spice"
PERIOD = 1.0 / 24e6
SIMLONG_BATCH = {"image_profile": "simlong", "job_timeout_s": 7150, "max_job_seconds": 7200}
DeckUnit = tuple[str, list[str], float]  # deck text, requested outputs, timeout in seconds

#: Capacitance from each pin to ground outside the netlist: board capacitor,
#: 2 pF pad with ESD and 0.5 pF stray (draft spec in PR #9). The netlist holds
#: the 8 pF MIM; device capacitance is in the models.
C_EXT = {"N": 9e-12 + 2.5e-12, "H": 13e-12 + 2.5e-12, "S": 5e-12 + 2.5e-12}
#: Small-signal R_neg in ohms at tt, 25 C, 1.80 V with nominal pads: the tt
#: rows of records/2026-12-30-06/neg.json.
R_NEG = {"N": 1024.2677816044759, "H": 356.731968410481, "S": 619.0922959135733}
#: ESR of each must-fail-to-start crystal: twice that (spec section 4).
ESR_CONTROL = {name: 2.0 * r for name, r in R_NEG.items()}
#: Seed current in L_m at enable, A (spec section 4, "Startup").
I_SEED = 0.5e-9
#: Width and edge of the voltage pulse that puts the seed there, s.
SEED_WIDTH, SEED_EDGE = 1e-9, 1e-11

#: The sibling's 25 points: (process, temperature, supply).
POINTS = [("tt", 25, 1.80)] + [
    (p, t, v) for p in ("ss", "ff", "sf", "fs") for t in (-40, 25, 125) for v in (1.62, 1.98)
]
NEG_FIXTURES = {"neg": ("N", "H", "S"), "neg-s": ("S",)}

#: name: (fixture, ESR override, max step = T/div, stop time s, kind)
TRANSIENTS = {
    # N grows about 1.7 times slower with 8 pF per pin than it did with 1 pF.
    "n200": ("N", None, 200, 1.5e-3, "start"),
    "n400": ("N", None, 400, 1.5e-3, "start"),
    # H grows about nine times slower than N, so it needs a longer record.
    "h100": ("H", None, 100, 3.5e-3, "start"),
    "h200": ("H", None, 200, 3.5e-3, "start"),
    "s100": ("S", None, 100, 1.5e-3, "start"),
    "s200": ("S", None, 200, 1.5e-3, "start"),
    "nfail": ("N", ESR_CONTROL["N"], 200, 0.3e-3, "start"),
    "hfail": ("H", ESR_CONTROL["H"], 200, 0.3e-3, "start"),
    "sfail": ("S", ESR_CONTROL["S"], 200, 0.3e-3, "start"),
    # The circuit and solver settings of the start run named by dropping the
    # "f", keeping only its end at the solver's own time points (CLK_OUT).
    **{f"f{name}": (name[0].upper(), None, int(name[1:]), stop, "freq")
       for name, stop in (("n200", 1.5e-3), ("n400", 1.5e-3), ("h100", 3.5e-3),
                          ("h200", 3.5e-3), ("s100", 1.5e-3), ("s200", 1.5e-3))},
    # A third step for H and S, whose T/100 to T/200 pairs are too coarse to
    # check the trapezoidal correction. No start run of this step exists.
    "fh400": ("H", None, 400, 3.5e-3, "freq"),
    "fs400": ("S", None, 400, 1.5e-3, "freq"),
    "noff": ("N", None, 50, 2.0e-3, "standby"),
    "hoff": ("H", None, 50, 1.5e-3, "standby"),
}
#: Points also run at half the maximum step in the clock campaign.
HALF_STEP_POINTS = [("tt", 25, 1.80), ("ss", 125, 1.62), ("ff", -40, 1.98)]
#: Clock campaign: group: (points, max step = T/div, must-fail runs carried).
#: Each group is one batch job of at most 16 units.
CLOCK = {
    "1": (POINTS[:13], 200, ("nfail",)),
    "2": (POINTS[13:], 200, ("hfail",)),
    "half": (HALF_STEP_POINTS, 400, ()),
}
#: Clock runs are full real-Q start-ups of crystal N; only the last
#: ``CLOCK_SAVE`` seconds are kept, at ``CLOCK_EXPORT`` samples per period.
CLOCK_STOP = 1.0e-3
CLOCK_SAVE = 50e-6
CLOCK_EXPORT = 200
#: Halved-step pairs: (base run, run at half its maximum step).
PAIRS = {"n": ("n200", "n400"), "h": ("h100", "h200"), "s": ("s100", "s200")}
#: Span a ``freq`` run keeps: 256 periods at 24 MHz and a margin.
FREQ_SAVE = 14e-6
#: Motional current a standby run starts its ring-down from, A (above the
#: settled amplitude the start-up runs reach).
I_RINGDOWN = 2e-3
EXPORT_PER_PERIOD = 32

SETTINGS = verdicts.Settings(min_irms_a=1e-5, amplitude_band=0.01, period_band_ppm=10.0)

#: Stacked branches of the netlist, VDD side first. Names are instance names.
BRANCHES = {
    "reference, output leg (n1)": ("xmp1", "xmn1"),
    "reference, diode leg (pg)": ("xmp2", "xmn2"),
    "detector source (q)": ("xmpf", "xmn4"),
    "detector sink (q)": ("xmpf", "xmdet"),
    "regulator mirror (pgg)": ("xmpg", "xmn5"),
    "gain stage (XOUT)": ("xmgainp", "xmgainn"),
    "sense bias (nb)": ("xmpb3", "xmnb"),
    "clock sense (sense)": ("xmsensp", "xmsensn"),
}
OP_KEYS = ("id", "vgs", "vds", "vdsat", "vth")
OP_NODES = ("n1", "pg", "ns", "q", "gq", "pgg", "gd", "nb", "sn", "sp", "sense")


def netlist_text(flavour: str = "01v8") -> str:
    """The committed netlist; ``lvt`` swaps every core PMOS for
    ``pfet_01v8_lvt`` at the same size (its shortest channel is 0.35 um)."""
    text = NETLIST.read_text()
    if flavour == "01v8":
        return text
    lines = []
    for line in text.splitlines():
        if "sky130_fd_pr__pfet_01v8 " in line:
            line = line.replace("pfet_01v8 ", "pfet_01v8_lvt ").replace("l=0.15", "l=0.35")
        lines.append(line)
    return "\n".join(lines) + "\n"


def devices(text: str) -> dict[str, str]:
    """``{instance: model}`` of the netlist's MOS devices."""
    out = {}
    for line in text.splitlines():
        words = line.split()
        if words and words[0].lower().startswith("xm"):
            model = next(w for w in words if w.startswith("sky130_fd_pr__"))
            out[words[0].lower()] = model
    return out


def head(title: str, pdk, process: str, temp: float, vdd: float, flavour: str,
         *, netlist: str | None = None) -> list[str]:
    root = str(pdk.path.parent)
    models = [s.replace(root, "$PDK_ROOT") for s in passives.model_lines(pdk, process)]
    return [
        f"* {title} -- GENERATED by sim/pierce/run.py, do not edit",
        *models,
        f".temp {temp}",
        netlist_text(flavour) if netlist is None else netlist,
        f"Vdd vdd 0 {vdd}",
        "Cl clk 0 50f",
    ]


def pins(name: str) -> list[str]:
    return [f"Ce1 xin 0 {C_EXT[name]!r}", f"Ce2 xout 0 {C_EXT[name]!r}"]


def op_deck(pdk, process, temp, vdd, flavour, enabled) -> str:
    """Operating point with the series branch of crystal N removed."""
    text = netlist_text(flavour)
    prints = ["print -i(vdd) v(xin) v(xout)"]
    prints += [f"print v(x1.{n})" for n in OP_NODES]
    if enabled:
        for inst, model in devices(text).items():
            prints += [f"print @m.x1.{inst}.m{model}[{k}]" for k in OP_KEYS]
    return "\n".join([
        *head("operating point", pdk, process, temp, vdd, flavour),
        f"Ven en 0 {vdd if enabled else 0}",
        "X1 vdd 0 xin xout en clk pierce_osc",
        *pins("N"),
        f"C0 xin xout {fixtures.NOMINAL.c_0!r}",
        ".control", "set numdgt=8", "op", *prints, ".endc", ".end", "",
    ])


def neg_deck(pdk, process, temp, vdd, name) -> str:
    fixture = fixtures.FIXTURES[name]
    active = [f"Ven en 0 {vdd}", "X1 vdd 0 xin xout en clk pierce_osc", *pins(name)]
    return "\n".join([
        *head("negative resistance", pdk, process, temp, vdd, "01v8"),
        *fixtures.motional_port_netlist(fixture, active),
        ".control", "set numdgt=10", "ac lin 1601 23.95meg 24.11meg",
        "wrdata out.txt re(v(xin,xout)) im(v(xin,xout))", ".endc", ".end", "",
    ])


def seeded_crystal(fixture) -> list[str]:
    """The crystal with a source in series with ``L_m`` whose short pulse at
    enable puts :data:`I_SEED` in the inductor. The deck keeps its disabled
    operating point (no ``uic``); afterwards the source is a short."""
    volts = fixture.l_m * I_SEED / (SEED_WIDTH + SEED_EDGE)
    sub = fixture.crystal().subckt()
    old = "\nLm xin n1"
    if old not in sub:
        raise ValueError("crystal subcircuit has no L_m card to seed")
    sub = sub.replace(
        old, f"\nVseed s xin pulse(0 {volts!r} 0 {SEED_EDGE!r} {SEED_EDGE!r} "
        f"{SEED_WIDTH!r} 1)\nLm s n1")
    return [sub]


def tran_deck(pdk, name: str, spec: tuple | None = None) -> str:
    """One typical-corner transient. A ``start`` run solves the disabled
    operating point and raises EN at t = 0. A ``standby`` run holds EN low and
    lets an initial motional current ring down through the clamps."""
    fx, esr, div, tstop, kind = spec or TRANSIENTS[name]
    fixture = fixtures.FIXTURES[fx]
    if esr:
        fixture = fixture.with_esr(esr)
    start = kind in ("start", "freq")
    tail = kind == "freq"
    tstep, tmax = PERIOD / EXPORT_PER_PERIOD, PERIOD / div
    return "\n".join([
        *head(f"transient {name}", pdk, "tt", 25, 1.8, "01v8"),
        "Ven en 0 pwl(0 0 10n 1.8)" if start else "Ven en 0 0",
        "X1 vdd 0 xin xout en clk pierce_osc",
        *pins(fx),
        *(seeded_crystal(fixture) if start else [fixture.crystal().subckt()]),
        "Xx xin xout xtal" + ("" if start else f" i0={I_RINGDOWN!r}"),
        *verdicts.charge_integrator_lines("Vdd"),
        ".options method=trap" + ("" if tail else " interp"),
        ".save v(xin) v(xout) i(l.xx.lm) v(clk) v(qsupply)",
        ".control",
        f"tran {tstep!r} {tstop!r} {tstop - FREQ_SAVE if tail else 0!r} {tmax!r}"
        + ("" if start else " uic"),
        "let vd = v(xin)-v(xout)",
        "let im = i(l.xx.lm)",
        "let clock = v(clk)",
        "let charge = v(qsupply)",
        "write out.raw vd im clock charge",
        ".endc", ".end", "",
    ])


def point_id(process: str, temp: float, vdd: float) -> str:
    return f"{process}_{temp}_{vdd}"


def clock_deck(pdk, process, temp, vdd, div) -> str:
    """Start-up of crystal N at one point, keeping the end of the record."""
    fixture = fixtures.FIXTURES["N"]
    tstep, tmax = PERIOD / CLOCK_EXPORT, PERIOD / div
    return "\n".join([
        *head("clock", pdk, process, temp, vdd, "01v8"),
        f"Ven en 0 pwl(0 0 10n {vdd})",
        "X1 vdd 0 xin xout en clk pierce_osc",
        *pins("N"),
        *seeded_crystal(fixture),
        "Xx xin xout xtal",
        ".options method=trap interp",
        ".save v(xin) v(xout) i(l.xx.lm) v(clk)",
        ".control",
        f"tran {tstep!r} {CLOCK_STOP!r} {CLOCK_STOP - CLOCK_SAVE!r} {tmax!r}",
        "let vd = v(xin)-v(xout)",
        "let im = i(l.xx.lm)",
        "let clock = v(clk)",
        "write out.raw vd im clock",
        ".endc", ".end", "",
    ])


def clock_pulses(rises, falls):
    """Complete (rise, fall, rise) triples for the selected clock periods."""
    pulses = []
    for a, b in zip(rises, rises[1:]):
        i = bisect_right(falls, a)
        if bisect_left(falls, b) == i + 1:
            pulses.append((a, falls[i], b))
    return pulses


def clock_levels(t, clk, pulses) -> dict:
    """Worst high and low levels at the midpoint of each pulse's high and low time."""
    return {
        "high_level_min_v": min((measure.interpolate(t, clk, (a + f) / 2)
                                 for a, f, _ in pulses), default=None),
        "low_level_max_v": max((measure.interpolate(t, clk, (f + b) / 2)
                                for _, f, b in pulses), default=None),
    }


def clock_figures(t, im, clk, vdd: float) -> dict:
    """``CLK_OUT`` against the motional current over one saved window.

    ``one_per_cycle`` holds when every whole crystal cycle contains exactly one
    rising clock edge and every clock cycle exactly one falling edge. The
    ``low``/``high`` levels are read halfway through each low/high interval;
    ``min``/``max`` are over all samples and include edge overshoot.
    """
    rises, falls = measure.clock_edges(t, clk, vdd)
    xtal = measure.crossings(t, im, 0.0, rising=True)
    per_xtal = [bisect_left(rises, b) - bisect_left(rises, a) for a, b in zip(xtal, xtal[1:])]
    pulses = clock_pulses(rises, falls)
    duties = [(f - a) / (b - a) for a, f, b in pulses]
    periods = max(0, len(rises) - 1)
    irms = [w[2] for w in measure.cycle_rms_windows(t, im)]
    out = {
        "window_s": [t[0], t[-1]],
        "xtal_cycles": len(per_xtal),
        "clock_cycles": periods,
        "one_per_cycle": bool(duties) and len(pulses) == periods and all(n == 1 for n in per_xtal),
        "clk_min_v": min(clk),
        "clk_max_v": max(clk),
    }
    if duties:
        out.update(
            duty_mean=sum(duties) / len(duties), duty_min=min(duties), duty_max=max(duties),
            **clock_levels(t, clk, pulses))
    if len(irms) >= 200:
        first, last = sum(irms[:100]) / 100, sum(irms[-100:]) / 100
        out.update(im_rms_a=last, im_rms_change_rel=(last - first) / last)
    return out


def collect_clock(out: Path, group: str) -> dict:
    points, div, controls = CLOCK[group]
    rows = []
    for process, temp, vdd in points:
        w = read_raw(unit_dir(out, point_id(process, temp, vdd)) / "out.raw")
        if w["time"][-1] < CLOCK_STOP * (1 - 1e-9):
            raise ValueError(f"{process} {temp} {vdd}: record ends at {w['time'][-1]}")
        rows.append({"process": process, "temp_c": temp, "vdd": vdd,
                     "max_step_periods": f"T/{div}",
                     **clock_figures(w["time"], w["im"], w["clock"], vdd)})
    return {"rows": rows,
            "controls": {name: collect_tran(out, name)["analysis"] for name in controls}}


def neg_points(campaign: str):
    """Yield the unit ID, fixture and PVT for each requested AC sweep."""
    for name in NEG_FIXTURES[campaign]:
        for process, temp, vdd in (POINTS[:1] if name == "S" else POINTS):
            yield f"neg_{name}_{process}_{temp}_{vdd}", name, process, temp, vdd


def units(campaign: str, pdk) -> dict[str, DeckUnit]:
    """``{unit id: (deck, outputs, timeout_s)}``."""
    out: dict = {}
    if campaign == "op":
        for flavour in ("01v8", "lvt"):
            for temp in (-40, 125):
                out[f"head_{flavour}_ss_{temp}"] = (
                    op_deck(pdk, "ss", temp, 1.62, flavour, True), [], 60)
        for process, temp, vdd in POINTS:
            out[f"on_{process}_{temp}_{vdd}"] = (
                op_deck(pdk, process, temp, vdd, "01v8", True), [], 60)
            out[f"off_{process}_{temp}_{vdd}"] = (
                op_deck(pdk, process, temp, vdd, "01v8", False), [], 60)
    elif campaign in NEG_FIXTURES:
        for uid, name, process, temp, vdd in neg_points(campaign):
            out[uid] = (neg_deck(pdk, process, temp, vdd, name), ["out.txt"], 60)
    elif campaign.startswith("clk-"):
        points, div, controls = CLOCK[campaign.removeprefix("clk-")]
        for process, temp, vdd in points:
            out[point_id(process, temp, vdd)] = (
                clock_deck(pdk, process, temp, vdd, div), ["out.raw"], 7000)
        for name in controls:
            out[name] = (tran_deck(pdk, name), ["out.raw"], 7000)
    else:
        for name in campaign.removeprefix("tran-").split(","):
            out[name] = (tran_deck(pdk, name), ["out.raw"], 7000)
    return out


def write_request(directory: Path, units: dict[str, DeckUnit], *, max_workers: int,
                  batch: dict | None = None) -> dict[str, str]:
    """Write the KLT request in unit order and return the SHA-256 of each deck."""
    directory.mkdir(parents=True, exist_ok=True)
    spiceinit = [
        line for line in (SIM / "spiceinit").read_text().splitlines()
        if line and not line.startswith("*")
    ]
    spiceinit.append("set num_threads=1")
    decks = []
    hashes = {}
    for uid, (deck, outputs, timeout) in units.items():
        filename = f"{uid}.spice"
        content = deck.encode()
        (directory / filename).write_bytes(content)
        hashes[uid] = hashlib.sha256(content).hexdigest()
        decks.append({"id": uid, "deck": filename, "outputs": outputs,
                      "timeout_s": timeout})
    request = {
        "backend": "batch",
        "models": {"pdk": "sky130A"},
        "decks": decks,
        "options": {"ngspice_init": spiceinit, "max_workers": min(len(decks), max_workers)},
    }
    if batch is not None:
        request["batch"] = batch
    (directory / "request.json").write_text(json.dumps(request, indent=2) + "\n")
    return hashes


def write_decks(campaign: str, directory: Path) -> None:
    pdk = find_pdk()
    netlist = NETLIST.read_bytes()
    batch = SIMLONG_BATCH if campaign.startswith(("tran-", "clk-")) else None
    hashes = write_request(directory, units(campaign, pdk), max_workers=16, batch=batch)
    write_inputs(directory, campaign, netlist, hashes)


def read_raw(path: Path, *, expected_sha256: str | None = None) -> dict[str, list[float]]:
    """A binary ngspice rawfile of real vectors."""
    data = path.read_bytes()
    if expected_sha256 is not None and hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ValueError(f"{path.name}: waveform differs from the simulator report")
    head, body = data.split(rawfile.MARKER, 1)
    try:
        lines, n, points = rawfile.header(head)
        start = next(i for i, x in enumerate(lines) if x.startswith("Variables:")) + 1
        if n < 1 or points < 0 or len(body) != 8 * n * points:
            raise ValueError("rawfile dimensions disagree with binary data")
        # ngspice wraps a `let` vector's name by its guessed type: i(im), v(clock).
        names = [x.split("(")[-1].rstrip(")") for x in rawfile.names(lines, start, n)]
        if len(set(names)) != n:
            raise ValueError("duplicate vector name in rawfile")
    except (IndexError, StopIteration) as exc:
        raise ValueError("missing dimensions or vector names in rawfile") from exc
    values = rawfile.doubles(body)
    return {name: values[i::n].tolist() for i, name in enumerate(names)}


def unit_dir(out: Path, uid: str) -> Path:
    found = [p.parent for p in out.rglob("*") if p.parent.name == uid]
    if not found:
        raise FileNotFoundError(f"no output directory for unit {uid} under {out}")
    return found[0]


def printed(log: str) -> dict[str, float]:
    out = {}
    for line in log.splitlines():
        parts = line.split(" = ")
        if len(parts) == 2:
            try:
                out[parts[0].strip()] = float(parts[1])
            except ValueError:
                pass
    return out


def stdout_of(directory: Path) -> str:
    """The unit's ngspice stdout, as the batch deck runner keeps it."""
    return (directory / "stdout.bin").read_text(errors="replace")


def slack(m: dict) -> float:
    """``|vds| - |vdsat|`` of one device's operating point."""
    return abs(m["vds"]) - abs(m["vdsat"])


def branch_slack(mos: dict) -> dict[str, float]:
    """The smaller slack of each branch's two devices."""
    return {name: min(slack(mos[d]) for d in pair) for name, pair in BRANCHES.items()}


def collect_op(out: Path) -> dict:
    result: dict = {"headroom": {}, "enabled": {}, "disabled": {}}
    for uid in units("op", find_pdk()):
        values = printed(stdout_of(unit_dir(out, uid)))
        nodes = {k: v for k, v in values.items() if not k.startswith("@")}
        if uid.startswith("off_"):
            result["disabled"][uid[4:]] = {
                "i_vdd_a": nodes["-i(vdd)"], "v_xin": nodes["v(xin)"], "v_xout": nodes["v(xout)"]}
            continue
        flavour = "01v8" if uid.startswith("on_") else uid.split("_")[1]
        mos = {}
        for inst, model in devices(netlist_text(flavour)).items():
            mos[inst] = {k: values[f"@m.x1.{inst}.m{model}[{k}]"] for k in OP_KEYS}
        if uid.startswith("on_"):
            result["enabled"][uid[3:]] = {
                "nodes": nodes, "mos": mos, "branch_slack_v": branch_slack(mos)}
        else:
            result["headroom"][uid[5:]] = {"nodes": nodes, "mos": mos}
    return result


def collect_neg(out: Path, campaign: str = "neg") -> dict:
    rows = []
    for uid, name, process, temp, vdd in neg_points(campaign):
        fixture = fixtures.FIXTURES[name]
        samples = [
            [float(x) for x in line.split()]
            for line in (unit_dir(out, uid) / "out.txt").read_text().splitlines()
        ]
        freqs = [s[0] for s in samples]
        zs = [complex(s[1], s[3]) for s in samples]
        grade = fixtures.negative_resistance(freqs, zs, fixture.crystal(), 3.0)
        control = fixtures.negative_resistance(
            freqs, zs, fixture.with_esr(ESR_CONTROL[name]).crystal(), 1.0)
        rows.append({"crystal": name, "process": process, "temp_c": temp, "vdd": vdd,
                     **grade, "control_verdict": control["verdict"]})
    return {"rows": rows}


def ringdown(w: dict, tstop: float) -> dict:
    """Standby figures over the last 100 us."""
    t = w["time"]
    a = bisect_left(t, tstop - 100e-6)
    span = t[-1] - t[a]
    return {
        "window_s": [t[a], t[-1]],
        "i_vdd_a": (w["charge"][-1] - w["charge"][a]) / span,
        "im_peak_a": max(map(abs, w["im"][a:])),
        "vd_peak_v": max(map(abs, w["vd"][a:])),
        "clk_max_v": max(map(abs, w["clock"][a:])),
    }


def waveforms(unit: Path, name: str) -> verdicts.Waveforms:
    """Transient ``name`` from its unit output directory."""
    _, _, div, tstop, _ = TRANSIENTS[name]
    w = read_raw(unit / "out.raw")
    return verdicts.Waveforms(
        t=w["time"], vd=w["vd"], im=w["im"], clk=w["clock"], charge=w["charge"],
        vdd=1.8, t_end=tstop, tmax=PERIOD / div)


def envelope(w: verdicts.Waveforms, points: int = 50) -> list[list[float]]:
    """``[t, motional RMS, swing]`` at evenly spaced cycles."""
    rows = verdicts.cycles(w)
    if not rows:
        return []
    step = max(1, len(rows) // points)
    return [[r["t_end"], r["irms"], r["vpp"]] for r in rows[::step] + rows[-1:]]


#: Whole cycles at the end of a transient whose extremes are kept, so that a
#: reader can tell whether every one of them stays near a reference.
TAIL_CYCLES = 256


def tail_cycles(rows: list[dict], t: list[float], clk: list[float], vdd: float,
                count: int = TAIL_CYCLES) -> dict:
    """What the last ``count`` cycles of a transient show.

    ``count`` and ``[min, max]`` of RMS and swing; ``reaches_end`` says those
    cycles run up to the final sample (a trace that stops oscillating has its
    last *observed* cycles well before it). ``clock`` is ``CLK_OUT`` over the
    same cycles: one rising edge in each, and the range of the single-period
    duties (``None`` unless each clock period has one falling edge).
    """
    last = rows[-count:]
    out: dict = {"count": len(last),
                 # the final partial cycle is under one period long
                 "reaches_end": bool(last) and t[-1] - last[-1]["t_end"] <= 1.5 * PERIOD}
    for key in ("irms", "vpp"):
        values = [r[key] for r in last]
        out[key] = [min(values), max(values)] if values else None
    rises, falls = measure.clock_edges(t, clk, vdd)
    spans = [(bisect_left(rises, r["t_start"]), bisect_left(rises, r["t_end"])) for r in last]
    one_per_cycle = bool(last) and all(b - a == 1 for a, b in spans)
    duty = None
    if one_per_cycle:
        used = rises[spans[0][0]:spans[-1][1]]
        pulses = clock_pulses(used, falls)
        if pulses and len(pulses) == len(used) - 1:
            duties = [(fall - a) / (b - a) for a, fall, b in pulses]
            duty = [min(duties), max(duties)]
    out["clock"] = {"one_per_cycle": one_per_cycle, "duty": duty}
    return out


def collect_tran(out: Path, name: str, unit: Path | None = None) -> dict:
    """``unit`` is the verified output directory; else it is searched for."""
    unit = unit or unit_dir(out, name)
    fx, esr, div, tstop, kind = TRANSIENTS[name]
    if kind == "freq":  # analyze() would time a start-up the record never saw
        raise ValueError(f"{name} keeps only its end: read it with periodic.py freq")
    result: dict = {"name": name, "crystal": fx, "esr_override_ohm": esr,
                    "max_step_periods": f"T/{div}", "stop_s": tstop, "kind": kind}
    if kind == "standby":
        result["standby"] = ringdown(read_raw(unit / "out.raw"), tstop)
        return result
    fixture = fixtures.FIXTURES[fx]
    if esr:
        fixture = fixture.with_esr(esr)
    w = waveforms(unit, name)
    result["analysis"] = verdicts.analyze(w, fixture, SETTINGS)
    result["envelope_t_irms_vpp"] = envelope(w)
    result["tail_cycles"] = tail_cycles(verdicts.cycles(w), w.t, w.clk, w.vdd)
    return result


def dump(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=1, sort_keys=True) + "\n"
    if path.suffix == ".gz":
        path.write_bytes(gzip.compress(text.encode(), mtime=0))
    else:
        path.write_text(text)


def deck_hashes(directory: Path, unit_ids) -> dict[str, str]:
    """Digest of each named deck; other files in ``directory`` are ignored."""
    return {uid: hashlib.sha256((directory / f"{uid}.spice").read_bytes()).hexdigest()
            for uid in sorted(unit_ids)}


def provenance(directory: Path, report: Path | dict | None, unit_ids, *,
               netlist_sha256: str | None = None) -> dict:
    if netlist_sha256 is None:
        netlist_sha256 = hashlib.sha256(NETLIST.read_bytes()).hexdigest()
    info: dict = {
        "netlist_sha256": netlist_sha256,
        "deck_sha256": deck_hashes(directory, unit_ids),
    }
    if isinstance(report, Path):
        report = json.loads(report.read_text()) if report.is_file() else None
    if report is not None:
        env = report.get("environment", {})
        remote = env.get("remote") or {}
        worker = remote.get("worker_environment") or env.get("worker_environment") or {}
        info["job_id"] = remote.get("job_id")
        info["instance_type"] = remote.get("instance_type")
        info["engine_version"] = env.get("engine_version")
        info["klt_version"] = env.get("klt_version")
        info["pdk_stamp"] = (worker.get("pdk") or {}).get("stamp_text")
    return info


def write_inputs(directory: Path, campaign: str, netlist: bytes, hashes: dict[str, str]) -> None:
    """Record, at generation time, the netlist the decks were built from."""
    if NETLIST.read_bytes() != netlist:
        raise ValueError(f"{NETLIST}: changed while the decks were being written")
    dump(directory / "inputs.json", {"campaign": campaign, "deck_sha256": hashes,
                                     "netlist_sha256": hashlib.sha256(netlist).hexdigest()})


def campaign_inputs(directory: Path, campaign: str, unit_ids, outputs,
                    report: Path | dict | None = None) -> tuple[dict, dict]:
    """Verify generated decks and bind returned results to their simulated inputs."""
    manifest = json.loads((directory / "inputs.json").read_text())
    if manifest["campaign"] != campaign:
        raise ValueError(f"{directory}: expected {campaign} inputs")
    netlist = manifest["netlist_sha256"]
    if not isinstance(netlist, str) or len(netlist) != 64:
        raise ValueError(f"{directory}: missing generated netlist digest")
    if report is None:
        report = directory / "report.json"
    if isinstance(report, Path):
        report = json.loads(report.read_text()) if report.is_file() else None
    info = provenance(directory, report, manifest["deck_sha256"],
                      netlist_sha256=netlist)
    if (set(manifest["deck_sha256"]) != set(unit_ids)
            or info["deck_sha256"] != manifest["deck_sha256"]):
        raise ValueError(f"{directory}: decks differ from the generated {campaign} inputs")
    results = report.get("units", []) if report else []
    reported = {result["id"]: result.get("deck_sha256") for result in results}
    units = {}
    for uid, expected in manifest["deck_sha256"].items():
        try:
            unit = unit_dir(directory / "out", uid)
        except FileNotFoundError:
            continue
        if not any((unit / name).is_file() for name in outputs):
            continue
        # klt reports the worker's deck hash. A local probe may instead
        # retain the actual deck next to the simulator output.
        hashes = []
        if reported.get(uid):
            hashes.append(reported[uid])
        staged = unit / f"{uid}.spice"
        if staged.is_file():
            hashes.append(hashlib.sha256(staged.read_bytes()).hexdigest())
        if not hashes or any(h != expected for h in hashes):
            raise ValueError(f"{uid}: cannot match simulated deck to generated {campaign} inputs")
        units[uid] = unit
    return {**manifest, **info}, units


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("decks", "collect"))
    parser.add_argument("campaign")
    parser.add_argument("directory", type=Path)
    parser.add_argument("record", type=Path, nargs="?")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--netlist", type=Path)
    args = parser.parse_args()
    if args.netlist:
        global NETLIST
        NETLIST = args.netlist.resolve()
    if args.action == "decks":
        write_decks(args.campaign, args.directory)
        return 0
    out = args.directory / "out"
    # Provenance is that of the simulated decks, not of the checkout now.
    manifest = json.loads((args.directory / "inputs.json").read_text())
    # One transient may be collected out of the group it was generated with.
    campaign, name = args.campaign, None
    if campaign.startswith("tran-"):
        name = campaign.removeprefix("tran-")
        if (manifest["campaign"].startswith("tran-")
                and name in manifest["deck_sha256"]):
            campaign = manifest["campaign"]
    info, verified = campaign_inputs(args.directory, campaign, manifest["deck_sha256"],
                                     ("out.raw", "out.txt", "stdout.bin"), args.report)
    if args.campaign == "op":
        data = collect_op(out)
    elif args.campaign in NEG_FIXTURES:
        data = collect_neg(out, args.campaign)
    elif args.campaign.startswith("clk-"):
        data = collect_clock(out, args.campaign.removeprefix("clk-"))
    else:
        if name not in verified:
            raise ValueError(f"{args.directory}: no verified output for transient {name}")
        data = collect_tran(out, name, verified[name])
    data["provenance"] = info
    dump(args.record / f"{args.campaign}.json", data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
