# Record 2026-12-31-01: spec run 2, PVT start-up and standby (issue #19)

Netlist [`design/netlist/pierce_osc.spice`](../../../../design/netlist/pierce_osc.spice),
SHA-256 `9d16fd9a862edf1bb1068c82ae4cbb50f9cc4c95507983111d7f86899cc442d0`.
sky130A at open_pdks `f6eeac7`, ngspice 47, klt 0.10.9 on the fleet runner.
No layout, no mismatch. AC source: record
[2026-12-30-06](../2026-12-30-06/README.md) (`klt-sim-67a96be833dc`).
Tooling: [`pvt.py`](../../pvt.py), [`pvt_record.py`](../../pvt_record.py).

**No row passes and no case fails. All six rows are incomplete for run 2.**

## Coverage

| Set | Required | With a result |
|---|---:|---:|
| Nominal-pad PVT, N, H, S | 135 | 135 |
| AC-selected, N/H at 16/32 MHz, off-nominal pads | 32 | 32 |
| Passive rows below the worst typical passive | 4,390 | 31 (by exact condition match) |
| Union of the start-up conditions | 4,526 | 167 |
| Standby, 45 PVT x quiet, XIN, XOUT | 135 | 135 |

The 4,359 passive conditions with no result were **not run**. At one real-Q
transient each they are far beyond what this campaign could submit, and no
shortcut was used. [`coverage.csv.gz`](coverage.csv.gz) lists every required
condition, its evidence unit, job, verdicts and reason.

## Rows

| Row | Run 2 verdict | pass | fail | incomplete, run | not run |
|---|---|---:|---:|---:|---:|
| SUPPLY / EN (standby runs) | incomplete | 78 | 0 | 57 | 0 |
| CRYSTAL | incomplete | 167 | 0 | 0 | 4,359 |
| DRIVE | incomplete | 53 | 0 | 69 | 4,359 |
| START | incomplete | 53 | 0 | 69 | 4,359 |
| FREQ | incomplete | 0 | 0 | 167 | 4,359 |
| DUTY / LEVEL | incomplete | 53 | 0 | 69 | 4,359 |

SUPPLY / EN also stays open because "all conditions" includes the enabled
cases not run.

### Why run cases are incomplete

DRIVE, START and DUTY / LEVEL need a settled reference: a periodic orbit at
T/200 and T/400 that the transient reaches (spec section 4).

- 21 N cases: their orbit job had not returned when the campaign was closed
  (cancelled).
- 46 cases (24 H, 22 N): the +/-2 % current grid about the coarse scan root did
  not bracket the orbit.
- 2 cases (1 H, 1 N): the transient does not arrive within 1 % of the orbit.

Standby: all 135 runs meet both level checks
(`standby_levels` in [`summary.json`](summary.json)). 57 of them, 19 H corners
with no orbit, are not shown to have been settled when `EN` fell, so they are
incomplete.

FREQ: the halved-step repeat is not resolved to 10 ppm for any crystal, at
typical or at the slowest corner.

| Pair | Corrected difference (ppm) | Crossing bound (ppm) | Raw difference (ppm) |
|---|---:|---:|---:|
| N typical / slowest | -3.0 / -2.8 | 29 / 45 | 58.7 / 58.9 |
| H typical / slowest | -22.3 / -22.7 | 30 / 35 | 224.6 / 224.1 |
| S typical / slowest | -3.1 / -2.8 | 28 / 35 | 58.6 / 58.8 |

The bound is the width of the solver steps that hold the two end crossings of
the 256-period window, summed over both runs. At these steps it exceeds 10 ppm
by itself, so no reading here can pass or fail the row.

## Readings

Step-corrected `CLK_OUT` error from 256 periods, **not verdicts**:

| Crystal (base step) | Error range (ppm) |
|---|---:|
| N (T/200) | -20.3 to +5.3 |
| H (T/100) | +22.2 to +99.8 |
| S (T/200) | -10.1 to +7.4 |

The H values at T/100 are about 22 ppm above their T/200 repeats. The largest,
99.8 ppm (H, 16 MHz, `ff`, R low, MIM low, 125 °C, 1.98 V, pads 1/1), is close
to the 100 ppm limit and needs a finer step before anything is said about it.

| Figure | N | H |
|---|---:|---:|
| 90 % swing, graded cases (ms) | 0.24 to 0.64 (17) | 0.87 to 2.12 (36) |
| Settled within 1 % (ms) | 0.40 to 1.05 (17) | 0.95 to 2.58 (36) |
| Drive, upper bound (µW) | at most 13.2 | at most 62.6 |
| Supply current, last 50 µs (µA) | 68 to 280 | 133 to 1047 |
| Duty, last 256 periods | 0.485 to 0.497 | 0.485 to 0.532 |

For the 45 nominal-pad N corners at 24 MHz, the swing reaches 90 % of its own
final value between 0.24 and 0.37 ms. That figure has no bounded reference, so
it does not grade START; it only says the 2 ms limit is not close.

DUTY / LEVEL is graded on the last 256 periods of each record, at solver
points, not on every cycle between settling and that window.

H's drive is above the 50 µW stretch at its highest, and under the 100 µW limit.
Supply current is retained for the I-ACT row and is not graded here.

## Standby

**Fixture: H.** The standby limits are levels set by the circuit's clamps. H has
the shortest `t_q` (3.0 ms against 9.1 ms for N at 24 MHz), which makes 135 runs
affordable, and the larger motional current. N was not run in standby.

Over all 135 runs, `CLK_OUT` is at most 0.45 mV from 10 to 110 µs after `EN`
falls, and each pin stays within 0.59 mV of `VSS` over the standby window,
including under the 10 µA pull. Steps are T/50.

The quiet-run current over the window, retained for I-OFF (run 3 grades it),
reaches 2.16 µA and is above 1 µA in 3 of 45 corners. Record 2026-12-30-06
already reports I-OFF over 1 µA at `ff`, 125 °C.

## Controls

[`controls.json`](controls.json). Every one does what it has to.

| Row | Control | Kind | Result |
|---|---|---|---|
| SUPPLY / EN | `CLK_OUT` held high | circuit run | clock check fails |
| SUPPLY / EN | oscillator left enabled past the `EN` edge | circuit run | clock and pins fail |
| SUPPLY / EN | XIN clamp removed, disturbed XIN | circuit run | pins fail (0.58 V) |
| SUPPLY / EN | XOUT clamp removed, disturbed XOUT | circuit run | pins fail (0.58 V) |
| SUPPLY / EN | coverage without 1.62 V | grader | incomplete |
| CRYSTAL | doubled clock | synthetic trace | fail |
| CRYSTAL | coverage without 16 MHz, without 32 MHz | grader | incomplete |
| DRIVE | 2 mA RMS in 60 Ω | grader | fail |
| START | 2.1 ms N trace; slow-settling trace | synthetic trace | fail |
| FREQ | +200 ppm clock | synthetic trace | fail |
| DUTY / LEVEL | 60 % duty; 0.2-0.8 `VDD` swing | synthetic trace | fail |

The synthetic traces go through the same readers and graders as the fleet data.
An unmodified synthetic clock passes them.

**High-ESR (section 4)**, at `tt`, 25 °C, 1.80 V, nominal pads, `R_m` = twice the
record 06 `R_neg`: N 2048.5 Ω and H 713.5 Ω both decay with no sustained clock.
Record 2026-12-30-06 holds ten further high-ESR transients on this netlist.

## Runs

All on the batch fleet, `--backend batch --wait-for-capacity 600`. Every unit of
the jobs below returned.

| Data | Jobs |
|---|---|
| Typical start-up, standby and controls, orbit | `klt-sim-3e19e9d46b55`, `klt-sim-8568bb0dcf06`, `klt-sim-aae4770e2618` |
| AC-selected start-up | `klt-sim-41de38b320a0`, `klt-sim-841f5747d736` |
| PVT start-up | `klt-sim-d0ff2c4c78e7`, `klt-sim-8cb8570bc186`, `klt-sim-b5427db2aa36`, `klt-sim-9ea49370362a`, `klt-sim-b891eb4275a4`, `klt-sim-70b2dc59b4d3` |
| Standby | `klt-sim-ed016286996e`, `klt-sim-49b8358ad12f`, `klt-sim-62b8756ea01a`, `klt-sim-16f7eefc21a0`, `klt-sim-fd11c64b82a2`, `klt-sim-800d114782c9` |
| Orbit current scans | `klt-sim-2907ebb89a43`, `klt-sim-b4ae7e49653e`, `klt-sim-dae40092fd61`, `klt-sim-95808657e1b1`, `klt-sim-13176f164dce` |
| Orbit pairs | `klt-sim-4f188dd40c82`, `klt-sim-88c230bb21b5`, `klt-sim-fd66c831c2af`, `klt-sim-763db1a13c1f`, `klt-sim-e3b9756e81b6` |

Not used: `klt-sim-c9c8b5b33682` (Spot reclaimed, resubmitted as
`klt-sim-41de38b320a0`); `klt-sim-ed3df0af966c`, an orbit job cancelled
unfinished (the 21 N cases); and nine first submissions refused for fleet
capacity and withdrawn.

The decks come from the unit builders in `pvt.py`. To get through the capacity
limit they were grouped into jobs by priority, not as `pvt.py decks` groups
them. [`decks.json.gz`](decks.json.gz) gives the SHA-256 of every deck in every
job used. Raw waveforms are not stored.

## To close run 2

1. Orbit pairs for the 21 N cases, and a wider current grid for the 46 without a
   bracket.
2. A frequency method that resolves 10 ppm (finer steps at the window edges, or
   a validated correction).
3. The 4,359 passive conditions, or a shortcut validated under section 4.
