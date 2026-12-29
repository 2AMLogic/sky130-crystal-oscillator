"""Compose, run and read the noise-qualification experiments (issue #5).

From the repository root (``sim/noise/README.md`` gives the sequence):

    python3 sim/noise/run.py device          # one local unit, both devices
    python3 sim/noise/run.py compose         # crystal decks + klt sim request
    python3 sim/noise/run.py read-crystal DIR
    python3 sim/noise/run.py read-jitter DIR

Everything a run writes goes to a new ``sim/noise/_build/<kind>-<stamp>/``
(not committed). The committed ``sim/noise/results-*.json`` are the record and
are never written here: each new result is compared with them. Publishing a new
record means copying it in under a new name.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
import tempfile
import time
from bisect import bisect_left
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from harness import noise, pdk, spice  # noqa: E402

BUILD = HERE / "_build"
# (hold, record, fastest shaped pole, Welch length) of the two device records.
DEVICE_RUNS = {"coarse": (1e-7, 4e-3, 5e6, 16384), "fine": (2e-9, 40e-6, math.inf, 8192)}
BANDS = ((1e4, 1e5), (1e5, 1e6), (1e6, 1e7), (1e7, 1e8))
T_PLANT = 30e-3
T_RATE = 200e-6
T_JITTER = 520e-6
UNIT_TIMEOUT_S = 3400
JOB_TIMEOUT_S = 3500
JITTER_PERIODS = 10000


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def new_run_dir(kind: str) -> Path:
    """A directory no earlier run has written to."""
    BUILD.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=f"{kind}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-", dir=BUILD))


def differences(old, new, path: str = "") -> list[str]:
    """Leaves of ``new`` that differ from the record ``old``; wall times are
    a property of the host, not of the result."""
    if isinstance(old, dict) and isinstance(new, dict):
        return [line for key in sorted(old.keys() | new.keys()) if not key.endswith("wall_s")
                for line in differences(old.get(key), new.get(key), f"{path}.{key}" if path else key)]
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        return [line for k, (a, b) in enumerate(zip(old, new)) for line in differences(a, b, f"{path}[{k}]")]
    return [] if old == new else [f"{path}: recorded {old}, now {new}"]


def save(out: Path, name: str, record: dict) -> None:
    path = out / name
    with path.open("x") as handle:
        handle.write(json.dumps(record, indent=1) + "\n")
    print("wrote", path)
    reference = HERE / name
    if reference.is_file():
        found = differences(json.loads(reference.read_text()), record)
        print(f"{len(found)} values differ from {reference}")
        for line in found:
            print(" ", line)


def ngspice(deck: str, work: Path, name: str, outputs: list[str]) -> float:
    """Run ``deck`` in ``work``. Every export named in ``outputs`` must be new:
    ngspice exits 0 after a failed ``write``."""
    work.mkdir(parents=True, exist_ok=True)
    (work / ".spiceinit").write_text((HERE.parent / "spiceinit").read_text())
    path = work / f"{name}.spice"
    path.write_text(deck)
    for output in outputs:
        (work / output).unlink(missing_ok=True)
    start = time.time()
    try:
        spice.run_batch(path, [work / output for output in outputs], UNIT_TIMEOUT_S)
    except spice.BenchError as exc:
        raise SystemExit(f"{name}: {exc}") from exc
    return time.time() - start


def interp_loglog(xs, ys, x: float) -> float:
    k = min(max(bisect_left(xs, x), 1), len(xs) - 1)
    a = math.log(x / xs[k - 1]) / math.log(xs[k] / xs[k - 1])
    return math.exp((1 - a) * math.log(ys[k - 1]) + a * math.log(ys[k]))


def device() -> None:
    install = pdk.find_pdk(HERE.parent)
    lib = str(install.model_lib)
    out = new_run_dir("device")
    work = out / "op"

    # Load-resistor supplies that put |VDS| at VBIAS.
    op = ["* op", f'.lib "{lib}" tt', f".temp {noise.TEMP_C!r}"]
    for name in noise.DEVICES:
        op += noise.device_circuit(name)[:2]
        op.append(f"Vs{name} d{name} 0 {noise.DEVICES[name]['sign'] * noise.VBIAS!r}")
    op += [".control", "op", *[f"print i(vs{n})" for n in noise.DEVICES], ".endc", ".end", ""]
    ngspice("\n".join(op), work, "op", [])
    currents = {}
    for line in (work / "op.log").read_text().splitlines():
        for name in noise.DEVICES:
            if line.startswith(f"i(vs{name}) ="):
                currents[name] = -float(line.split("=")[1])
    if set(currents) != set(noise.DEVICES):
        raise SystemExit(f"op: currents read for {sorted(currents)} only, see {work / 'op.log'}")
    supplies = {n: noise.DEVICES[n]["sign"] * noise.VBIAS + noise.R_LOAD * currents[n] for n in noise.DEVICES}

    work = out / "ac"
    ac_wall = ngspice(noise.device_ac_deck(lib, supplies), work, "ac",
                      [f"{kind}_{n}.raw" for n in noise.DEVICES for kind in ("noise", "z")])
    ref, sources = {}, {}
    for name in noise.DEVICES:
        spec = noise.read_raw(work / f"noise_{name}.raw")
        z = noise.read_raw(work / f"z_{name}.raw")[f"v(d{name})"]
        f = [v.real if isinstance(v, complex) else v for v in spec["frequency"]]
        total = [v.real for v in spec["onoise_spectrum"]]
        flick_key = next(k for k in spec if k.endswith(".1overf") and f"x{name}." in k)
        flick = [v.real for v in spec[flick_key]]
        gain2 = [abs(v) ** 2 for v in z]
        k1, k2, kw = (min(range(len(f)), key=lambda k: abs(math.log(f[k] / x))) for x in (1e4, 1e6, 1e6))
        alpha = math.log(flick[k1] / gain2[k1] / (flick[k2] / gain2[k2])) / math.log(f[k2] / f[k1])
        sources[name] = {"white": (total[kw] - flick[kw]) / gain2[kw],
                         "a": flick[k1] / gain2[k1] * f[k1] ** alpha, "alpha": alpha}
        ref[name] = (f, total, flick)

    record = {"pdk_lib_sha256_16": sha(Path(lib)), "temp_c": noise.TEMP_C, "ac_wall_s": round(ac_wall, 1),
              "deck_sha256_16": {"ac": sha(work / "ac.spice")}, "runs": {}, "devices": {}}
    spectra = {}
    for label, (nt, t_end, pole_max, n_seg) in DEVICE_RUNS.items():
        work = out / label
        wall = ngspice(noise.device_tran_deck(lib, supplies, sources, nt, t_end, pole_max, "gear"), work, label,
                       ["tran.raw"])
        raw = noise.read_raw(work / "tran.raw")
        noise.require_stop(raw, t_end, label)
        dt = raw["time"][1] - raw["time"][0]
        skip = int(min(100e-6, t_end / 20) / dt)
        spectra[label] = {n: noise.welch(raw[f"v(d{n})"][skip:], dt, n_seg) for n in noise.DEVICES}
        record["runs"][label] = {"method": "gear", "nt_s": nt, "t_end_s": t_end, "wall_s": round(wall, 1)}
        record["deck_sha256_16"][label] = sha(work / f"{label}.spice")
        print(label, wall)
    for name, d in noise.DEVICES.items():
        f_ref, total, flick = ref[name]
        bands = []
        for lo, hi in BANDS:
            label = "coarse" if hi <= 1e6 else "fine"
            nt = DEVICE_RUNS[label][0]
            freqs, psd, segments = spectra[label][name]
            tran = noise.band_mean(freqs, psd, lo, hi)
            picked = [f for f in freqs if lo <= f < hi]
            expect = sum(interp_loglog(f_ref, total, f) for f in picked) / len(picked)
            hold = sum(interp_loglog(f_ref, total, f) * noise.sinc(f * nt) ** 2 for f in picked) / len(picked)
            diff = 10 * math.log10(tran / expect)
            bands.append({"lo_hz": lo, "hi_hz": hi, "segments": segments, "noise_v2_hz": expect,
                          "tran_v2_hz": tran, "diff_db": round(diff, 2),
                          "hold_rolloff_db": round(10 * math.log10(hold / expect), 2),
                          "within_1p5_db": abs(diff) <= 1.5})
        record["devices"][name] = {"w_um": d["w"], "l_um": d["l"], "vgs_v": d["sign"] * noise.VBIAS,
                                   "vds_v": d["sign"] * noise.VBIAS, "id_a": currents[name],
                                   "source": sources[name], "bands": bands}
        print(name, sources[name], [(b["lo_hz"], b["diff_db"]) for b in bands])
    save(out, "results-device.json", record)


def crystal_units() -> dict[str, tuple[str, int]]:
    units = {}
    for div in (100, 200):
        for label, source in (("quiet", None), ("dangling", "dangling"), ("series", "series"), ("trnoise", "trnoise")):
            units[f"rate_{label}_t{div}"] = noise.crystal_deck(
                step_div=div, t_end=T_RATE, source=source, amp="linear", tstep=1e-6)
        units[f"plant_quiet_t{div}"] = noise.crystal_deck(step_div=div, t_end=T_PLANT, source=None)
        for stream in (0, 1, 2):
            units[f"plant_s{stream}_t{div}"] = noise.crystal_deck(
                step_div=div, t_end=T_PLANT, source="series", stream=stream)
        for label, source in (("quiet", None), ("series", "series")):
            # 10 000 periods of the raw current at the solver's maximum step.
            units[f"jitter_{label}_t{div}"] = noise.crystal_deck(
                step_div=div, t_end=T_JITTER, t_start=100e-6, source=source, export="raw",
                tstep=1.0 / (noise.crystal()[0] * div))
    return units


def compose() -> None:
    out = new_run_dir("crystal")
    groups: dict[str, list] = {"plant": [], "short": []}
    for name, deck in crystal_units().items():
        (out / f"{name}.spice").write_text(deck)
        groups["plant" if name.startswith("plant") else "short"].append(
            {"id": name, "deck": f"{name}.spice", "outputs": ["out.raw"], "timeout_s": UNIT_TIMEOUT_S})
    for group, decks in groups.items():
        request = {"backend": "batch", "models": {"pdk": "sky130A"}, "decks": decks,
                   "batch": {"job_timeout_s": JOB_TIMEOUT_S, "capacity_wait_s": 600},
                   "options": {"max_workers": 8, "timeout_s": UNIT_TIMEOUT_S}}
        (out / f"{group}.json").write_text(json.dumps(request, indent=1) + "\n")
        print(out / f"{group}.json", len(decks), "decks")


def raw_of(directory: Path, unit: str) -> Path:
    found = sorted(directory.rglob(f"{unit}/**/out.raw"))
    if len(found) != 1:
        raise SystemExit(f"{unit}: {len(found)} out.raw under {directory}")
    return found[0]


def read_crystal(directory: Path) -> None:
    record = {"rate": {}, "plant": {}}
    for div in (100, 200):
        rates = {}
        for label in ("quiet", "dangling", "series", "trnoise"):
            path = raw_of(directory, f"rate_{label}_t{div}")
            raw = noise.read_raw(path)
            noise.require_stop(raw, T_RATE, path.parent.name)
            rates[label] = noise.growth_rate(raw)
        record["rate"][f"t{div}"] = {
            label: {"rate_per_s": round(r, 2), "diff_pct": round(100 * (r / rates["quiet"] - 1), 3)}
            for label, r in rates.items()}
        for label in ("quiet", "s0", "s1", "s2"):
            unit = f"plant_{label}_t{div}"
            path = raw_of(directory, unit)
            raw = noise.read_raw(path)
            noise.require_stop(raw, T_PLANT, unit)
            reading = noise.phase_reading(raw)
            reading["raw_sha256_16"] = sha(path)
            record["plant"][unit] = reading
            print(unit, round(reading["l_dbc_hz"], 2), reading["segments"])
    print(json.dumps(record["rate"], indent=1))
    save(new_run_dir("read-crystal"), "results-crystal.json", record)


def read_jitter(directory: Path) -> None:
    # Closed form for the plant S_phi = c/f^2: the variance of the phase
    # advance over one period T is 2 pi^2 c T.
    f_s = noise.crystal()[0]
    c = noise.PLANT_S_PHI * noise.OFFSET ** 2
    record = {"planted_closed_form_ps": math.sqrt(2 * math.pi ** 2 * c / f_s) / (2 * math.pi * f_s) * 1e12,
              "exact_period_ps": 1e12 / f_s}
    for div in (100, 200):
        for label in ("quiet", "series"):
            unit = f"jitter_{label}_t{div}"
            raw = noise.read_raw(raw_of(directory, unit))
            noise.require_stop(raw, T_JITTER, unit)
            periods = noise.rising_periods(raw["time"], raw["i(vsense)"])
            if len(periods) < JITTER_PERIODS:
                raise SystemExit(f"{unit}: {len(periods)} complete periods, need {JITTER_PERIODS}")
            periods = periods[:JITTER_PERIODS]
            record[unit] = {"periods": len(periods), "rms_jitter_ps": noise.rms_jitter(periods) * 1e12,
                            "mean_period_ps": sum(periods) / len(periods) * 1e12}
            print(unit, record[unit])
    save(new_run_dir("read-jitter"), "results-jitter.json", record)


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "device":
        device()
    elif command == "compose":
        compose()
    elif command == "read-crystal":
        read_crystal(Path(args[0]))
    elif command == "read-jitter":
        read_jitter(Path(args[0]))
    else:
        raise SystemExit(__doc__)
