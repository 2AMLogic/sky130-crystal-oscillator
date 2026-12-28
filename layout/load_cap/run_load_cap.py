#!/usr/bin/env python3
"""Draw, check, extract and budget the load capacitor; write an evidence record.

    .venv/bin/python layout/load_cap/run_load_cap.py --record <id>   # new record
    .venv/bin/python layout/load_cap/run_load_cap.py --compare <dir> # re-run, diff
    python3 layout/load_cap/run_load_cap.py --check <dir>            # no tools

Needs `klt` at the `layout/toolchain.json` pin (run with that environment's
python, which also has `klayout`), a KLayout application, Magic, ngspice and
the sky130A PDK under $PDK_ROOT (default ~/.ciel). Records are append-only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import freq  # noqa: E402

PDK_ROOT = Path(os.environ.get("PDK_ROOT", Path.home() / ".ciel"))
PDK = PDK_ROOT / "sky130A"
CORNERS = ("low", "nom", "high")
# Magic extraction styles bounding interconnect capacitance.
MAGIC_STYLES = {"nom": "ngspice()", "hrhc": "ngspice(hrhc)", "lrlc": "ngspice(lrlc)"}
CONTROL_LEVELS = ("poly", "li1", "met1", "met2", "met3", "met4")
BLOCKS = {
    "nfet": ("mos_array", "nfet_g"),
    "pfet": ("mos_array", "pfet_g"),
    "dn": ("diode", "dn"),
    "dp": ("diode", "dp"),
}
DRC_CELLS = ("cap_m3", "cap_m4", "pin_xin", "drc_control")


def run(cmd: list[str], cwd: Path, ok: tuple[int, ...] = (0,), env: dict | None = None,
        merge: bool = False) -> str:
    done = subprocess.run(cmd, cwd=cwd, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT if merge else subprocess.PIPE,
                          stdin=subprocess.DEVNULL, env={**os.environ, **(env or {})})
    if done.returncode not in ok:
        raise SystemExit(f"{' '.join(cmd)}\nexit {done.returncode}\n{done.stdout[-3000:]}\n{done.stderr[-3000:]}")
    return done.stdout


def save(path: Path, text: str, work: Path) -> None:
    """Write a report without this machine's paths."""
    for found, shown in ((str(work), "."), (str(PDK_ROOT), "$PDK_ROOT"), (str(Path.home()), "$HOME")):
        text = text.replace(found, shown)
    path.write_text(text)


# --- generation ---------------------------------------------------------------

def draw_all(klt: str, work: Path) -> None:
    import draw

    params = {
        "nfet": {**draw.NFET, "gate_contact": True}, "pfet": {**draw.PFET, "gate_contact": True},
        "dn": {"kind": "n_psub", "width_um": draw.DIODE_UM, "length_um": draw.DIODE_UM},
        "dp": {"kind": "p_nwell", "width_um": draw.DIODE_UM, "length_um": draw.DIODE_UM},
    }
    for key in ("nfet", "pfet"):
        params[key].update(rows=1, cols=1, dummy=0, add_guard_ring=True, topology="array")
    blocks = {}
    for key, (generator, cell) in BLOCKS.items():
        out = run([klt, "gen", generator, "--pdk", "sky130A", "--pdk-root", str(PDK_ROOT),
                   "--params", json.dumps(params[key]), "--cell-name", cell,
                   "-o", f"{cell}.gds", "--format", "json"], work)
        blocks[key] = (work / f"{cell}.gds", json.loads(out))
    for level in ("m3", "m4"):
        draw.write_capacitor(level, work / f"cap_{level}.gds")
    draw.write_pin(work / "pin_xin.gds", blocks)
    for level in CONTROL_LEVELS:
        draw.write_pin(work / f"pin_control_{level}.gds", blocks, level)
    draw.write_drc_control(work / "drc_control.gds")


# --- tools --------------------------------------------------------------------

def drc(klt: str, work: Path, out: Path) -> None:
    native = ["--engine", "klayout", "--pdk", "sky130A", "--pdk-root", str(PDK_ROOT), "--omit-deck-output"]
    for var in ("feol=1", "beol=1", "offgrid=1", "seal=0", "thr=2"):
        native += ["--deck-var", var]  # capm/cap2m rules sit in the FEOL block
    for cell in DRC_CELLS:
        for name, extra in (("curated", ["--deck", "sky130"]), ("pdk", native)):
            # 3 = violations, 4 = klt could not establish coverage of a clean run
            text = run([klt, "drc", f"{cell}.gds", *extra, "--format", "json"], work, ok=(0, 3, 4))
            save(out / f"{cell}.drc.{name}.json", text, work)


def extract(klt: str, work: Path, out: Path) -> None:
    for cell in ("cap_m3", "cap_m4", "pin_xin"):
        text = run([klt, "extract", f"{cell}.gds", "--deck", "sky130", "--parasitics",
                    "-o", f"{cell}.klt.spice", "--format", "json"], work)
        save(out / f"{cell}.extract.json", text, work)


def magic(work: Path, cell: str, style: str) -> tuple[str, str]:
    scratch = work / f"magic_{cell}_{MAGIC_STYLES[style]}"
    scratch.mkdir()
    (scratch / "run.tcl").write_text("\n".join([
        "crashbackups stop", "drc off", f"gds read ../{cell}.gds", f"load {cell}", "select top cell",
        "extract do local", f"extract style {MAGIC_STYLES[style]}", "extract all",
        "ext2spice lvs", "ext2spice cthresh 0", "ext2spice -o out.spice",
        "antennacheck debug",  # without this, violations are not printed
        "antennacheck", "quit -noprompt", "",
    ]))
    log = run(["magic", "-dnull", "-noconsole", "-rcfile", str(PDK / "libs.tech/magic/sky130A.magicrc"), "run.tcl"],
              scratch, env={"PDK_ROOT": str(PDK_ROOT), "PDK": "sky130A"}, merge=True)  # violations print on stderr
    if "antennacheck finished." not in log:
        raise SystemExit(f"magic did not finish on {cell}:\n{log[-3000:]}")
    return (scratch / "out.spice").read_text(), log  # whole log: stderr interleaves early


def magic_all(work: Path, out: Path) -> None:
    for cell in ("cap_m3", "cap_m4"):
        for style in MAGIC_STYLES:
            save(out / f"{cell}.magic.{style}.spice", magic(work, cell, style)[0], work)
    for cell in ("pin_xin", *(f"pin_control_{x}" for x in CONTROL_LEVELS)):
        spice, log = magic(work, cell, "nom")
        save(out / f"{cell}.magic.antenna.txt", log, work)
        if cell == "pin_xin":
            save(out / f"{cell}.magic.nom.spice", spice, work)


def erc(klt: str, work: Path, out: Path) -> None:
    shutil.copy(HERE / "erc-antenna-spec.json", work / "erc-antenna-spec.json")
    for cell in ("pin_xin", *(f"pin_control_{x}" for x in CONTROL_LEVELS)):
        text = run([klt, "erc", f"{cell}.gds", "erc-antenna-spec.json", "--pdk", "sky130",
                    "--deck", "sky130", "--format", "json"], work, ok=(0, 3))
        save(out / f"{cell}.erc.json", text, work)


def sidewall(work: Path, out: Path) -> None:
    import antenna_sidewall

    for cell in ("pin_xin", *(f"pin_control_{x}" for x in CONTROL_LEVELS)):
        report = antenna_sidewall.check(str(work / f"{cell}.gds"))
        (out / f"{cell}.sidewall.json").write_text(json.dumps(report, indent=1) + "\n")


def spice_corners(work: Path, out: Path) -> None:
    """One AC operating point of the PDK's own MiM subcircuits per cap corner."""
    import draw

    cont = PDK / "libs.tech/combined/continuous"
    for corner in CORNERS:
        factor = 0 if corner == "nom" else 1
        lines = ["* MiM unit capacitance",
                 f".param mc_mm_switch=0 mc_pr_switch=0 mismatch_factor=0 sw_mm_cmim=0 "
                 f"process_mc_factor=0 corner_factor={factor}",
                 f'.include "{cont}/parameters_cap_{corner}.spice"']
        # only the two MiM subcircuits: the whole model file needs every parameter set
        text = (cont / "models_capacitors.spice").read_text()
        for name in ("cap_mim_m3_1", "cap_mim_m3_2"):
            lines.append(re.search(rf"^\.subckt\s+sky130_fd_pr__{name}\b.*?^\.ends[^\n]*", text, re.M | re.S)[0])
        for i, name in enumerate(("cap_mim_m3_1", "cap_mim_m3_2"), 1):
            # the model takes w and l in um (sw_cap_mim_ca is F/um^2)
            lines += [f"v{i} n{i} 0 dc 0 ac 1",
                      f"x{i} n{i} 0 sky130_fd_pr__{name} w={draw.UNIT_UM} l={draw.UNIT_UM}"]
        lines += [".control", "ac lin 1 1meg 1meg", "let c1 = -imag(i(v1))/(2*pi*1meg)", "let c2 = -imag(i(v2))/(2*pi*1meg)", "print c1", "print c2",
                  ".endc", ".end", ""]
        (work / f"mim_{corner}.spice").write_text("\n".join(lines))
        log = run(["ngspice", "-b", f"mim_{corner}.spice"], work)
        save(out / f"mim_{corner}.ngspice.spice", "\n".join(lines), work)
        save(out / f"mim_{corner}.ngspice.txt",
             "".join(ln + "\n" for ln in log.splitlines() if ln.startswith(("c1 =", "c2 ="))), work)


# --- analysis (committed reports only) ----------------------------------------

def load(rec: Path, name: str) -> dict:
    return json.loads((rec / name).read_text())


def magic_caps(path: Path) -> dict:
    """Total parasitic capacitance (fF) per unordered node pair."""
    found: dict[str, float] = {}
    for _, a, b, value, unit in re.findall(r"^(C\d+) (\S+) (\S+) ([\d.]+)([fp])", path.read_text(), re.M):
        key = "-".join(sorted((a, b)))
        found[key] = found.get(key, 0.0) + float(value) * (1000 if unit == "p" else 1)
    return found


def pin_devices(devices: list[dict]) -> dict:
    """Device count per class and checked connection (FET source/drain are unwired).

    Diode terminals are `a` anode and `c` cathode, so polarity and rail show.
    """
    def net(name: str) -> str:
        return "(unnamed)" if re.match(r"\\?\$", name) else name

    found: dict[str, int] = {}
    for d in devices:
        nets = d["nets"]
        if "g" in nets:
            key = f"{d['class']} g={net(nets['g'])} b={net(nets['b'])}"
        elif "c" in nets:
            key = f"{d['class']} a={net(nets['a'])} c={net(nets['c'])}"
        else:
            key = f"{d['class']} {','.join(sorted(net(n) for n in nets.values()))}"
        found[key] = found.get(key, 0) + 1
    return dict(sorted(found.items()))


def expected_pin_devices(nfet_fingers: int, pfet_fingers: int, units: int) -> dict:
    return {
        "diode_pd2nw_05v5 a=XIN c=VDD": 1,
        "diode_pw2nd_05v5 a=VSS c=XIN": 1,
        "nfet g=XIN b=VSS": nfet_fingers,
        "pfet g=XIN b=(unnamed)": pfet_fingers,  # the nwell is not wired here
        "sky130_fd_pr__model__cap_mim VSS,XIN": units,
    }


def analyse(rec: Path) -> dict:
    out: dict = {"levels": {}, "drc": {}, "antenna": {}}
    for cell in DRC_CELLS:
        out["drc"][cell] = {}
        for deck in ("curated", "pdk"):
            r = load(rec, f"{cell}.drc.{deck}.json")
            out["drc"][cell][deck] = {
                "status": r["status"], "violations": r["violation_count"],
                "rules_fired": sorted({v["rule"] for v in r["violations"]}),
            }
    curated = load(rec, "cap_m3.drc.curated.json")["coverage"]
    out["drc"]["curated_unmodeled_rules"] = curated["unmodeled_rules"]

    meta = load(rec, "geometry.json")
    for level in ("m3", "m4"):
        model = {"m3": 0, "m4": 1}[level]
        farads = {}
        for corner in CORNERS:
            values = re.findall(r"= ([\d.e+-]+)", (rec / f"mim_{corner}.ngspice.txt").read_text())
            farads[corner] = float(values[model]) * meta["units"]
        c_mim = {k: round(v * 1e12, 6) for k, v in farads.items()}
        report = load(rec, f"cap_{level}.extract.json")
        devices = report["devices"]
        nets = {n["net"]: n for n in report["parasitics"]["nets"]}
        magic = {s: magic_caps(rec / f"cap_{level}.magic.{s}.spice") for s in MAGIC_STYLES}
        plates = {
            "klt_nom": {"bottom_CB": nets["CB"]["capacitance_ff"], "top_CT": nets["CT"]["capacitance_ff"]},
            **{f"magic_{s}": {"bottom_CB": round(c.get("CB-VSS", 0.0), 4), "top_CT": round(c.get("CT-VSS", 0.0), 4),
                              "plate_to_plate_extra": round(c.get("CB-CT", 0.0), 4)} for s, c in magic.items()},
        }
        top_par = max(p["top_CT"] for p in plates.values()) / 1000
        out["levels"][level] = {
            "device_class": sorted({d["class"] for d in devices}),
            "devices": len(devices),
            "device_nets": sorted({f"{d['nets']['a']},{d['nets']['b']}" for d in devices}),
            "klt_extracted_pf": round(sum(d["params"]["c_f"] for d in devices) * 1e12, 6),
            "magic_models": sorted(set(re.findall(r"sky130_fd_pr__cap_mim_\w+",
                                                  (rec / f"cap_{level}.magic.nom.spice").read_text()))),
            "model_pf": c_mim,
            "model_rel": {k: round(v / c_mim["nom"], 5) for k, v in c_mim.items()},
            "plate_to_substrate_ff": plates,
            "top_par_used_pf": round(top_par, 6),
            "drawn_bbox_um": meta["bbox_um"][level],
            "drawn_area_um2": round(meta["bbox_um"][level][0] * meta["bbox_um"][level][1], 1),
            "frequency": freq.spread(c_mim, top_par),
        }
    m3 = out["levels"]["m3"]
    out["options"] = freq.options(m3["model_rel"], m3["model_pf"], m3["top_par_used_pf"],
                                  m3["model_pf"]["nom"] / m3["drawn_area_um2"])
    out["pin_cell_devices"] = pin_devices(load(rec, "pin_xin.extract.json")["devices"])
    out["pin_cell_expected"] = expected_pin_devices(
        meta["gate_assumed"]["nfet"]["fingers"], meta["gate_assumed"]["pfet"]["fingers"], meta["units"])

    for cell in ("pin_xin", *(f"pin_control_{x}" for x in CONTROL_LEVELS)):
        log = (rec / f"{cell}.magic.antenna.txt").read_text()
        e = load(rec, f"{cell}.erc.json")
        side = load(rec, f"{cell}.sidewall.json")
        gate = e["gates"][0]
        names = [x["name"] for x in load(HERE, "erc-antenna-spec.json")["stackup"]]
        out["antenna"][cell] = {
            "magic": [{"plane": p, "ratio": float(r), "limit": float(m)} for p, r, m in re.findall(
                r"violation detected at plane (\S+)\s+Effective antenna ratio ([\d.]+) > limit ([\d.]+)", log)],
            "klt_erc": {"status": e["status"], "gates": e["gate_count"], "verdict": gate["antenna_verdict"],
                        "levels": {n: {"ratio": round(x["antenna_ratio"], 3), "verdict": x["verdict"]}
                                   for n, x in zip(names, gate["levels"])}},
            "sidewall": {"violations": side["violations"], "gate_area_um2": side["gate_area_um2"],
                         "verdicts": {n: x["verdict"] for n, x in side["levels"].items()},
                         "levels": {n: x["ratio"] for n, x in side["levels"].items()}},
        }
    return out


def verify_claims(s: dict) -> list[str]:
    """Every pass the record claims, and every control that must fail."""
    bad = []
    for cell in DRC_CELLS[:-1]:
        for deck, r in s["drc"][cell].items():
            if r["violations"]:
                bad.append(f"{cell}: {deck} DRC violations {r['rules_fired']}")
    for deck, needed in (("curated", {"capm.width.1", "capm2.width.1", "capm.enclosing.via3.1",
                                      "capm2.enclosing.via4.1"}),
                         ("pdk", {"capm.1", "cap2m.1", "capm.4", "cap2m.4"})):
        missing = needed - set(s["drc"]["drc_control"][deck]["rules_fired"])
        if missing:
            bad.append(f"DRC control: {deck} did not fire {sorted(missing)}")
    for level, cls in (("m3", "sky130_fd_pr__model__cap_mim"), ("m4", "sky130_fd_pr__model__cap_mim_m4")):
        x = s["levels"][level]
        if x["device_class"] != [cls] or x["device_nets"] != ["CB,CT"]:
            bad.append(f"{level}: extracted {x['device_class']} on {x['device_nets']}")
    if s["pin_cell_devices"] != s["pin_cell_expected"]:
        bad.append(f"pin cell devices: {s['pin_cell_devices']}, expected {s['pin_cell_expected']}")
    if not s["options"]["drawn_plus_board_plus_trim"]["covers"]:
        bad.append("trim: the bank does not reach the marked frequency at every corner")
    pin = s["antenna"]["pin_xin"]
    graded = {n: x for n, x in pin["klt_erc"]["levels"].items() if n != "poly"}
    side = pin["sidewall"]
    if side["gate_area_um2"] <= 0 or any(v != "pass" for v in side["verdicts"].values()):
        bad.append("pin cell: sidewall check found no gate, or a level does not pass")
    if pin["magic"] or any(x["verdict"] != "pass" for x in graded.values()):
        bad.append("pin cell: antenna violation or ungraded level")
    for level in CONTROL_LEVELS:
        c = s["antenna"][f"pin_control_{level}"]
        if level not in c["sidewall"]["violations"]:
            bad.append(f"control {level}: sidewall check silent")
        if level != "poly" and c["klt_erc"]["verdict"] != "violate":
            bad.append(f"control {level}: klt erc silent")
        if level != "poly" and not c["magic"]:
            bad.append(f"control {level}: magic silent")
    return bad


def require_pinned(build: dict, pinned: str) -> None:
    """Evidence is only recorded from a clean build of the pinned commit."""
    if build.get("git_commit") != pinned or build.get("dirty"):
        raise SystemExit(
            f"installed klt is commit {build.get('git_commit')} (dirty={build.get('dirty')}), "
            f"the pin is {pinned}; install the pin from layout/toolchain.json"
        )


def versions(klt: str, work: Path) -> dict:
    from toolchain_pin import check

    nodeinfo = json.loads((PDK / ".config/nodeinfo.json").read_text())
    banner = check(klt)
    build = json.loads(run([klt, "version", "--format", "json"], work))
    pinned = load_pin()["klt_last_verified_commit"]
    require_pinned(build, pinned)
    return {
        "klt": banner,
        "klt_commit": build["git_commit"],  # what the installed build reports
        "klt_pin_commit": pinned,
        "klayout_app": run(["klayout", "-v"], work).strip(),
        "magic": run(["magic", "--version"], work).strip(),
        "ngspice": next(ln for ln in run(["ngspice", "-v"], work).splitlines() if "ngspice-" in ln).strip("* "),
        "open_pdks": nodeinfo["commit"]["open_pdks"],
    }


def load_pin() -> dict:
    return json.loads((HERE.parent / "toolchain.json").read_text())


def produce(klt: str, out: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        tools = versions(klt, work)
        draw_all(klt, work)
        import draw
        import klayout.db as db

        bbox = {}
        for level in ("m3", "m4"):
            layout = db.Layout()
            layout.read(str(work / f"cap_{level}.gds"))
            # the capacitor alone: drop the VSS tap drawn for extraction
            box = db.Box()
            for name in (draw.LEVELS[level][0], draw.LEVELS[level][3]):
                box += layout.top_cell().bbox(layout.layer(*draw.LAYERS[name]))
            bbox[level] = [round(box.width() * layout.dbu, 3), round(box.height() * layout.dbu, 3)]
        (out / "geometry.json").write_text(json.dumps({
            "unit_um": draw.UNIT_UM, "units": draw.COLS * draw.ROWS, "columns": draw.COLS, "rows": draw.ROWS,
            "plate_area_um2": round(draw.COLS * draw.ROWS * draw.UNIT_UM**2, 2), "bbox_um": bbox,
            "gate_assumed": {"nfet": draw.NFET, "pfet": draw.PFET}, "clamp_diode_um": draw.DIODE_UM,
        }, indent=1) + "\n")
        (out / "gds").mkdir()
        for cell in ("cap_m3", "cap_m4", "pin_xin"):
            shutil.copy(work / f"{cell}.gds", out / "gds" / f"{cell}.gds")
        drc(klt, work, out)
        extract(klt, work, out)
        magic_all(work, out)
        erc(klt, work, out)
        sidewall(work, out)
        spice_corners(work, out)
        (out / "tools.json").write_text(json.dumps(tools, indent=1) + "\n")
    summary = analyse(out)
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    digests = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out)}"
               for p in sorted(out.rglob("*")) if p.is_file()]
    (out / "SHA256SUMS").write_text("\n".join(digests) + "\n")


def differences(a, b, at: str = "") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        return [d for k in sorted(set(a) | set(b)) for d in differences(a.get(k), b.get(k), f"{at}/{k}")]
    return [] if a == b else [f"{at}: recorded {a!r}, now {b!r}"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--record", help="new record id under records/")
    mode.add_argument("--compare", type=Path, help="re-run all tools and diff against this record")
    mode.add_argument("--check", type=Path, help="verify digests and recompute a record's numbers")
    ap.add_argument("--klt", default=str(Path(sys.executable).with_name("klt")))
    args = ap.parse_args()

    if args.check:
        rec, bad = args.check, []
        for line in (rec / "SHA256SUMS").read_text().splitlines():
            digest, name = line.split("  ", 1)
            if hashlib.sha256((rec / name).read_bytes()).hexdigest() != digest:
                bad.append(f"digest mismatch: {name}")
        recorded = load(rec, "summary.json")
        fresh = json.loads(json.dumps(analyse(rec)))
        bad += differences(recorded, fresh) + verify_claims(fresh)
    elif args.compare:
        with tempfile.TemporaryDirectory() as tmp:
            produce(args.klt, Path(tmp))
            fresh = load(Path(tmp), "summary.json")
            bad = differences(load(args.compare, "summary.json"), fresh) + verify_claims(fresh)
    else:
        out = HERE / "records" / args.record
        out.mkdir(parents=True)  # append-only: an existing record is never rewritten
        produce(args.klt, out)
        bad = verify_claims(load(out, "summary.json"))
    for item in bad:
        print(f"FAIL {item}")
    print("ok" if not bad else f"{len(bad)} failure(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
