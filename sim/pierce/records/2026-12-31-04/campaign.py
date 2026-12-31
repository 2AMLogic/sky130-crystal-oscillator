"""Generate the targeted run 2 decks from the archived condition selection.

A group is written as ``klt sim`` requests, one directory per fleet job. Only
``--debug-unit`` runs ngspice on this machine, one unit at a time."""
import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import pvt

SOURCE = HERE.parent / "2026-12-31-03"
NETLIST_SHA256 = "9d16fd9a862edf1bb1068c82ae4cbb50f9cc4c95507983111d7f86899cc442d0"
ENGINE_VERSION = "47"
GROUPS = ("frequency", "orbit", "startup", "standby", "passive", "passive-orbit", "control", "clock-control")
SEED_PREFIX = "* passive seed "


def load(path):
    if path.suffix == ".gz":
        with gzip.open(path, "rt") as stream:
            return json.load(stream)
    return json.loads(path.read_text())


def markers(period, div, stop):
    # Finite pulse trains on isolated nodes place solver breakpoints around the
    # first and last counted edges, including drift of up to a few periods.
    # Both the global step and the breakpoint spacing halve on the repeat.
    spacing = period / div
    sources = []
    for i, (before, duration) in enumerate(((260, 7), (3, 4))):
        sources.append(f"Vmark{i} mark{i} 0 pulse(0 1 {stop - before * period!r} "
                       f"{spacing / 4!r} {spacing / 4!r} {spacing / 4!r} "
                       f"{spacing!r} {duration * div})")
    return sources


def frequency_deck(pdk, c, div, stop, netlist):
    """Resolve both bounding edges of the final 256 CLK_OUT periods at solver points."""
    period = 1 / (c["f_mhz"] * 1e6)
    return "\n".join([
        *pvt.circuit(pdk, "run 2 clock endpoint refinement", c, netlist),
        f"Ven en 0 pwl(0 0 10n {c['vdd']})", *markers(period, div, stop),
        *pvt.run.seeded_crystal(pvt.xtal(c)), "Xx xin xout xtal",
        *pvt.verdicts.charge_integrator_lines("Vdd"),
        ".options method=trap", pvt.SAVE, ".control",
        f"tran {period / div!r} {stop!r} {stop - 300 * period!r} {period / div!r}",
        *pvt.VECTORS, "write tail.raw vd im clock", ".endc", ".end", "",
    ])


def control_deck(c, div, stop, error):
    """Lossless tank of analytically known frequency and initial amplitude."""
    period = 1 / (c["f_mhz"] * 1e6)
    f = (1 + error * 1e-6) / period
    return "\n".join([
        "* known-frequency LC control", f"L1 tank 0 {1 / (1e-12 * (math.tau * f)**2)!r} ic=0",
        "C1 tank 0 1p ic=1", *markers(period, div, stop),
        ".options method=trap", ".control",
        f"tran {period / div!r} {stop!r} {stop - 300 * period!r} {period / div!r} uic",
        "let im = v(tank)", "let vd = v(tank)",
        f"let clock = {c['vdd'] / 2} * (1 + tanh(10 * (v(tank) - 0.25)))",
        "write tail.raw vd im clock", ".endc", ".end", "",
    ])


def passive_trials(measured):
    """The least margin and the slowest growth among the unrun rows of each crystal."""
    with gzip.open(pvt.AC_RECORD / "passive-below-typical.csv.gz", "rt") as stream:
        by_crystal = {"N": [], "H": []}
        for r in csv.DictReader(stream):
            c = pvt.condition(*(r[k] for k in pvt.margin.CONDITION_KEYS))
            if pvt.key(c) not in measured:
                by_crystal[c["crystal"]].append((c, r))
    selected = {}
    for group in by_crystal.values():
        for field in ("margin", "sigma_per_s"):
            c, _ = min(group, key=lambda p: float(p[1][field]))
            selected[pvt.key(c)] = c
    return selected


def passive_seed(unit):
    return {"condition": unit["condition"], "input": pvt.input_ref(unit),
            "tail_sha256": unit["provenance"]["output_sha256"]["tail.raw"],
            "irms_a": unit["clock"]["window_amplitude"]["irms_a"]}


def check_receipt(group, meta, info):
    if info.get("exit_code") != 0:
        raise ValueError("simulator receipt lacks a successful exit")
    if info.get("job_id") == "local-54-" + group:
        # Local subprocess receipts record the exit code directly.
        info = {"unit_status": "pass", **info}
    elif not (info.get("job_id") or "").startswith("klt-sim-"):
        raise ValueError("missing or invalid fleet job ID")
    pvt.check_report(group, meta, info)


def orbit_grid(rms):
    # The real-Q current only seeds the independent forced-port search.
    center = math.sqrt(2) * sum(rms) / 2
    return [center * factor for factor in pvt.AROUND]


def plans(group, work=None):
    measured = load(SOURCE / "startup-cases.json.gz")
    previous = load(SOURCE / "summary.json")
    required, _ = pvt.required_cases()
    pdk, source = pvt.find_pdk(), pvt.run.NETLIST.read_bytes()
    if hashlib.sha256(source).hexdigest() != NETLIST_SHA256 or pdk.version != previous["provenance"]["pdk_stamp"]:
        raise ValueError("campaign requires the baseline netlist and PDK")
    netlist = source.decode()
    freq = {pvt.key(v["condition"]) for k, v in previous["archived_nominal_step_pairs"].items()
            if k.endswith(("_typical", "_worst"))}
    missed = {uid for uid, case in measured.items() if "does not arrive" in case["reason"]}
    unbracketed = {uid for uid, case in measured.items() if "no stable root" in case["reason"]}
    sigma = pvt.growth_rates()
    if group in ("orbit", "passive-orbit"):
        seed_lines = {}
        if group == "orbit":
            seeds = {uid: measured[uid]["clock"]["window_amplitude"]["irms_a"]
                     for uid in freq | missed | unbracketed}
        else:
            trials = passive_trials(measured)
            seed_file = (work or HERE) / "passive-seeds.json"
            saved = load(seed_file if seed_file.is_file() else HERE / "passive-seeds.json")
            if {uid: row["condition"] for uid, row in saved.items()} != trials:
                raise ValueError("passive orbit selection differs from the real-Q trials")
            seeds = {uid: row["irms_a"] for uid, row in saved.items()}
            if work is not None and seed_file.is_file():
                # The worker's deck hash covers the exact seed receipt, even if
                # two different trials happened to measure the same current.
                seed_lines = {uid: SEED_PREFIX + json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n"
                              for uid, row in saved.items()}
        for uid, rms in sorted(seeds.items()):
            c = required[uid]
            grid = orbit_grid(rms)
            for i, current in enumerate(grid):
                for div in pvt.periodic.DIVS:
                    deck = pvt.forced_deck(pdk, c, current, div, netlist)
                    yield f"{uid}_i{i}_t{div}", seed_lines.get(uid, "") + deck, {
                        "condition": c, "div": div, "grid_a": grid, "current_a": current}
    elif group == "frequency":
        for uid in sorted(freq):
            c = required[uid]
            stop = pvt.stop_time(c, sigma)
            for div in (200, 400):
                yield f"{uid}_f{div}", frequency_deck(pdk, c, div, stop, netlist), {
                    "condition": c, "div": div, "stop_s": stop}
    elif group == "standby":
        for uid, c in pvt.standby_cases().items():
            if pvt.key(c) in unbracketed:
                name = uid.split("_", 1)[0]
                pin, _, _ = pvt.STANDBY_RUNS[name]
                times = pvt.standby_times(c, sigma)
                yield uid, pvt.standby_deck(pdk, c, times, netlist, pin), {
                    "condition": c, "run": name, "pin": pin, "t_off_s": times[0],
                    "stop_s": times[1], "div": pvt.STANDBY_DIV}
    elif group in ("startup", "passive"):
        ids = passive_trials(measured) if group == "passive" else missed | unbracketed
        for uid in sorted(ids, key=lambda k: (k not in missed, k)):
            c = required[uid]
            div, stop = pvt.DIV[c["crystal"]], pvt.stop_time(c, sigma)
            if group == "startup":
                original = pvt.start_deck(pdk, c, div, stop, netlist)
                if hashlib.sha256(original.encode()).hexdigest() != measured[uid]["input"]["deck_sha256"]:
                    raise ValueError(f"{uid}: start-up stimulus differs from the archived deck")
            yield uid, pvt.start_deck(pdk, c, div, stop, netlist, save_solver=True), {
                "condition": c, "div": div, "stop_s": stop, "esr_ohm": None}
    elif group == "control":
        for x in ("N", "H"):
            c, esr = pvt.condition(x), pvt.run.ESR_CONTROL[x]
            yield f"fail_{x}", pvt.start_deck(pdk, c, 200, 0.4e-3, netlist, esr), {
                "condition": c, "div": 200, "stop_s": 0.4e-3, "esr_ohm": esr}
    elif group == "clock-control":
        c = pvt.condition("H")
        stop = 500 / (c["f_mhz"] * 1e6)
        for error in (0, 200):
            for div in (200, 400):
                yield f"lc{error}_t{div}", control_deck(c, div, stop, error), {
                    "condition": c, "div": div, "stop_s": stop, "injected_ppm": error}


def write_unit(group, dest, plan):
    uid, deck, meta = plan
    path = dest / group / uid
    path.mkdir(parents=True, exist_ok=True)
    if (path / "receipt.json").exists():
        if (path / "deck.spice").read_text() != deck:
            raise ValueError(f"{path}: existing receipt belongs to another deck")
        return path
    (path / "deck.spice").write_text(deck)
    pvt.run.dump(path / "meta.json", dict(meta, uid=uid, kind=group,
                 deck_sha256=hashlib.sha256(deck.encode()).hexdigest()))
    return path


def write(group, dest, selected=None):
    units = {plan[0]: plan for plan in plans(group, dest)}
    return [write_unit(group, dest, units[k]) for k in dict.fromkeys(selected or units)]


#: Groups of multi-millisecond transients. They need the 7200 s profile.
LONG = ("frequency", "startup", "standby", "passive")


def deck_outputs(deck):
    return re.findall(r"^write (\S+\.raw)", deck, re.M)


def write_jobs(group, dest, selected=None):
    """One ``klt sim`` request per batch job; ``collect.py --fleet`` reads them back."""
    units = {plan[0]: plan for plan in plans(group, dest)}
    ids = list(dict.fromkeys(selected or units))
    netlist = pvt.run.NETLIST.read_bytes()
    long = group in LONG
    batch = pvt.run.SIMLONG_BATCH if long else {"job_timeout_s": pvt.JOB_TIMEOUT}
    timeout = 7000 if long else pvt.UNIT_TIMEOUT
    # A long job holds one unit per worker so that none waits behind another.
    jobs = math.ceil(len(ids) / (16 if long else 96))
    written = []
    for j in range(jobs):
        mine = ids[j::jobs]
        where = dest / group / f"job-{j:02d}"
        hashes = pvt.run.write_request(
            where, {u: (units[u][1], deck_outputs(units[u][1]), timeout) for u in mine},
            max_workers=16, batch=batch)
        pvt.run.write_inputs(where, group, netlist, hashes)
        pvt.run.dump(where / "meta.json", {u: dict(units[u][2], uid=u, kind=group,
                                                   deck_sha256=hashes[u]) for u in mine})
        written.append(where)
    return written


def ngspice_init():
    lines = (pvt.run.SIM / "spiceinit").read_text().splitlines()
    return [s for s in lines if s and not s.startswith("*")] + ["set num_threads=1"]


def run_local(path, group):
    """Run in a fresh unit directory so an old waveform cannot enter its receipt."""
    if (path / "receipt.json").exists() or list(path.glob("*.raw")):
        raise ValueError(f"{path}: use a fresh destination for a new simulation")
    pdk = pvt.find_pdk()
    version = subprocess.check_output(["ngspice", "--version"], text=True)
    match = re.search(r"ngspice-([\d.]+)", version)
    if not match or match.group(1) != ENGINE_VERSION:
        raise ValueError(f"campaign requires ngspice {ENGINE_VERSION}")
    init = ngspice_init()
    with (path / ".spiceinit").open("x") as stream:
        stream.write("\n".join(init) + "\n")
    start = time.monotonic()
    with (path / "stdout.log").open("w") as log:
        process = subprocess.run(["ngspice", "-b", "deck.spice"], cwd=path, stdout=log,
                                 stderr=subprocess.STDOUT, env={**os.environ, "PDK_ROOT": str(pdk.path.parent),
                                                               "OMP_NUM_THREADS": "1"})
    hashes = {}
    for raw in path.glob("*.raw"):
        with raw.open("rb") as stream:
            digest = hashlib.sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
            hashes[raw.name] = digest.hexdigest()
    receipt = path / "receipt.pending.json"
    pvt.run.dump(receipt, {
        "job_id": "local-54-" + group, "exit_code": process.returncode,
        "duration_s": round(time.monotonic() - start, 2), "output_sha256": hashes,
        "engine_version": match.group(1), "pdk_stamp": pdk.version, "ngspice_init": init,
        "netlist_sha256": NETLIST_SHA256, "deck_sha256": hashlib.sha256((path / "deck.spice").read_bytes()).hexdigest()})
    receipt.replace(path / "receipt.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=GROUPS)
    parser.add_argument("destination", type=Path)
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--unit", action="append", help="request only the named unit (repeatable)")
    which.add_argument("--debug-unit", help="write and run this one unit locally")
    args = parser.parse_args()
    if args.debug_unit:
        for path in write(args.group, args.destination, [args.debug_unit]):
            run_local(path, args.group)
    else:
        for where in write_jobs(args.group, args.destination, args.unit):
            print(f"klt sim {where}/request.json --backend batch --wait-for-capacity 600 "
                  f"-o {where}/out --report-out {where}/report.json")
