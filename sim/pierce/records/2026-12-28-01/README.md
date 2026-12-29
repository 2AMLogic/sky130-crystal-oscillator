# Record 2026-12-28-01: Pierce candidate v1 (issue #4)

First circuit for this block, simulated at schematic level. Netlist
[`design/netlist/pierce_osc.spice`](../../../../design/netlist/pierce_osc.spice),
SHA-256 `f6ab1b69…1911`. ngspice 47, sky130A at open_pdks `f6eeac7`. No layout,
no mismatch, no passive corners: resistors and MIM are typical everywhere.

Numbers are in the JSON files beside this page; full operating-point and sweep
tables are in [`tables.md`](tables.md). Every transient-derived row is
**incomplete**; see "Draft table".

## Headroom at 1.62 V, slow corner

**The stack fits with `pfet_01v8`.** The hardest case is a diode-connected
PMOS at −40 °C: `|vgs|` = 1.22 V leaves 0.40 V for the NMOS and resistor under
it, and they need less. No alternative reference or 3.3 V version is compared,
because the condition for one (the stack not fitting) did not occur.

Each cell is the smaller of `|vds| − |vdsat|` (V) of the branch's two devices,
from the simulated operating point. Positive means both are saturated.

| Branch (VDD device / VSS device) | | `01v8` −40 °C | `01v8` 125 °C | `lvt` −40 °C | `lvt` 125 °C |
|---|---|---:|---:|---:|---:|
| Reference, output leg | `xmp1`/`xmn1` | +0.623 | +0.493 | +0.629 | +0.500 |
| Reference, diode leg (with `XRS`) | `xmp2`/`xmn2` | +0.324 | +0.487 | +0.667 | +0.361 |
| Detector, source and filter diode | `xmpf`/`xmn4` | +0.623 | +0.494 | +0.626 | +0.497 |
| Detector, source and sink | `xmpf`/`xmdet` | +0.623 | +0.494 | +0.624 | +0.496 |
| Regulator mirror | `xmpg`/`xmn5` | +0.359 | +0.532 | +0.667 | +0.364 |
| Gain stage | `xmgainp`/`xmgainn` | +0.650 | +0.510 | +0.656 | +0.519 |
| Sense bias | `xmpb3`/`xmnb` | +0.650 | +0.575 | +0.630 | +0.527 |
| Clock sense | `xmsensp`/`xmsensn` | +0.041 | **−0.058** | +0.053 | **−0.023** |
| PMOS diode `\|vgs\|` (`xmp2`) | | 1.219 | 1.003 | 0.774 | 0.550 |

- The clock-sense PMOS is in triode at 125 °C. This is a current imbalance at
  its output node, which rests near 1.48 V, not a lack of supply: the same
  happens with `lvt`, which has about 0.45 V more gate overdrive room. It needs
  resizing, and `CLK_OUT` has been simulated at `tt` only.
- `lvt` is a same-size swap of every core PMOS (shortest channel 0.35 µm), not
  a resized design. It is not used: `pfet_01v8` fits, and the draft spec's
  probe measured 411 nA off leakage per `lvt` device at 125 °C.
- Not stacked between the rails, so not listed: the enable and output
  inverters, the limiter pair across the pins, and the switches and clamps.

## Negative resistance, 25 points, both crystals

AC, motional branch removed, oscillator at its enabled bias. Run before any
transient. `ratio` is `R_neg / R_m` of the crystal in the run.

| Crystal | R_neg range (Ω) | ratio, min to max | R_neg / 60 Ω, min |
|---|---|---|---:|
| N (20 Ω) | 1153 to 1312 | 57.6 to 65.6 | 19.2 |
| H (60 Ω) | 324 to 347 | 5.40 to 5.79 | 5.40 |

All 50 sweeps have a root and a ratio of at least 3. The must-fail crystals (N
with 5 kΩ, H with 1 kΩ) grade `fail` at all 25 points.

## Transients, `tt` 25 °C 1.80 V, real Q

`EN` rises at t = 0 from the disabled operating point. No 0.5 nA seed is put in
`L_m`; the enable step starts the oscillation.

| | N, T/200 | N, T/400 (halved step) |
|---|---:|---:|
| Time to 90 % swing | 0.285 ms | 0.285 ms |
| Drive | 4.37 µW | 4.37 µW |
| Supply current | 87.5 µA | 87.3 µA |
| Duty | 47.00 % | 47.02 % |
| Frequency | 23 999 462 Hz (−22 ppm) | 24 001 464 Hz (+61 ppm) |

- Both N runs end at 1.0 ms with the motional current still drifting up by a
  fraction of a percent, so the settling check fails and no row is graded.
- **Frequency moves 83 ppm when the step is halved**, against the 10 ppm
  agreement the draft asks for. Trapezoidal integration's frequency error at
  T/200 is of that size, so T/400 is not converged either.
- The DC operating point draws 550 µA at nominal; the regulator brings the
  running current down to 87 µA.

H results are in "H crystal" below.

**Must fail to start** (0.3 ms): H with 1 kΩ and N with 5 kΩ are both
`not_oscillating`. `tran-nesr1k.json` is a control that was chosen wrongly: N
with 1 kΩ is below N's negative resistance and was growing when the record
ended. It is kept as evidence and is not a control.

## H crystal

| | H, T/100 | H, T/200 (halved step) |
|---|---:|---:|
| Time to 90 % swing | 1.116 ms | 1.115 ms |
| Drive | 24.73 µW | 24.73 µW |
| Supply current | 206.2 µA | 206.0 µA |
| Duty, mean (lowest cycle) | 46.53 % (44.80 %) | 46.48 % (44.85 %) |
| Frequency | 23 994 098 Hz (−246 ppm) | 23 998 940 Hz (−44 ppm) |

- Both runs end at 3.5 ms. The T/100 run passes the settling check; in the
  T/200 run the swing still fails it, so no row is graded
  ([`grade-h.json`](grade-h.json), [`grade-n.json`](grade-n.json)).
- The coarse pair is used for H because T/400 over 3.5 ms does not fit one
  batch job.
- Frequency moves 202 ppm between the two steps. Neither value is a frequency
  result; the T/100 one is mostly integration error.
- Single cycles read a duty below 45 %. The waveforms are exported at 32 points
  per period, which does not resolve a single cycle's edges to better than a
  few percent, so this is recorded as a possible miss, not a pass.

## `EN` low

- Both pins are clamped: `XMCLIN` and `XMCLOUT`.
- DC supply current with `EN` low, crystal `C0` in place, at the 25 points:
  0.13 nA to 2.16 µA (the maximum at `ff`, 125 °C, 1.98 V).
- Ring-down with the crystal, `tt` 25 °C 1.80 V, over the last 100 µs:

| Crystal | Window ends | I(VDD) | Motional current left | Pin swing left |
|---|---:|---:|---:|---:|
| N | 2.0 ms | 1.28 nA | 1.9 µA | 145 µV |
| H | 1.5 ms | 1.28 nA | 1.5 µA | 110 µV |

  The ring-down starts from an imposed 2 mA motional current, above the running
  amplitude, not from a simulated steady oscillation. The window is earlier than
  the draft's `t_q`, there is no disturbed (10 µA) run and no hot corner.

## Draft table

No row of the draft table (`README.md`, not ratified) is shown as met.

| Row | Result | What is missing or missed |
|---|---|---|
| Supply | incomplete | Only the sweeps and operating points cover any corner |
| Negative resistance ≥ 3.0 at 45 corners | **incomplete** | 5.40 minimum, but 25 of 45 corners, typical passives, nominal pads, one frequency |
| Drive ≤ 100 µW at all corners | **incomplete** | 4.4 µW (N), 24.7 µW (H), typical only, not settled by the check |
| Startup ≤ 2.0 ms, 24 MHz nominal crystal | **incomplete** | 0.285 ms, typical only, not settled by the check (H: 1.12 ms) |
| Frequency error ≤ 100 ppm | **incomplete** | Not settled; step comparisons disagree. H at T/100 reads −246 ppm, outside the limit |
| Duty 45–55 % | **incomplete** | 47.0 % (N), 46.5 % (H), typical only, not settled. H has single cycles at 44.8 %: possible miss |
| Active current | OPEN, not graded | 87.5 µA (N), 206 µA (H) at typical |
| Standby current | OPEN, not graded | See "`EN` low" |
| Phase noise, jitter | not measured | |
| Area | not measured | No layout |

Also not done: passive corners, pad pairs, other frequencies and loads, crystal
S, mismatch, and transients away from typical. The operating-point and
ring-down runs carry no high-ESR crystal, since neither is a start-up test.

## Runs

| File | Where | Job |
|---|---|---|
| `op.json` | batch | `klt-sim-923cff4f1705` |
| `neg.json` | batch | `klt-sim-afd86e098e7e` |
| `tran-n200`, `n400`, `nesr1k`, `hfail`, `noff`, `hoff` | batch | `klt-sim-03e6dd48c500` |
| `tran-h100.json` | batch | `klt-sim-2e7c046776b0` |
| `tran-h200.json` | batch | `klt-sim-baaea69805d4` |
| `tran-nfail.json` | `--backend local`, one unit | — |

The fleet runner is klt 0.10.0 and does not record the `ngspice_init` lines
(`sim/spiceinit` plus `set num_threads=1`) in its report. `nesr1k` ran under the
name `nfail`. Raw waveforms are not committed; each transient file keeps an
envelope and the SHA-256 of its deck.
