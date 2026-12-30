# Record 2026-12-30-06: 64 gain-current units close the AC part of MARGIN (issue #43)

Netlist [`design/netlist/pierce_osc.spice`](../../../../design/netlist/pierce_osc.spice),
SHA-256 `9d16fd9a862edf1bb1068c82ae4cbb50f9cc4c95507983111d7f86899cc442d0`.
sky130A at open_pdks `f6eeac7`, ngspice 47. No layout, no mismatch.

## Change, and what it supersedes

`XMGAINP`, the PMOS source of the gain current, goes from `m=40` to `m=64`.
Nothing else changes; `XC1` and `XC2` keep `mf=8 m=8` (8 pF per pin).

The baseline is the merged netlist, SHA-256
`75112e8c7b56ef96beeb3322b4f89be14e2d1b5516bfa76a9a93ef15ec79de17`, record
[2026-12-30-04](../2026-12-30-04/README.md): 795 of 33,750 conditions below
3.0, all H (27 at 28 MHz / 12 pF, 107 at 32 MHz / 10 pF, 661 at
32 MHz / 12 pF), minimum 2.204 at `sf`, R high, MIM high, -40 °C, 1.62 V,
pads 3/3. That record's circuit results are for a different circuit now, and
this record supersedes them. It is kept unchanged.

## Why this knob

Single-condition local probes (not stored) at the baseline's worst condition,
H, 32 MHz, rated 12 pF:

| Change | `R_neg` / 60 Ω |
|---|---:|
| none | 2.20 |
| `XMGAINN` `m` 80 to 120, or 160 | 2.20, 2.18 |
| `XMGAINN` `l` 0.25 to 0.18 | 2.15 |
| `XRF` `l` 140 to 280; `XMLIM1/2` `m` 2 to 1 | 2.20, 2.21 |
| `XMGAINP` `m` 40 to 60, 64, 68, 80 | 3.01, 3.15, 3.28, 3.62 |

`R_neg` there is limited by gain current, not by gain-device width. 64 is the
choice for about 5 % of slack over 3.0.

**Cost.** The bias current with no oscillation (`i_vdd_a` in `margin.csv.gz`)
rises from 0.38–1.39 mA to 0.55–1.80 mA over the grid. I-ACT is defined on the
running oscillator, where the amplitude regulator reduces the current; see
below. Gate area of `XMGAINP` rises from 800 to 1280 µm².

## Spec run 1: MARGIN

[`summary.json`](summary.json), [`margin.csv.gz`](margin.csv.gz),
[`removed.csv.gz`](removed.csv.gz),
[`passive-below-typical.csv.gz`](passive-below-typical.csv.gz) (4390 rows).

| Item | Result |
|---|---|
| MARGIN, AC part (`R_neg` / 60 Ω ≥ 3.0) | **pass**: 33,750 of 33,750; 0 incomplete |
| Sustaining gain removed | fails, as required: 33,750 of 33,750 miss |
| High-ESR crystal (`R_m` = 2 `R_neg`) | all 10 cases decay with no clock ([`high-esr.json`](high-esr.json), [`high-esr-window.json`](high-esr-window.json)) |

| Crystal | `R_neg` / 60 Ω |
|---|---:|
| N | 5.55 to 37.95 |
| H | 3.15 to 9.68 |

MARGIN's stretch goal of 5.0 is not met. This is the AC part only; run 3
(mismatch, #20) is part of the row.

In the 0.4 ms window `H_slowest` only falls (no clock) but has not reached a
tenth of its peak, so `high-esr.json` grades it `not shown`. Over 1 ms, with
the same threshold, it decays (`high-esr-window.json`). The other nine pass at
0.4 ms.

Least margin and slowest growth per crystal, frequency and load are in
`summary.json` (`margin.groups`). The two coincide in each group below:

| H, f (MHz) / rated `C_L` | Least margin | At (process, R, MIM, °C, V, pads) |
|---|---:|---|
| 28 / 12 pF | 3.96 | `sf`, high, high, -40, 1.62, 3/3 |
| 32 / 8 pF | 3.77 | `ff`, low, low, -40, 1.98, 1/1 |
| 32 / 10 pF | 3.65 | `sf`, high, high, -40, 1.62, 3/3 |
| 32 / 12 pF | 3.15 | `sf`, high, high, -40, 1.62, 3/3 |

## Results at tt, 25 °C, 1.80 V, nominal pads

Orbits at T/200 and T/400 ([`orbit.json`](orbit.json),
[`orbit-s.json`](orbit-s.json)), with 2026-12-30-04 in parentheses:

| Crystal | Offset from 24 MHz (ppm) | Drive (µW) | Supply current (µA) | Swing (V p-p) |
|---|---:|---:|---:|---:|
| N | -4.40 to -4.38 (-4.15) | 8.45 to 8.46 (7.5) | 115.7 to 116.1 (114) | 1.060 (1.00) |
| H | +0.20 to +0.22 (+0.17) | 38.27 to 38.29 (33.8) | 292.5 to 293.0 (283) | 0.913 (0.86) |
| S | -13.02 to -12.95 (-12.3) | 8.29 to 8.30 | 114.6 to 115.1 | 1.070 |

DRIVE, I-ACT and DUTY grade pass for N and H. The frequencies are orbit
frequencies, not the FREQ verdict (#16, #19).

Real-Q transients from enable (`tran-*.json`, `start-*.json`) reach each orbit:

| Unit | Max step | 90 % swing (ms) | Settled within 1 % (ms) | Record (ms) |
|---|---|---:|---:|---:|
| `n200` | T/200 | 0.281 to 0.282 | 0.682 to 0.695 | 1.5 |
| `n400` | T/400 | 0.281 | 0.676 to 0.688 | 1.5 |
| `h100` | T/100 | 1.056 | 1.210 | 3.5 |
| `s200` | T/200 | 0.136 | 0.270 to 0.274 | 1.5 |

START passes for N and H. `h200` was not run, so H's start-up time has no
halved-step comparison.

At this corner `R_neg` is 1024 Ω (N), 357 Ω (H) and 619 Ω (S)
([`neg.json`](neg.json)). `run.py`'s high-ESR controls use twice these, and
`nfail`, `hfail` and `sfail` show no sustained oscillation.

## Headroom, disabled state and running current

[`op.json`](op.json) against the baseline netlist
([`op-base.json`](op-base.json)), tables in [`tables.md`](tables.md): no
stacked branch goes negative, and the gain stage's smallest slack is +0.481 V
(baseline +0.461 V).

Disabled current is unchanged, but **both netlists exceed I-OFF's 1 µA** at
`ff`, 125 °C: 1.01 µA at 1.62 V and 2.16 µA at 1.98 V, typical passives. This
change neither causes nor fixes that; I-OFF is measured in run 3 (#20) on a
different window.

[`iact-spot.json`](iact-spot.json) ([`iact_spot.py`](iact_spot.py)) is a spot
check at the corner with the highest non-oscillating bias current at nominal
pads (`ff`, R low, MIM low, 125 °C, 1.98 V), real Q from enable, T/100:

| Crystal | Mean supply current, last 0.1 ms (µA) | Motional current peak (mA) |
|---|---:|---:|
| N | 331 | 1.079 |
| H | 513 | 1.462 |

Both are under I-ACT's 1.2 mA. H's peak corresponds to about 64 µW in 60 Ω,
under DRIVE's 100 µW and above its 50 µW stretch. It is one step size and one
corner, not a run 2 verdict (#19), and was not run on the baseline.

## Not covered

- Run 2 (PVT large-signal, standby) and run 3 (mismatch): #19, #20.
- The `CLK_OUT` campaign (`run.py decks clk-*`) was not repeated.

## Runs

All on the batch fleet.

| Data | Job |
|---|---|
| `margin.csv.gz` | `klt-sim-67a96be833dc` |
| `removed.csv.gz` | `klt-sim-b2af121fd0e5` |
| `neg.json` | `klt-sim-a2af2adef81e` |
| `high-esr.json` | `klt-sim-7f50469baf0f` |
| `high-esr-window.json` | `klt-sim-ff983973657f` |
| Real-Q transients and `tran-*fail.json` | `klt-sim-c77172ad29f6` |
| `orbit.json` | `klt-sim-aaf04b903ac7` |
| `orbit-s.json` | `klt-sim-277964cf52be` |
| `op.json`, `op-base.json` | `klt-sim-86b2600d3fe7`, `klt-sim-af39041cb5d9` |
| `iact-spot.json` | `klt-sim-2df19ea44901` |
| Amplitude scans that placed the orbit grids (not stored) | `klt-sim-03ade8c61546`, `klt-sim-c68234c017f0` |

The long-job (`simlong`) slice was full, so for every `request.json` that asked
for it (`periodic.py`, `margin.py esr-decks`, `run.py tran-*`) `batch` was set
to `{"job_timeout_s": 3500}` and unit timeouts were capped at 3400 s. Decks are
unchanged.
