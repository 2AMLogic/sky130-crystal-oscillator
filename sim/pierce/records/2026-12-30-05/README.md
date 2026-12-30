# Record 2026-12-30-05: typical-corner qualification of the transient method (issue #16)

`tt`, 25 °C, 1.80 V, nominal pads, section 2 crystals.
[Netlist at the reviewed revision](https://github.com/2AMLogic/sky130-crystal-oscillator/blob/7138f7b24bdd521f42e51ce6a8dbbb03377c6235/design/netlist/pierce_osc.spice) SHA-256
`5833a7298699c690a4d52d706f23e436402a86796a50426db2daa8fd8ecb653d`, the same as
every record reused here. The verdicts below apply to the earlier circuit with
1 pF of on-chip load per pin. The corrected 8 pF netlist and its results are in
[record 2026-12-30-04](../2026-12-30-04/README.md).

[`qualify.py`](../../qualify.py) generates [`qualification.json`](qualification.json)
from the archived summaries using the same spec rows and bounds.

## Verdicts

| Row | N | H | S |
|---|---|---|---|
| DRIVE (≤ 100 µW) | pass | pass | not graded (S is FREQ only) |
| I-ACT | pass (≤ 600 µA) | pass (≤ 1.2 mA) | not graded |
| FREQ (±100 ppm) | incomplete | incomplete | incomplete |
| DUTY (45–55 %) | incomplete | incomplete | not graded |
| START | pass (≤ 2.0 ms) | pass (≤ 10 ms) | not graded |
| High-ESR decay | decays | decays | decays |

The crossing bounds leave the 10 ppm FREQ repeat unresolved on all three
fixtures. The archived clock summaries also lack swing and motional current
over the counted windows. The measurement follow-up covers FREQ and DUTY at
this corner for the PVT and mismatch campaigns. [Issue #42](https://github.com/2AMLogic/sky130-crystal-oscillator/issues/42)

## Evidence

| Used for | Source | Job |
|---|---|---|
| N and H orbit, T/200 and T/400 | [record 2026-12-29-05](../2026-12-29-05/README.md) | `klt-sim-5c3730801d36` |
| Start-up traces; `CLK_OUT` at T/200 (all), T/400 (N), T/100 (H, S) | [record 2026-12-30-03](../2026-12-30-03/README.md) | `klt-sim-ae737b725d68` |
| S orbit, T/200 and T/400 | [`orbit-s.json`](orbit-s.json), [`s-fine/`](s-fine/) | `klt-sim-b87961f4cf49` |
| `CLK_OUT` at T/400 for H and S | [`freq-fh400.json`](freq-fh400.json), [`freq-fs400.json`](freq-fs400.json), [`freq400/`](freq400/) | `klt-sim-7533f947896b` |
| High-ESR, N and H | [record 2026-12-30-02](../2026-12-30-02/README.md) | `klt-sim-f3ba5bbc89c1` |
| High-ESR, S | [record 2026-12-29-02](../2026-12-29-02/README.md) | local single unit |

The raw waveforms of the two new jobs are not archived. Their SHA-256 and the
deck hashes are in `s-fine/units/` and `freq400/units/`.

**Superseded:** the S orbit in record 2026-12-30-03
(`summaries/orbit-s.json`). Its four currents, 600 to 1200 µA, are too far apart
to interpolate the port resistance. It gives 489.6 µA rms, 5.9 % above the
real-Q traces (462.4 µA), and an interval about ±2.9 % wide. The new grid has
four currents from 635 to 695 µA and agrees with the traces. The old files stay
as they are.

## Halved step

Orbit, T/200 → T/400. Limits: 10 ppm, 5 %.

| Fixture | Frequency (Hz) | Δ ppm | Motional current, peak (µA) | Δ % | Drive (µW) | Δ % | Supply current (µA) | Δ % |
|---|---|---:|---|---:|---|---:|---|---:|
| N | 24 001 448.71 → 449.06 | 0.015 | 661.16 → 661.42 | 0.039 | 4.3713 → 4.3747 | 0.079 | 97.94 → 97.74 | 0.208 |
| H | 24 000 607.98 → 608.18 | 0.008 | 907.31 → 907.26 | 0.005 | 24.696 → 24.694 | 0.010 | 217.30 → 217.13 | 0.081 |
| S | 24 004 469.28 → 470.40 | 0.047 | 653.92 → 654.16 | 0.037 | 4.2761 → 4.2793 | 0.075 | 97.51 → 97.31 | 0.206 |

## Settled intervals and arrival from enable

The intervals are from the orbit. Each half-width is the whole step-pair
difference (discretization), plus the curvature of the fit in current, plus what
still changed between the last two 512-period windows (residual change). The
neglected harmonics of the branch current are added as a fraction (method
approximation). [`harness/orbit.py`](../../../harness/orbit.py) has the method.

| Fixture | Swing (V p-p) | Motional current (µA rms) | Drive (µW) | Supply current (µA) |
|---|---|---|---|---|
| N | 1.09563 – 1.09664 | 467.48 – 467.90 | 4.371 – 4.379 | 97.52 – 97.96 |
| H | 0.90956 – 0.90977 | 641.43 – 641.63 | 24.686 – 24.701 | 216.82 – 217.43 |
| S | 1.11356 – 1.11460 | 462.33 – 462.79 | not graded | not graded |

Each start-up trace below starts at the disabled operating point with the 0.5 nA
seed. All of its last 256 whole crystal cycles, up to the end of its record,
are within 1 % of both ends of both reference intervals. The DRIVE, I-ACT and
START verdicts use these traces and references.

| Trace | Record (ms) | Largest distance, current | Largest distance, swing |
|---|---:|---:|---:|
| N, T/200 and T/400 | 1.0 | 0.16 %, 0.11 % | 0.16 %, 0.11 % |
| H, T/100 and T/200 | 3.5 | 0.05 %, 0.03 % | 0.07 %, 0.03 % |
| S, T/100 and T/200 | 1.5 | 0.12 %, 0.09 % | 0.16 %, 0.11 % |

The slow-settling and +200 ppm controls are in `sim/tests` and still catch their
planted faults.

## START

Times are from enable.

| Fixture, step | First 90 % swing held 32 cycles (ms) | Sustained 1 % in swing and current (ms) | Verdict |
|---|---|---|---|
| N, T/200 | 0.2870 – 0.2878 | 0.600 | pass, 2.0 ms |
| N, T/400 | 0.2870 – 0.2879 | 0.594 | pass, 2.0 ms |
| H, T/100 | 1.1227 | 1.261 | pass, 10 ms |
| H, T/200 | 1.1213 | 1.259 | pass, 10 ms |

The records stop at 1.0 ms (N) and 3.5 ms (H), before the limits. N's criterion
is a first crossing, which is observed. H holds 1 % from 1.26 ms to the end of
its record and ends on the independently solved orbit. It was not simulated to
10 ms.

## FREQ

Each real-Q clock run counts 256 consecutive `CLK_OUT` periods at solver
points with one clock cycle per crystal cycle. The summaries identify their
unit, crystal, maximum timestep and measured window. All frequency errors
below are in ppm relative to the marked 24 MHz.

**Arrival at the orbit.** Swing and motional-current extrema in the separate
start-up traces establish arrival for the windows in the table above. The
clock periods start and end on buffered clock edges in a different waveform.
The six clock summaries lack per-period swing and current for those windows.
H and S also lack a T/400 start-up trace. The collector now measures differential
swing and RMS motional current between each pair of counted clock rises and
saves their extrema. Both steps need all 256 periods within 1 % of the full
orbit intervals, with the same timestamps as the clock reading.

**Correction and repeat.** Trapezoidal integration shifts frequency by about
`−(2·pi·step/period)^2/12`, or −82.2 ppm at T/200 and −20.6 ppm at T/400.
The raw repeats differ by about +58.6 ppm. For elapsed time `t` with fractional
crossing uncertainty `u`, the corrected clock frequency lies between
`f_corrected/(1+u)` and `f_corrected/(1−u)`. Subtracting the two step
intervals allows both endpoints to move independently. No cancellation has
been demonstrated.

| Fixture | Raw error T/200 → T/400 | Corrected T/200 → T/400 | Crossing uncertainty T/200, T/400 (ppm of elapsed time) | Corrected Δ (fine − coarse) | Bounded Δ (ppm) |
|---|---|---|---|---:|---|
| N | −18.5 → +40.2 | +63.76 → +60.77 | 13.85, 14.29 | −2.99 | −31.13 to +25.15 |
| H | −53.5 → +5.1 | +28.72 → +25.63 | 15.04, 15.09 | −3.09 | −33.22 to +27.04 |
| S | +107.4 → +165.9 | +189.68 → +186.51 | 13.90, 13.57 | −3.16 | −30.64 to +24.32 |

**Independent check.** The T/400 central estimates are within 0.4 ppm of
the independently solved orbits. Including crossing and orbit uncertainty
gives these possible fine-clock minus orbit differences:

| Fixture | Orbit error interval (ppm) | Fine clock minus orbit (ppm) |
|---|---|---|
| N | +60.36 to +60.39 | −13.91 to +14.70 |
| H | +25.32 to +25.36 | −14.82 to +15.40 |
| S | +186.21 to +186.33 | −13.39 to +13.88 |

The grader requires the whole repeat interval inside ±10 ppm and the whole
fine-clock minus orbit interval inside the correction's ±0.4 ppm validation
band. After both checks and arrival pass, it widens the fine reading by the
largest possible step difference before applying the ±100 ppm row. None of
the three fixtures qualifies with these crossing bounds. The S orbit near
+186 ppm is for the earlier 1 pF circuit. [Issue #40](https://github.com/2AMLogic/sky130-crystal-oscillator/issues/40)

At T/100, H and S read +51.4 and +211.4 ppm after correction, more than
20 ppm from their respective T/200 central estimates.

## DUTY

These single-cycle extrema come from the same counted windows, at `VDD/2`.
At each step the grader widens the minimum and maximum individually by the
crossing uncertainty. A settled minimum definitely below 45 % or a settled
maximum definitely above 55 % fails the row. Both extrema at both steps must
meet the limits for a pass.

| Fixture | Step | Duty min – max (%) | Crossing uncertainty (percentage points) | Outer bounds (%) |
|---|---|---|---:|---|
| N | T/200 | 49.161 – 49.177 | 0.648 | 48.513 – 49.825 |
| N | T/400 | 49.176 – 49.177 | 0.595 | 48.580 – 49.772 |
| H | T/200 | 49.268 – 49.279 | 0.714 | 48.554 – 49.993 |
| H | T/400 | 49.269 – 49.279 | 0.643 | 48.626 – 49.922 |

All measured extrema fit inside 45–55 % including crossing uncertainty. N and
H remain incomplete because the counted windows lack arrival evidence. Recollect
the per-period extrema from the verified clock waveforms or repeat the missing
measurements on the fleet. [Issue #42](https://github.com/2AMLogic/sky130-crystal-oscillator/issues/42)

## High-ESR crystal

| Fixture | `R_neg` (Ω) | Applied ESR (Ω) | Result |
|---|---:|---:|---|
| N | 1236.86 | 2473.73 | current decays, no clock edge in the last quarter |
| H | 337.35 | 674.71 | current decays, no clock edge in the last quarter |
| S | 486.74 | 973.48 | 30.5 fA peak at the end, `CLK_OUT` flat |

All three are at this record's netlist, corner and pads.

## Fleet time and the 45-corner estimate

Unit wall times on `m6i.4xlarge` Spot, ngspice 47, in seconds:

| Unit | N | H | S |
|---|---:|---:|---:|
| Start-up, T/200 | 1341 | 3668 | 2116 |
| `CLK_OUT`, T/200 | 1591 | 3773 | 1985 |
| `CLK_OUT`, T/400 | 1629 | 5617 | 2499 |
| High-ESR | 377 | 382 | about 380 (assumed) |

Orbit units take about 103 s at T/200 and 171 s at T/400. The `s-fine` job
(`klt-sim-b87961f4cf49`, 8 units) took 102 to 172 s per unit.
`klt-sim-7533f947896b` (2 units) took 5617 and 2499 s. The reused units' times
are in record 2026-12-30-03's reports.

Per corner: the six T/200 runs, three T/400 `CLK_OUT` repeats, three high-ESR
controls, 22 orbit units at T/200 (12 to locate the amplitude, 10 paired) and 10
at T/400.

| Plan, 45 corners | Unit-hours |
|---|---:|
| Halved-step `CLK_OUT` at every corner | about 367 |
| Without any T/400 `CLK_OUT` | about 245 |

**Sharding.** Jobs of up to 16 units on one instance, grouped by unit length, so
a job takes as long as one unit. With the repeats at every corner that is about
127 jobs and 24 job-hours: **about 12 h with 2 jobs at once, 6 h with 4**, plus
admission waits and retries.

**Assumptions.** Every corner takes the typical corner's time. S orbits need
four currents and the others three. Standby runs, the 16 and 32 MHz cases,
passive conditions and the 200 mismatch draws are not included (#19, #20).
Halved-step start-up runs are not included either (N and H at typical and the
worst corner add about 2 unit-hours each).

**Shortfalls to plan for.**

- Admission: the `simlong` slice is 64 vCPU and each launch was counted as
  32 vCPU, so expect 2 jobs at once. On 2026-12-29 one job was admitted in about
  2.4 h. For this record `s-fine` was refused twice and admitted within the
  600 s wait, and `freq400` was admitted at once.
- Unit limit: H at T/400 used 5617 of 7000 s. A corner 25 % slower, or one that
  needs a longer record than 3.5 ms, will time out. Start-up time and amplitude
  at other corners are unknown, so record length and orbit current grid must be
  set per corner.

## Shortcuts

No reduced-Q or envelope shortcut is used, so section 4's real-Q comparison for
one is not needed. The orbit is the independently solved periodic orbit that
section 4 "Settled values" allows. It gives no start-up time; those are from the
full real-Q traces.

## Reproduce

Regenerate the qualification from the committed summaries, then verify every
file in the record:

```sh
r=sim/pierce/records/2026-12-30-05
python3 sim/pierce/qualify.py "$r"
(cd "$r" && sha256sum -c SHA256SUMS)
```

To repeat the two fleet jobs, use the reviewed revision with the 1 pF netlist
and its `s-fine` grid. Collect the outputs into a new directory.

```sh
work=$(mktemp -d)
git worktree add --detach "$work/checkout" 7138f7b24bdd521f42e51ce6a8dbbb03377c6235
cd "$work/checkout"
python3 sim/pierce/periodic.py decks s-fine "$work/sfine"
python3 sim/pierce/run.py decks tran-fh400,fs400 "$work/freq400"
for d in "$work/sfine" "$work/freq400"; do
    klt sim "$d/request.json" -o "$d/out" --report-out "$d/report.json" --wait-for-capacity 600
done
r="$work/record"
python3 sim/pierce/periodic.py collect s-fine "$work/sfine" "$r" --report "$work/sfine/report.json" \
    --trace sim/pierce/records/2026-12-30-03/summaries/start-s200.json
for u in fh400 fs400; do
    python3 sim/pierce/periodic.py freq "$u" "$work/freq400" "$r" --report "$work/freq400/report.json"
done
python3 sim/pierce/qualify.py "$r"
```
