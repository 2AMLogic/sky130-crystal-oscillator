# Run 2 follow-up on the 64-unit oscillator

Netlist SHA-256 `9d16fd9a862edf1bb1068c82ae4cbb50f9cc4c95507983111d7f86899cc442d0`.
Local ngspice 47, sky130A at open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`.
This record continues the baseline regrade in [record 03](../2026-12-31-03/README.md)
and the open conditions identified in [record 01](../2026-12-31-01/README.md).
The limits and measurement rules are in [spec §§3–5](../../../../spec/target-spec.md).

## Run 2 verdicts

All six rows remain incomplete. 171 of the 4,526 required start-up conditions have output. All 135 standby cases have an archived or local run. The table counts missing start-up simulations separately from incomplete measurements.

| Specification row | Pass | Fail | Incomplete among runs | Unrun |
|---|---:|---:|---:|---:|
| SUPPLY / EN | 50 | 0 | 85 | 0 |
| CRYSTAL | 67 | 0 | 59 | 4,355 |
| DRIVE | 67 | 0 | 59 | 4,355 |
| START | 65 | 0 | 61 | 4,355 |
| FREQ | 6 | 0 | 165 | 4,355 |
| DUTY / LEVEL | 63 | 0 | 63 | 4,355 |

### Recovered orbit references and standby

The final collection for record 01 contained all N orbit jobs. Its outstanding current brackets covered 33 N and 24 H conditions.
The recentered T/200 and T/400 solutions agree at all 57 conditions.

| Check across the 57 conditions | Pass | Fail | Incomplete |
|---|---:|---:|---:|
| DRIVE | 57 | 0 | 0 |
| START | 57 | 0 | 0 |
| DUTY / LEVEL | 57 | 0 | 0 |

The 50 completed local standby repetitions cover quiet, XIN or XOUT separately. Across the 57 dependent runs, 50 pass, 0 fail and 7 remain incomplete. Three repeats were in progress at the cutoff and four had yet to start. Archived pre-fall extrema omit the cycle timestamps and sampling coverage needed to prove the initial state and both level windows. An independent orbit alone cannot supply that evidence. For start-up cases lacking an attributable local trace, the archived worker receipts do not identify the loaded model revision.

### The two historical non-arrivals

Each row compares the original T/20 export and native solver points from the same repeated start-up against the archived orbit. Both use the same per-cycle peak interpolation. The last columns use the independently repeated local orbit. Swing deviations are worst case across the final 256 cycles and both reference endpoints.

| Condition | Export swing deviation | Native swing deviation | Native within 1% locally | Guaranteed settled (ms) | DRIVE / START / DUTY |
|---|---:|---:|---|---:|---|
| `H_f16_cl12_ff_rlow_clow_t125_v198_p33` | 1.224% | 0.322% | yes | 1.9122 | pass / pass / pass |
| `N_f16_cl8_ff_rhigh_chigh_t125_v162_p11` | 1.029% | 0.022% | yes | 0.5518 | pass / pass / pass |

### Which cycles START is graded on

START and DUTY / LEVEL in this record come from whole cycles at native solver
points, recorded from enable. The T/20 export envelope of the same transient
overshoots the swing and misses the 1% arrival band at two of the conditions
solved against their local orbit. The shared grader
([`pvt_record.py`](../../pvt_record.py)) uses native timing where a unit has
it and refuses timing that does not end on the native cycles. A unit with
only the export envelope stays incomplete when that envelope does not arrive.

| Condition | Export swing deviation | Native swing deviation | START timing |
|---|---:|---:|---|
| `N_f16_cl8_ff_rhigh_chigh_t125_v162_p11` | 1.024% | 0.022% | native, pass |
| `N_f16_cl8_ff_rhigh_chigh_t125_v162_p31` | 1.047% | 0.017% | native, pass |

[Summary](summary.json) lists them under `export_envelope_misses`, with both
diagnostics in `arrival_comparisons`. The `_p11` condition is also one of the
historical non-arrivals above, where its export deviation is against the
archived orbit.

### Clock verdicts

Typical and worst refer to record 03’s typical condition and its largest observed absolute nominal-step reading for each crystal. The difference bound includes both timestamp uncertainties. Each interval includes the difference bound.

| Selection | Condition | Bounded difference (ppm) | Frequency interval (ppm) | Verdict |
|---|---|---:|---:|---|
| N typical | `N_f24_cl10_tt_rnom_cnom_t25_v180_p22` | 4.36 | -10.19 to +1.40 | pass |
| N worst | `N_f32_cl8_sf_rhigh_chigh_t-40_v162_p33` | 4.32 | -29.23 to -17.72 | pass |
| H typical | `H_f24_cl12_tt_rnom_cnom_t25_v180_p22` | 4.40 | -5.53 to +6.13 | pass |
| H worst | `H_f16_cl12_ff_rlow_clow_t125_v198_p11` | 3.97 | +57.75 to +68.27 | pass |
| S typical | `S_f24_cl8_tt_rnom_cnom_t25_v180_p22` | 4.04 | -18.45 to -7.50 | pass |
| S worst | `S_f24_cl8_tt_rnom_cnom_t-40_v162_p22` | 3.89 | -18.32 to -7.96 | pass |

The historical +99.77 ppm H estimate used the deck maximum step. The repeated H clock is +57.75 to +68.27 ppm against the ±100 ppm limit. Other conditions without a qualified measurement remain individually incomplete for FREQ. The unrun passive conditions leave the global worst case open.
For each crystal the selected worst corner also has the largest absolute step-corrected reading among the local traces.

### Previously unrun passive conditions

Of the 4,359 previously unrun passive conditions (1,945 N and 2,414 H), the four trials below have real-Q traces and independent orbit pairs. The other 4,355 conditions carry a named not-run reason in the coverage table. The fleet submission requested a 600-second capacity wait and stopped at input upload.

| Condition | Solver time (min, local wall clock) | DRIVE | START | DUTY / LEVEL | FREQ |
|---|---:|---|---|---|---|
| `H_f16_cl8_ff_rlow_clow_t-40_v198_p11` | 57.1 | pass | pass | pass | incomplete |
| `H_f32_cl12_ff_rhigh_chigh_t125_v162_p33` | 43.5 | pass | pass | pass | incomplete |
| `N_f16_cl12_ff_rhigh_chigh_t125_v162_p33` | 37.9 | pass | pass | pass | incomplete |
| `N_f32_cl12_ff_rhigh_chigh_t-40_v162_p33` | 73.6 | pass | pass | pass | incomplete |

The two high-ESR controls both decayed and produced zero buffered-clock edges in their final quarter. The original negative-resistance sweep supplies the passive selection. All timing grades use measured real-Q transients.

## Paired orbit and start-up measurements

The search seed for each forced-port current grid is the mean of the archived
solver-window RMS extrema, multiplied by √2. At 98%, 100% and 102% of that
estimate, the independent forced circuit measures port resistance, reactance,
swing and supply current. It must bracket the falling crossing of the motional
resistance at T/200 and T/400. The existing solver carries grid curvature,
harmonic residual, forced-window drift and the step comparison into its
intervals. The transient supplies no point on the resistance curve.

New start-up decks run from the disabled operating point with the 0.5 nA seed
and the real-Q crystal. They also save the solver's time points from enable.
The last 256 whole motional cycles must reach the entire independent current
and swing intervals within 1%. The collector measures 90% swing and the
earliest possible and guaranteed settling times over the full trace.
For DUTY / LEVEL it checks the falling and bounding rising crossings of
every complete buffered-clock period and the sampled rail extrema. The
continuous passing window must start by the beginning of the earliest
potentially settled cycle and reach the last whole cycle. A definite
violation after guaranteed settling fails the case.

Each new standby measurement checks continuity in the ten microseconds
before EN falls against its own orbit. It also checks solver sampling and
levels in both specified post-fall windows. Each disturbance has a separate
deck and receipt.

## Clock frequency

The base real-Q transient runs at T/200 and the repeat at T/400 from enable.
Two finite pulse trains on isolated nodes place solver breakpoints around
the first and last rising edges of the final 256 whole clock periods. Both
the global maximum step and the spacing of the markers halve on the repeat.
The measurement still uses the actual steps bracketing both VDD/2 crossings,
the actual trapezoidal phase correction and the per-cycle amplitudes.
The case needs two settled, one-to-one windows and a difference interval
within ±10 ppm. The whole difference bound widens the fine frequency
interval before grading against ±100 ppm.

The known-answer decks use a lossless LC with an analytic initial amplitude,
a buffered clock derived from its voltage, and the same breakpoint schedule
and reader. The nominal clock passes at −5.55 to +5.47 ppm. The +200 ppm
clock fails at +194.45 to +205.47 ppm. Both comparisons include their
endpoint uncertainties.

## Passive conditions

The passive trials select the lowest AC margin and slowest predicted growth
within the previously unrun conditions of each crystal. The 32 MHz trials
have the lowest margins, 5.600 for N and 3.169 for H. The 16 MHz trials
have the slowest predicted growth, 20,690 s⁻¹ for N and 4,115 s⁻¹ for H.
[Source AC sweep](../2026-12-30-06/passive-below-typical.csv.gz).
They use physical motional L, C and R throughout.
The `klt sim --backend batch --wait-for-capacity 600` submission stopped
during input upload because the `batch-runner-submit` profile was unavailable.
[Fleet submission receipt](fleet-attempt.json). The missing profile is tracked
in [2AMLogic/2am#10592](https://github.com/2AMLogic/2am/issues/10592).

The `local-54-*` units in this record were then run as a grid on the shared
dispatch worker. That should have waited for the fleet. The campaign tool now
writes fleet requests for every group and runs at most one unit locally.

## Evidence and reproduction

[Coverage by condition](coverage.csv.gz) gives the run kind, all ten condition
fields, the issue-54 group, applicable verdicts, reasons and input references.
The `previously-unrun-passive` group is the complete denominator for item 4.
[Summary](summary.json) lists the six row counts, selected frequency pairs
and controls. [Start-up cases](startup-cases.json.gz) and
[standby cases](standby-cases.json.gz) give the supporting measurements.
[Local reductions](measurements.json.gz) retain the input and waveform
digests, environment, numerical orbit points, clock windows, start-up
timing and pre-fall measurements. Local job names group units by experiment.
Each input is identified by its unit and deck SHA-256.
[Unfinished local runs](partial-runs.json) identifies repeats in progress at
the campaign cutoff, their input digests, requested stop times and last
reported simulation times. Only completed runs contribute measurements.

Replay the grades without a PDK from this directory.

```sh
sha256sum -c SHA256SUMS
python3 regrade.py --out /tmp/run2-regrade
```

To repeat a measurement, use a fresh work directory and the pinned PDK.
For example, these commands submit and collect the high-error H clock pair.

```sh
work=$(mktemp -d)
u=H_f16_cl12_ff_rlow_clow_t125_v198_p11
python3 campaign.py frequency "$work" --unit "${u}_f200" --unit "${u}_f400"
j="$work/frequency/job-00"
klt sim "$j/request.json" --backend batch --wait-for-capacity 600 \
    -o "$j/out" --report-out "$j/report.json"
python3 collect.py --fleet "$work" "$work/reductions" frequency
```

`campaign.py GROUP DIR` prints one submission command for each job of a group.
The other groups are listed by `campaign.py --help`. `--debug-unit UID` runs a
single unit locally, and `collect.py` without `--fleet` reduces it.
Both collection paths check each deck and waveform against its reported SHA-256.
Fleet units also need a passing status, a zero exit code and no timeout.
A verified trace that ends too early for the measurement is saved with the
unit's receipt and the numerical reason. Collection continues with the other
units. The packed summary lists these diagnostics under `waveform_problems`.
Recollecting an identical reduction is safe. Collect a different run of the same
unit in a fresh cache. The collector rejects conflicting receipts before writing.

To repeat the four real-Q passive trials and their forced-orbit grids, run
the submission commands printed by each `campaign.py` call and wait for
their reports before collecting that group.

```sh
python3 campaign.py passive "$work"
# Submit the passive jobs and wait for their reports.
python3 collect.py --fleet "$work" "$work/reductions" passive --passive-seeds "$work/passive-seeds.json"
python3 campaign.py passive-orbit "$work"
# Submit the passive-orbit jobs and wait for their reports.
python3 collect.py --fleet "$work" "$work/reductions" passive-orbit
```

With `$work/passive-seeds.json` present, each orbit deck includes its trial's
condition, job ID, deck and tail hashes, and measured RMS-current interval.
The worker's deck hash covers that seed. Packing and grading check the seed and
forced-current grid against the selected trial. An empty work directory uses
the committed seed manifest to reproduce the original decks.

`python3 regrade.py --pack "$work/reductions" --out "$work/record"` writes
the compact measurements and grades for the collected units. Packing requires
a nonempty reduction cache and a separate new or empty output directory. It
grades the staged record before publishing the directory.
