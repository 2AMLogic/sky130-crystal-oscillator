#!/usr/bin/env python3
"""Spec run 3: 200 seeded ``tt_mm`` draws at 1.80 V, 25 C.

Each draw is one seed. Every deck of a draw carries the same netlist and
``.option seed=``, and prints the devices ngspice expanded, so that the AC,
start-up, orbit and standby decks can be shown to hold the same circuit.
Waveforms are far too large to bring back (about 0.5 GB per draw), so a fleet
shard runs whole draws and returns the reduced units:

    mismatch.py worker OUT --draws 1,2,3       on a fleet instance
    mismatch.py worker OUT --units FILE        named follow-up units (see FOLLOW)
    mismatch_record.py ...                     verdicts and the record

Draw 0 is the nominal circuit (section ``tt``, no seed), the typical case of
the halved-step checks. One draw is, in order: an AC sweep (N, H); real-Q
start-ups of N and H from a 0.5 nA seed; ``warm`` runs of H and S at T/200,
which start near the settled current, for FREQ; the forced-orbit grids of N, H
and S; and three standby runs of H. A warm run grades only settled figures, and
only if it is shown to have arrived at the independent orbit.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ProcessPoolExecutor
from itertools import pairwise
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE), str(HERE / "records" / "2026-12-31-04")]

import campaign  # noqa: E402  (record 2026-12-31-04: clock breakpoints)
import collect  # noqa: E402  (same record: solver-point duty and clock readers)
import margin  # noqa: E402
import pvt  # noqa: E402
import run  # noqa: E402
from harness import verdicts  # noqa: E402
from harness.pdk import find_pdk  # noqa: E402

DRAWS = range(1, 201)
CRYSTALS = ("N", "H", "S")
NOMINAL = 0
#: Decay rate of the burst that starts a warm run, 1/s.
BURST = 5e5
#: Length of a warm FREQ run, and time at which EN falls in a warm standby run, s.
WARM_STOP = {"H": 0.55e-3, "S": 0.40e-3}
T_OFF = 0.55e-3
#: Settled motional RMS current of H in the nominal circuit, A (draw 0). Standby
#: runs started on their own, before the draw's start-up is known, aim at it; a
#: 10 % error has decayed long before EN falls, and the grader checks that.
IRMS_H = 0.798e-3
#: (least record length, typical settled time, slack) of a cold start, s. The
#: settled time is scaled by the draw's own AC growth rate.
COLD = {"N": (0.85e-3, 0.70e-3, 1.35), "H": (1.45e-3, 1.21e-3, 1.35)}
UNIT_TIMEOUT = 3300


def seed_of(draw: int) -> int | None:
    return None if draw == NOMINAL else draw


def condition(draw: int, crystal: str) -> dict:
    return pvt.condition(crystal, process="tt" if draw == NOMINAL else "tt_mm")


# -- decks -----------------------------------------------------------------------

def seeded(deck: str, draw: int) -> str:
    """The draw's seed ahead of the models, and the expanded device listing."""
    title, rest = deck.split("\n", 1)
    if deck.count("\n.control\n") != 1:
        raise ValueError("deck has no single .control block")
    seed = [] if draw == NOMINAL else [f".option seed={seed_of(draw)}"]
    rest = rest.replace("\n.control\n", "\n.control\nlisting expand > devices.txt\n")
    return "\n".join([title, *seed, rest])


def add_markers(deck: str, c: dict, div: int, stop: float) -> str:
    """Solver breakpoints around the two bounding edges of the FREQ window."""
    lines = campaign.markers(1 / (c["f_mhz"] * 1e6), div, stop)
    return deck.replace("\n.control\n", "\n" + "\n".join(lines) + "\n.control\n")


def warm(deck: str, c: dict, irms: float) -> str:
    """Replace the 0.5 nA seed with a decaying burst in series with ``L_m`` that
    brings the motional current near ``irms``; it is a short afterwards."""
    fixture = pvt.xtal(c)
    volts = 2 * fixture.l_m * math.sqrt(2) * irms * BURST
    deck, n = re.subn(r"(?m)^Vseed s xin pulse\(.*\)$",
                      f"Vseed s xin sin(0 {volts!r} {fixture.f_mark!r} 0 {BURST!r})", deck)
    if n != 1:
        raise ValueError("deck has no single seed source")
    return deck


def ac_deck(pdk, draw: int, netlist: str, removed: bool = False) -> str:
    c = condition(draw, "N")
    circuits = [(25, 1.8, x, pvt.RATED[x], (2, 2)) for x in ("N", "H")]
    return margin.deck(pdk, c["process"], "nom", "nom", removed, circuits, netlist=netlist)


def build(pdk, draw: int, kind: str, meta: dict, netlist: str) -> str:
    """The deck of one unit, from its identity and measured inputs alone."""
    if kind == "ac":
        return seeded(ac_deck(pdk, draw, netlist, meta.get("removed", False)), draw)
    c = condition(draw, meta["crystal"])
    div = meta["div"]
    if kind == "orbit":
        return seeded(pvt.forced_deck(pdk, c, meta["current_a"], div, netlist), draw)
    if kind == "standby":
        pin = pvt.STANDBY_RUNS[meta["run"]][0]
        deck = pvt.standby_deck(pdk, c, (meta["t_off_s"], meta["stop_s"]), netlist, pin)
        return seeded(warm(deck.replace(f" 0 {1 / (c['f_mhz'] * 1e6) / pvt.STANDBY_DIV!r}\n",
                                        f" 0 {1 / (c['f_mhz'] * 1e6) / div!r}\n"),
                           c, meta["irms_a"]), draw)
    deck = pvt.start_deck(pdk, c, div, meta["stop_s"], netlist, meta.get("esr_ohm"),
                          save_solver=kind == "start")
    if kind != "esr":
        deck = add_markers(deck, c, div, meta["stop_s"])
    if kind == "warm":
        deck = warm(deck, c, meta["irms_a"])
    return seeded(deck, draw)


# -- the devices of a draw ---------------------------------------------------------

def devices(listing: str) -> tuple[str, dict]:
    """Digest of every expanded card inside ``X1``, and the drawn value of each
    device: ``delvto`` (FET, V), the unit normal of a resistor body, head
    resistances (ohm), sheet resistances (ohm) and unit capacitances (F)."""
    cards, values = [], {}
    for line in listing.splitlines():
        found = re.match(r"\s*\d+ : (.*\S)", line)
        if not found:
            continue
        card = " ".join(found.group(1).split())
        name = card.split()[0]
        sheet = re.match(r"\.model x1\.(\S+) r .*rsh= ?(\S+)", card)
        if sheet:
            values[sheet.group(1)] = float(sheet.group(2))
        elif not re.match(r"[a-z]\.x1\.", name):
            continue
        elif name.startswith("m."):
            values[name.split(".")[2]] = float(re.search(r"delvto= ?(\S+)", card).group(1))
        elif name.startswith("b."):
            values[name[5:]] = float(re.search(r"\* (\S+) / sqrt", card).group(1))
        elif name.startswith("r.") and re.search(r" r= ?\S+$", card):
            values[name[5:]] = float(card.split("r=")[-1])
        elif name.startswith("c.") and ".xc0." not in name and ".xc1.c0" not in name:
            values[name[5:]] = float(re.search(r" c= ?(\S+)", card).group(1))
        cards.append(card)
    if len(values) < 40:
        raise ValueError("device listing is incomplete")
    return hashlib.sha256("\n".join(cards).encode()).hexdigest(), values


# -- one unit ------------------------------------------------------------------------

def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def reduce_ac(unit: Path) -> dict:
    """R_neg of N and H at 24 MHz on the draw's own operating point."""
    j, rows = margin.FREQS_MHZ.index(24), {}
    ac = margin.read_table(unit / "ac.txt", 4, 2 * len(margin.FREQS_MHZ))
    op = margin.read_table(unit / "op.txt", 5, 2)
    for i, x in enumerate(("N", "H")):
        bias = op.get(i, [])
        samples = ac.get(i * len(margin.FREQS_MHZ) + j) if len(bias) == 1 else None
        rows[x] = margin.grade(samples, 24, margin.fixture(x, 24, pvt.RATED[x]).crystal())
        rows[x]["i_vdd_a"] = bias[0][1] if len(bias) == 1 else None
    return {"rows": rows}


def reduce(kind: str, unit: Path, meta: dict) -> dict:
    if kind == "ac":
        return reduce_ac(unit)
    if kind == "orbit":
        return pvt.orbit_unit(unit, meta)
    if kind == "standby":
        # The step the solver took, so that a repeat is not known by its name only.
        steps = [b - a for name in ("fall.raw", "window.raw")
                 for a, b in pairwise(run.read_raw(unit / name)["time"])]
        return {**pvt.standby_unit(unit, meta), "max_step_s": max(steps)}
    data = pvt.start_unit(unit, {**meta, "esr_ohm": meta.get("esr_ohm")})
    if kind == "esr" or data.get("record_problem") or data.get("tail_problem"):
        return data
    data.pop("linearized_tail")
    export = data.pop("cycles")
    data["export_cycles"] = len(export)
    if kind == "start":
        waves = collect.waveform(run.read_raw(unit / "solver.raw"), meta, from_enable=True)
        rows = verdicts.cycles(waves)
        data.update(tail_cycles=pvt.native_tail(waves, rows),
                    duty_suffix=collect.duty_suffix(waves, rows),
                    cycles=[[r["t_end"], r["vpp"], r["irms"]] for r in rows])
    return data


def simulate(job: tuple) -> dict:
    """Run and reduce one unit in a scratch directory that is then removed."""
    scratch, out, draw, uid, kind, meta, netlist, common = job
    target = out / f"{uid}.json.gz"
    if target.is_file():
        return campaign.load(target)
    scratch.mkdir(parents=True, exist_ok=True)
    unit = Path(tempfile.mkdtemp(prefix=f"{uid}-", dir=scratch))
    pdk = find_pdk()
    meta = {**meta, "draw": draw, "seed": seed_of(draw), "kind": kind, "uid": uid}
    if kind != "ac":
        meta["condition"] = condition(draw, meta["crystal"])
    deck = build(pdk, draw, kind, meta, netlist)
    (unit / "deck.spice").write_text(deck)
    (unit / ".spiceinit").write_text("\n".join(campaign.ngspice_init()) + "\n")
    info = {**common, "deck_sha256": hashlib.sha256(deck.encode()).hexdigest()}
    env = {**os.environ, "PDK_ROOT": str(pdk.path.parent), "OMP_NUM_THREADS": "1"}
    begin = time.monotonic()
    data: dict = {}
    try:
        with (unit / "log").open("w") as log:
            done = subprocess.run(["ngspice", "-b", "deck.spice"], cwd=unit, stdout=log,
                                  stderr=subprocess.STDOUT, env=env, timeout=UNIT_TIMEOUT)
        info.update(exit_code=done.returncode, sim_s=round(time.monotonic() - begin, 1))
        info["output_sha256"] = {p.name: sha(p) for p in sorted(unit.iterdir())
                                 if p.suffix in (".raw", ".txt")}
        if done.returncode:
            raise ValueError("ngspice failed: " + (unit / "log").read_text()[-400:])
        info["devices_sha256"], values = devices((unit / "devices.txt").read_text())
        if kind == "ac":
            data["devices"] = values
        data.update(reduce(kind, unit, meta))
    except (OSError, KeyError, ValueError, IndexError, ZeroDivisionError, AttributeError,
            subprocess.TimeoutExpired) as exc:
        data["error"] = f"{type(exc).__name__}: {exc}"
    info["unit_s"] = round(time.monotonic() - begin, 1)
    data.update(meta, provenance=info)
    shutil.rmtree(unit, ignore_errors=True)
    pending = out / f".{unit.name}.json.gz"
    run.dump(pending, data)
    pending.replace(target)
    print(f"{uid} {info['unit_s']} s {data.get('error', '')}", flush=True)
    return data


# -- one draw --------------------------------------------------------------------------

def cold_stop(crystal: str, sigma: float, typical: float) -> float:
    floor, settled, slack = COLD[crystal]
    return round(min(4e-3, max(floor, settled * slack * typical / sigma)), 6)


def settled_irms(unit: dict) -> float:
    return sum(unit["tail_cycles"]["irms"]) / 2


def grid(unit: dict) -> list[float]:
    """Forced currents about the transient's own amplitude. It only aims the
    independent search, which must bracket the root."""
    return [math.sqrt(2) * settled_irms(unit) * k for k in pvt.AROUND]


def orbit_plan(draw: int, currents: list[float], crystal: str, divs=None) -> list[tuple]:
    """T/200 for every draw. T/400 belongs to the nominal circuit and to the
    draws ``mismatch_record.py follow`` names."""
    divs = divs or (pvt.periodic.DIVS if draw == NOMINAL else pvt.periodic.DIVS[:1])
    return [(f"d{draw:03d}_orbit_{crystal}_i{i}_t{div}", "orbit",
             {"crystal": crystal, "div": div, "current_a": a, "grid_a": currents})
            for i, a in enumerate(currents) for div in divs]


def standby_plan(draw: int, irms: float, name: str, div: int = pvt.STANDBY_DIV) -> tuple:
    c = condition(draw, pvt.STANDBY_CRYSTAL)
    stop = T_OFF + pvt.t_q(pvt.xtal(c)) + 110e-6
    tag = "" if div == pvt.STANDBY_DIV else f"_t{div}"
    return (f"d{draw:03d}_standby_{name}{tag}", "standby",
            {"crystal": pvt.STANDBY_CRYSTAL, "div": div, "run": name, "irms_a": irms,
             "pin": pvt.STANDBY_RUNS[name][0], "t_off_s": T_OFF, "stop_s": stop})


def warm_plan(draw: int, crystal: str, irms: float, div: int = 200) -> tuple:
    return (f"d{draw:03d}_warm_{crystal}_t{div}", "warm",
            {"crystal": crystal, "div": div, "irms_a": irms, "stop_s": WARM_STOP[crystal]})


def start_plan(draw: int, crystal: str, stop: float, div: int | None = None) -> tuple:
    div = div or pvt.DIV[crystal]
    return (f"d{draw:03d}_start_{crystal}_t{div}", "start",
            {"crystal": crystal, "div": div, "stop_s": stop})


def run_draw(draw: int, submit, typical: dict, standby: bool = True) -> None:
    """``submit(draw, plan)`` returns a future of the unit's reduced data."""
    ac = submit(draw, (f"d{draw:03d}_ac", "ac", {"removed": False})).result()
    sigma = {x: ac["rows"][x]["sigma_per_s"] for x in ("N", "H")}
    if None in sigma.values() or min(sigma.values()) <= 0:
        return
    cold = {x: submit(draw, start_plan(draw, x, cold_stop(x, sigma[x], typical[x])))
            for x in ("N", "H")}
    first = submit(draw, warm_plan(draw, "S", pvt.I_TYPICAL["S"] / math.sqrt(2)))

    def after(future, then):
        unit = future.result()
        if (unit.get("tail_cycles") or {}).get("irms"):
            return [submit(draw, plan) for plan in then(unit)]
        return []

    waiting = after(first, lambda u: orbit_plan(draw, grid(u), "S"))
    waiting += after(cold["H"], lambda u: [
        *(standby_plan(draw, settled_irms(u), name) for name in pvt.STANDBY_RUNS if standby),
        warm_plan(draw, "H", settled_irms(u)), *orbit_plan(draw, grid(u), "H")])
    waiting += after(cold["N"], lambda u: orbit_plan(draw, grid(u), "N"))
    for future in waiting:
        future.result()


def physical_cores() -> int:
    out = subprocess.run(["lscpu", "-p=CORE,SOCKET"], capture_output=True, text=True).stdout
    return len({line for line in out.splitlines() if not line.startswith("#")}) or os.cpu_count()


def common_info() -> dict:
    version = subprocess.run(["ngspice", "--version"], capture_output=True, text=True).stdout
    found = re.search(r"ngspice-([\d.]+)", version)
    return {"job_id": os.environ.get("MM_JOB") or os.environ.get("RS_JOB") or "local",
            "source_commit": os.environ.get("RS_COMMIT", ""),
            "engine_version": found.group(1) if found else None,
            "pdk_stamp": find_pdk().version, "klt_version": "none (repo script)",
            "netlist_sha256": hashlib.sha256(run.NETLIST.read_bytes()).hexdigest()}


def once(submit):
    """``submit(draw, plan)`` that runs each unit once. Draws and named units can
    ask for the same one; asking for it with other inputs is an error."""
    lock, asked = threading.Lock(), {}

    def ask(draw, plan):
        uid = plan[0]
        with lock:
            if uid not in asked:
                asked[uid] = (draw, plan, submit(draw, plan))
            first, same, future = asked[uid]
        if (first, same) != (draw, plan):
            raise ValueError(f"{uid}: requested twice with different inputs")
        return future

    return ask


def worker(out: Path, draws: list[int], units: list, scratch: Path, workers: int,
           standby: bool = True) -> int:
    out.mkdir(parents=True, exist_ok=True)
    netlist, common = run.NETLIST.read_text(), common_info()
    sigma = pvt.growth_rates()
    typical = {x: sigma[pvt.key(pvt.condition(x))] for x in ("N", "H")}
    print(json.dumps({**common, "workers": workers, "draws": draws}), flush=True)
    problems = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        submit = once(lambda draw, plan: pool.submit(
            simulate, (scratch, out, draw, *plan, netlist, common)))

        def one(draw):
            try:
                run_draw(draw, submit, typical, standby)
            except Exception as exc:  # noqa: BLE001  (a lost draw must not stop the others)
                problems.append(draw)
                print(f"draw {draw}: {type(exc).__name__}: {exc}", flush=True)

        threads = [threading.Thread(target=one, args=(d,)) for d in draws]
        for thread in threads:
            thread.start()
        named = []
        for u in units:
            try:
                named.append(submit(u["draw"], (u["uid"], u["kind"], u["meta"])))
            except ValueError as exc:
                problems.append(u["draw"])
                print(exc, flush=True)
        for thread in threads:
            thread.join()
        for future in named:
            future.result()
    return bool(problems)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    w = sub.add_parser("worker")
    w.add_argument("out", type=Path)
    w.add_argument("--draws", default="")
    w.add_argument("--ac", default="", help="draws whose AC sweep alone is run")
    w.add_argument("--standby", default="", help="draws whose standby runs alone are run")
    w.add_argument("--units", type=Path, help="JSON list of {draw, uid, kind, meta}")
    w.add_argument("--index", default="", help="i/n: this shard's share of --units")
    w.add_argument("--scratch", type=Path, default=Path("mm-scratch"))
    w.add_argument("--workers", type=int, default=0)
    w.add_argument("--no-standby", action="store_true", help="leave the standby runs to --units")
    args = parser.parse_args()
    units = json.loads(args.units.read_text()) if args.units else []
    if args.index:
        i, n = map(int, args.index.split("/"))
        units = units[i::n]
    draws, ac, stops = ([int(x) for x in text.split(",") if x]
                        for text in (args.draws, args.ac, args.standby))
    alone = [(d, (f"d{d:03d}_ac", "ac", {"removed": False})) for d in ac]
    alone += [(d, standby_plan(d, IRMS_H, name)) for d in stops for name in pvt.STANDBY_RUNS]
    units += [{"draw": d, "uid": uid, "kind": kind, "meta": meta} for d, (uid, kind, meta) in alone]
    return worker(args.out, draws, units, args.scratch.resolve(),
                  args.workers or physical_cores() * 3 // 2, not args.no_standby)


if __name__ == "__main__":
    raise SystemExit(main())
