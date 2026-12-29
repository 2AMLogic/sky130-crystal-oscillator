# Noise qualification (issue #5) — record of 2026-12-29

**Answer.** Neither the phase-noise row nor the period-jitter row can be checked
on an oscillator with these tools **today**. Both stay `OPEN`. Three building
blocks do work on sky130: a held noise source that does not damp a high-Q ring,
its agreement with `.noise` for one `nfet_01v8` and one `pfet_01v8` at a fixed
bias (with gear integration), and recovery of a planted phase noise on an ideal
crystal. No noise run of a transistor-level oscillator was made here.

Limits were committed before the runs: [`criteria.md`](criteria.md). Code:
[`../harness/noise.py`](../harness/noise.py) and [`run.py`](run.py). Nothing
here is deleted; a later record supersedes by saying why.

## 1. State of the sibling method

`2AMLogic/gf180-oscillator` at `bae034a9d32c5af6f27b270c9798ac831cbe4b53`
(`main` was one Loom resync ahead, with `sim/` unchanged). Section numbers are
those of its `sim/noise-qualification/README.md`. This is a reading of that
record, not a re-run of it, and not every section was read in full. Its
issue #6 is open.

**Shown there** (nominal crystal, `tt`, 25 °C, 3.30 V):

| Claim | Section |
|---|---|
| ngspice 47 has no `pss`; Xyce 7.10 has no oscillator or transient noise analysis | 1 |
| `TRNOISE` damps a high-Q ring numerically and globally, scaling with `1/NT` and `tmax^2` | 9, 13 |
| A held source on an unconnected RC leaves the growth rate unchanged; in series with the crystal it moved it by −2.4 to +5.8 % at `T/40` | 13 |
| The held source delivers `kT/C` (four streams, 0.964 ± 0.024) | 13 |
| Transient device sources calibrated against `.noise` at a fixed bias | 10, 22 |
| Held streams carry their own level at +10 kHz; some had run 5–8 dB low, and denser streams replaced them | 27 |
| A −120 dBc/Hz plant on the candidate reads −120.12 ± 0.73 dBc/Hz over twenty spectra at `T/800` | 43, 44 |
| Over eight realizations three source sets add in power to the stage's records in each edge and in the period jitter. The mean-edge sum at the row's band stood +1.94 ± 1.03 dB over the stage (record-by-record scatter 2.9 dB) | 52 |
| Period jitter of the candidate on the dense streams: 1.820 ps (`T/400`) and 1.889 ps (`T/800`), eight realizations each, 3.62 % apart, inside its 5 % rule. The row stayed `incomplete` | 29 |
| A measured current-to-edge path predicts several source groups' mean-edge noise to 0.11–1.10 dB; the NMOS bias branch is 2.09 dB short | 53 |

**Not proven there:**

| Open item | Section |
|---|---|
| Both DUT rows are `incomplete` | 53 |
| Period jitter of the output chain, an early control, did not converge with the step through `T/800` (the later dense-stream candidate is in the table above) | 21 |
| The +1.94 dB mean-edge difference of section 52 | 53 "What remains" |
| The deck's own +10 kHz reading moves with solver settings (step truncation) | 35 |
| White noise path, individual-edge residuals, record-to-record scatter | 53 "What remains" |
| Phase-noise row at its record length at `T/800`; corners, supply, load | 53 "What remains" |

## 2. Device noise: transient against `.noise`

`nfet_01v8` W/L 5/0.5 µm and `pfet_01v8` 10/0.5 µm, |VGS| = |VDS| = 0.9 V,
`tt`, 27 °C, 2 kΩ noiseless load. I_D = 99.9 µA (nfet), 0.64 µA (pfet: near
threshold). The source across drain-source is white plus a shaped 1/f current
fitted from `.noise`. Compared from **10 kHz to 100 MHz**; band means of the
output noise PSD, transient minus `.noise`, in dB. The hold's own roll-off is at
most −0.21 dB and is not removed.

| Band | nfet | pfet | Hold `NT` / record |
|---|---:|---:|---|
| 10–100 kHz | +0.22 | −0.01 | 100 ns / 4 ms |
| 0.1–1 MHz | +0.04 | +0.09 | 100 ns / 4 ms |
| 1–10 MHz | +0.06 | −0.05 | 2 ns / 40 µs |
| 10–100 MHz | −0.70 | −0.21 | 2 ns / 40 µs |

All within ±1.5 dB, with `method=gear`
([`results-device.json`](results-device.json)).

**Failures before that, both numerical:**

| Attempt | nfet (four bands) | pfet (four bands) |
|---|---|---|
| Trapezoidal, default tolerances ([file](results-device-trapezoidal.json)) | +1.43, +10.53, +0.10, −0.11 | +9.32, +14.72, +0.23, +0.56 |
| Trapezoidal, `chgtol=1e-11 trtol=100` (result file overwritten) | +40.7, +60.9, +40.0, +58.7 | +43.9, +58.4, +36.0, +58.2 |

The integration method was changed **after** the first results were seen. The
limit was not. The loose tolerances were tried because a run appeared to stall
while the host was heavily loaded (load average 35–60); with default tolerances the same decks finish.
The sibling was told about the trapezoidal result:
[gf180-oscillator#129](https://github.com/2AMLogic/gf180-oscillator/issues/129).

Wall time, this host (16 vCPU Xeon 8488C, shared): 41 s and 27 s.

## 3. Ideal ringing crystal

Series loop of the `N` crystal's motional branch (`f_s` 23.996 MHz, real Q) and
an ideal current-to-voltage amplifier with R_neg = 5 R_m, a held source at
`NT` = 4 ns in series. Its level at `f_s` plants
`S_phi` = 2e-12 rad²/Hz at 10 kHz (closed form in `noise.plant_voltage_psd`).
No `C_0`, buffer or transistor. Trapezoidal integration (ngspice default).

### 3.1 Growth rate with the source on

Linear amplifier, 1 mA seed, 200 µs; the closed-form rate is 3091.6 1/s.
Limit: 1 % of the noiseless rate. [`results-crystal.json`](results-crystal.json)

| Deck | `T/100` (1/s) | diff | `T/200` (1/s) | diff |
|---|---:|---:|---:|---:|
| Noiseless | 3088.59 | — | 3090.88 | — |
| Held, unconnected | 3088.64 | +0.002 % | 3090.88 | 0.000 % |
| Held, in series | 3083.45 | −0.17 % | 3094.71 | +0.12 % |
| `TRNOISE`, unconnected (contrast) | −1845.58 | −160 % | 1857.24 | −40 % |

The held source passes. `TRNOISE` fails on sky130 as it did on the sibling.

### 3.2 Planted phase noise

Limiting amplifier, 30 ms, 28 half-overlapped 2 ms segments; bins of 7–13 kHz
scaled by `(f/10 kHz)^2` (this assumes the plant's 1/f² law; a measurement of
an unknown spectrum must not). Plant −120 dBc/Hz, limit ±1.5 dB.

| Run | `T/100` (dBc/Hz) | `T/200` (dBc/Hz) |
|---|---:|---:|
| Stream 0 | −119.99 | −119.77 |
| Stream 1 | −120.04 | −119.97 |
| Stream 2 | −120.50 | −120.75 |
| Mean of the three | −120.18 | −120.16 |
| Noiseless | −178.6 | −180.6 |

All six readings pass. The halved step moves the mean by 0.02 dB (limit 0.5),
and the noiseless floor is about 58 dB under the plant.

**Correction (PR #15 review).** `carrier_offset_hz` in
[`results-crystal.json`](results-crystal.json) has the wrong sign. The offset,
signal minus the 23.996 MHz mixer reference, is the **negative** of each
recorded value: about −7.89 kHz at `T/100` and −1.97 kHz at `T/200`. The file
is kept as written; the estimator is fixed, so a new reading differs from it in
that field. The phase-noise levels do not depend on the sign.

### 3.3 Period jitter (no limit was stated; a comparison, not a pass)

10 000 periods of the motional current, stream 0. Closed form for the plant:
0.0851 ps. [`results-jitter.json`](results-jitter.json)

| | `T/100` | `T/200` |
|---|---:|---:|
| With the source (ps) | 0.0828 | 0.0825 |
| Noiseless (ps) | 0.0040 | 0.0003 |
| Mean period, against exact 41 672.99 ps | +329 ppm | +82 ppm |

The jitter is 3 % under the closed form. The step still moves the **frequency**
by hundreds of ppm, so these decks say nothing about frequency.

## 4. Can each row be checked?

| Row | Verdict | Simulated time per run | Wall time per run | Machine |
|---|---|---|---|---|
| Phase noise, 10 kHz offset | **No, not yet** | 30 ms (ideal crystal) | 576–588 s at `T/100`, 1116–1125 s at `T/200` | c6i.4xlarge Spot, 8 units at once |
| Period jitter | **No, not yet** | 0.52 ms, of which 10 000 periods are read (ideal crystal) | 6 s at `T/100`, 11 s at `T/200` | c7i.4xlarge Spot, 12 units, up to 8 at once |

Those costs are for the ideal crystal, not for an oscillator. The only
oscillator cost on hand is the sibling's (issue #5, citing its section 36):
5770–6225 s per unit for one every-source `T/400` phase record, under a 7200 s
unit ceiling.

**Why not, for both rows:**

1. A real stage's devices switch, so their noise depends on time. Only fixed
   biases are calibrated here.
2. The planted recovery used a source in the crystal branch and no transistors.
   Gear, which the device result needed, damps high-Q rings numerically; it has
   not been run with the crystal. A deck with both needs its own growth-rate and
   plant controls.
3. The sibling has bias-dependent injection on its own oscillator and still
   reports both rows `incomplete`, with the white noise path, edge residuals and
   record scatter among the open items (section 1 above).
4. Jitter is set by wideband noise at the clock buffer's edges. No buffer was
   simulated here.

Next steps: repeat 3.1 and 3.2 with `method=gear`; then a sky130 candidate with
one device source and a plant; then every source.

## Reproduce

From the repository root, with the pinned PDK and ngspice 47:

```sh
python3 sim/noise/run.py device      # local, one unit at a time
python3 sim/noise/run.py compose     # 20 decks in two requests; prints their paths
cd sim/noise/_build/crystal-<stamp>  # the directory compose printed
klt sim short.json -o out-short --wait-for-capacity 600 --format json > short.report.json
klt sim plant.json -o out-plant --wait-for-capacity 1500 --format json > plant.report.json
cd -
python3 sim/noise/run.py read-crystal sim/noise/_build/crystal-<stamp>
python3 sim/noise/run.py read-jitter sim/noise/_build/crystal-<stamp>
```

Each command writes into a new directory under `_build/` and lists the values
that differ from the committed `results-*.json`, which it does not write. A new
record is published under a new file name, beside the old one.

Job ids, instance types, per-unit wall times and deck hashes of the recorded
runs are in [`fleet.json`](fleet.json). Waveforms are not committed. The
trapezoidal result is `run.py device` with `"gear"` replaced by `"trap"` in
`run.py`; it is compared with the gear record.

The recorded results were produced by the runner at commit `1023be1`. It was
hardened afterwards: it refuses a missing or stale export, an ngspice error
line, a transient that stops early and a jitter record under 10 000 periods,
and it counts a touch at zero as no edge. The deck generators are unchanged.
The hardened `device` run, with `set num_threads=1` added to the start-up
settings on a loaded host, reproduced every value of `results-device.json`
except the wall times, which are not compared.
