# Run 2 PVT start-up and standby regrade

This record supersedes the verdicts in [2026-12-31-01](../2026-12-31-01/README.md)
for issue #19. All six specification rows are incomplete. The fleet returned
135 nominal-pad and 32 AC-selected start-up conditions and 135 standby runs.
Of 4,390 required passive conditions, 31 match runs on all condition fields
and 4,359 have no transient.

| Row | Pass | Fail | Incomplete, run | Unrun |
|---|---:|---:|---:|---:|
| SUPPLY / EN, standby | 0 | 0 | 135 | 0 |
| CRYSTAL, N and H | 122 | 0 | 0 | 4,359 |
| DRIVE | 2 | 0 | 120 | 4,359 |
| START | 2 | 0 | 120 | 4,359 |
| FREQ | 0 | 0 | 167 | 4,359 |
| DUTY / LEVEL | 0 | 0 | 122 | 4,359 |

The coverage CSV maps each condition to its transient job and deck, orbit jobs,
applicable verdicts and reasons. S contributes 45 FREQ readings. The JSON case
records identify individual orbit decks and any alternate start-up evidence.
[Coverage](coverage.csv.gz) · [Start-up](startup-cases.json.gz) ·
[Standby](standby-cases.json) · [Summary](summary.json).

## Settled cycles and frequency

The 256-period solver-point tail can start thousands of cycles after settling.
For example, the typical N run in record 01 measured duty from 1.089292 ms,
after its reported settling time of 0.695019 ms. Its tail cannot exclude an
earlier settled pulse outside duty or rail limits. All 122 DUTY / LEVEL cases
with output therefore remain incomplete.

The fleet record retains frequency, crossing bounds and amplitude extrema over
the counted window. Its reductions omit the 256 individual durations. The
current reader retains the durations, crossings and per-cycle rail extrema.
A case can grade FREQ only with a bounded settled reference for its own
256 periods, one clock cycle per crystal cycle, and qualifying halved-step
comparisons. Both windows of each comparison must meet the same checks.

| Crystal | Largest observed absolute error, signed | Corner | Half-step at this corner |
|---|---:|---|---|
| N | −20.26 ppm | 32 MHz, 8 pF, sf, high R/C, −40 °C, 1.62 V, pads 3/3 | missing |
| H | +99.77 ppm | 16 MHz, 12 pF, ff, low R/C, 125 °C, 1.98 V, pads 1/1 | missing |
| S | −10.05 ppm | 24 MHz, 8 pF, tt, nominal R/C, −40 °C, 1.62 V, pads 2/2 | missing |

The typical and slowest nominal-growth pairs also exceed the 10 ppm comparison
budget once crossing bounds are included. The summary names all three
selections for each crystal. The H reading near the 100 ppm limit remains
incomplete.

## Orbit and start-up evidence

The source campaign reports netlist SHA-256
`9d16fd9a862edf1bb1068c82ae4cbb50f9cc4c95507983111d7f86899cc442d0`,
sky130A at open_pdks `f6eeac7`, ngspice 47 and klt 0.10.9. Each fleet input
is identified from its [job and deck manifest](../2026-12-31-01/decks.json.gz).
For 120 N/H conditions the manifest identifies unique orbit inputs.
Of those, 57 grids lack a bracket and two transients do not reach the orbit.
The other 61 meet the numerical DRIVE and START checks. Their verdicts depend
on combining orbit and transient jobs. Record 01 saved the environment of the
first reduction, so the individual worker model revisions cannot be compared.
Their measurements and numerical grades are retained, with both verdicts
incomplete pending the matching worker reports.

Typical N and H each have two candidate decks for every orbit unit ID. The
original reduction does not identify which grid it used. For DRIVE and START
we selected the matching 24 MHz, rated-load, nominal-pad, tt, 25 °C, 1.80 V
evidence in [record 2026-12-30-06](../2026-12-30-06/README.md). Its model,
netlist and simulator revisions match. Solving the six identified inputs for
each crystal from job `klt-sim-aaf04b903ac7` reproduces its archived interval.
Transients `n200` and `h100` from `klt-sim-c77172ad29f6` reach those orbits.
The case records retain the selected job and deck digests alongside the
discarded candidates. The run 2 transients still supply the clock readings.

The 2.0 ms held-90%-swing rule covers N at 24 MHz with 2/2 pF pads across all
loads and passive settings. This includes 77 required passive conditions.
The remaining applicable conditions use the 10 ms settling rule.

## Standby and fault control

All 135 standby runs meet the measured clock and pin level limits. Their
archived pre-fall amplitudes and cycle counts do not locate the last cycle
relative to EN. None can establish continuous oscillation through the edge.
The new reduction records the first and last whole-cycle boundaries and the
longest period in the pre-fall window.

The T/50 quiet-current readings are 1.419 nA at typical and 2.158 µA at the
worst observed corner, ff at 125 °C and 1.98 V. Both T/100 comparisons are
missing. The current comparison is incomplete for subsequent I-OFF work.

The replacement stuck-enabled control disconnects the enable gates inside
the oscillator and drives them through start-up. The external EN still falls
at 1.700 ms. It measured 1.80 V before falling and 0 V throughout the
10–110 µs check. During that window the reader counted 2,398 buffered clock
rises and 2,397 motional-current rises. The largest gap was 41.73 ns. The
clock reached 1.803 V against a 0.180 V ceiling, so the clock check fails.

This single control ran locally with ngspice 47 and the matching sky130A PDK.
The receipt records the source netlist, deck and rawfile digests and simulator
settings. The earlier control with EN held high contributed no evidence to
this check. [Control deck](ctl-enabled.spice) · [Measurement](ctl-enabled.json)
· [All controls](controls.json).

Regenerate the case tables and counts with `python3 regrade.py` from this
directory. The script verifies the source campaign checksums and uses the
archived reductions and the corrected control receipt. Verify this record
with `sha256sum -c SHA256SUMS`.
