#!/usr/bin/env python3
"""Spot check, not a run-2 verdict: running supply current of N and H at the
corner with the highest non-oscillating bias current in margin.csv.gz
(ff, R low, MIM low, 125 C, 1.98 V, nominal pads), real Q from enable.

    iact_spot.py decks DIR      (run from the repository root)
    klt sim DIR/request.json -o DIR/out --wait-for-capacity 600 --report-out DIR/report.json
    iact_spot.py collect DIR OUT.json
"""
import hashlib, json, math, sys
from pathlib import Path
sys.path[:0] = ["sim", "sim/pierce"]
import margin, run
from harness import fixtures, measure, passives, verdicts
from harness.pdk import find_pdk

VDD, TEMP, DIV = 1.98, 125, 100
CASES = {"N": (10, 1.5e-3), "H": (12, 3.5e-3)}  # rated C_L, record length


def deck(pdk, name, netlist):
    cl, stop = CASES[name]
    xtal = margin.fixture(name, 24, cl)
    period = 1 / 24e6
    cap = margin.pin_capacitance(cl, 2)
    return "\n".join([
        *run.head("I-ACT spot", pdk, passives.section_name("ff", "low", "low"), TEMP, VDD,
                  "01v8", netlist=netlist),
        f"Ven en 0 pwl(0 0 10n {VDD})",
        "X1 vdd 0 xin xout en clk pierce_osc",
        f"Ce1 xin 0 {cap!r}", f"Ce2 xout 0 {cap!r}",
        *run.seeded_crystal(xtal), "Xx xin xout xtal",
        *verdicts.charge_integrator_lines("Vdd"),
        ".options method=trap interp",
        ".save i(l.xx.lm) v(qsupply)",
        ".control",
        f"tran {period / 32!r} {stop!r} 0 {period / DIV!r}",
        "let im = i(l.xx.lm)", "let charge = v(qsupply)",
        "write out.raw im charge", ".endc", ".end", ""])


def collect(directory):
    inputs = json.loads((directory / "inputs.json").read_text())
    report = json.loads((directory / "report.json").read_text())
    out = {"netlist_sha256": inputs["netlist_sha256"], "deck_sha256": inputs["deck_sha256"],
           "job": report["environment"].get("remote"), "cases": {}}
    for name, (cl, stop) in CASES.items():
        w = run.read_raw(next(p for p in (directory / "out").rglob("out.raw")
                              if p.parent.name == name))
        t = w["time"]
        assert math.isclose(t[-1], stop, rel_tol=1e-9), "record is short"
        tail = {}
        for label, a, b in (("before", stop - 0.2e-3, stop - 0.1e-3), ("last", stop - 0.1e-3, stop)):
            idx = [i for i, x in enumerate(t) if a <= x <= b]
            i0, i1 = idx[0], idx[-1]
            tail[label] = {
                "i_vdd_mean_a": abs(w["charge"][i1] - w["charge"][i0]) / (t[i1] - t[i0]),
                "im_peak_a": max(abs(w["im"][i]) for i in idx)}
        out["cases"][name] = {"cl_pf": cl, "stop_s": stop, **tail}
    return out


if __name__ == "__main__":
    action, directory = sys.argv[1], Path(sys.argv[2])
    if action == "decks":
        pdk, source = find_pdk(), run.NETLIST.read_bytes()
        units = {n: (deck(pdk, n, source.decode()), ["out.raw"], 3400) for n in CASES}
        hashes = run.write_request(directory, units, max_workers=2, batch={"job_timeout_s": 3500})
        run.write_inputs(directory, "iact-spot", source, hashes)
    else:
        run.dump(Path(sys.argv[3]), collect(directory))
