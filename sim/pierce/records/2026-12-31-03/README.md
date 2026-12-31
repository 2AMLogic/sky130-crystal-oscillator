# Run 2 PVT baseline verdicts

All six specification rows are incomplete. Of the 4,526 required start-up conditions,
167 have transient results and 4,359 passive conditions have no run. All 135
standby runs returned results. This regrade uses the measurements and job
identities in [record 02](../2026-12-31-02/README.md), which identifies the
source decks and the independent typical-corner DRIVE and START evidence.

| Specification row | Pass | Fail | Incomplete among runs | Unrun |
|---|---:|---:|---:|---:|
| SUPPLY / EN, standby | 0 | 0 | 135 | 0 |
| CRYSTAL, N and H | 0 | 0 | 122 | 4,359 |
| DRIVE | 2 | 0 | 120 | 4,359 |
| START | 2 | 0 | 120 | 4,359 |
| FREQ | 0 | 0 | 167 | 4,359 |
| DUTY / LEVEL | 0 | 0 | 122 | 4,359 |

The coverage table maps every condition to its job, deck, applicable verdicts
and reasons. S contributes 45 FREQ measurements.
[Coverage](coverage.csv.gz) · [Start-up cases](startup-cases.json.gz) ·
[Standby cases](standby-cases.json.gz) · [Summary](summary.json).

## Clock and start-up evidence

All 122 N/H solver-point tails show one buffered pulse per whole crystal
cycle throughout the saved trace. Their nine start-up jobs have identifiable
decks, but the archive gives only a common worker environment. None of these
nine jobs has a receipt binding it to the baseline revision of the models
loaded through `$PDK_ROOT`. Each case retains its one-to-one observation and
an incomplete baseline CRYSTAL verdict.

The two typical N/H DRIVE and START passes use the identified orbit and
transient jobs from record 02. Their receipts bind netlist
`9d16fd9a862edf1bb1068c82ae4cbb50f9cc4c95507983111d7f86899cc442d0`
and sky130A open_pdks `f6eeac7` to ngspice 47 and klt 0.10.9.
The remaining 120 measured N/H cases lack a qualified orbit, arrival or
model comparison. All 122 DUTY / LEVEL cases lack coverage of every settled
cycle. [Orbit and transient selection](../2026-12-31-02/README.md#orbit-and-start-up-evidence).

All 167 archived FREQ readings lack the solver timestamps needed to correct
for the trapezoidal phase shift over the measured steps. The archive also
omits the individual 256 periods needed to verify the settled window.
The +99.77 ppm H reading at 16 MHz used a correction based on the deck's
maximum step. It remains available as a historical estimate. The actual-step
frequency error and worst corner remain unresolved.

New reductions use the actual steps between the first and last counted
crossings. Both halved-step windows must be settled and track the crystal.
The grader bounds the fine-minus-coarse difference using both endpoint
uncertainties and widens the fine reading by that difference bound before
applying ±100 ppm. At corners without a repeat, it widens the base reading
using the largest bound from the qualifying comparison corners.

## Standby and controls

All 135 archived standby cases have sampled clock and pin extrema within the
level limits. Their reductions lack the timestamps needed to verify maximum
sample spacing in either window or continuous oscillation up to the EN fall.
Both level checks and the case verdicts are incomplete. The T/50 quiet
current readings of 1.419 nA at typical and 2.158 µA at the worst observed
corner still lack T/100 comparisons.

The +200 ppm control gives a bounded interval of +199.61 to +200.39 ppm and
fails FREQ. Removing the 1.62 V standby runs leaves 90 passes and 45
missing runs out of 135 required. Removing the 16 MHz or 32 MHz start-up
results leaves 818 or 922 missing CRYSTAL cases respectively out of 4,481.
Each removal makes its row incomplete. The archived circuit controls include
the stuck-enabled run that measured 1.803 V on the clock with external EN low.
[Control results](controls.json) · [Stuck-enabled measurement](../2026-12-31-02/ctl-enabled.json).

Run `python3 regrade.py` from this directory to regenerate the five data files,
then `sha256sum -c SHA256SUMS` to verify the record.
