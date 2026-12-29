# Record 2026-12-29-04 — Run 1 high-ESR startup control correction

**Seeded high-ESR control coverage is 0 of 10.** This record supersedes the
high-ESR interpretation in [record 2026-12-29-03](../2026-12-29-03/README.md).
Section 4 of the [target specification](../../../../spec/target-spec.md)
requires a 0.5 nA seed in the motional inductor at enable. Both previously
measured nominal decks relied on the enable transition alone.

| Unseeded probe | Motional peak in first → last eighth of 0.4 ms | Clock edges in final quarter |
|---|---:|---:|
| H nominal | 30.3 → 0.072 nA | 0 |
| N nominal | 43.2 → approximately 0 nA | 0 |

The original [probe waveforms’ metrics and deck hashes](../2026-12-29-03/high-esr.json)
remain the evidence for those two observations.

[`high-esr.json`](high-esr.json) identifies the ten seeded decks by SHA-256.
Each starts at the disabled operating point, raises EN, applies the specified
seed, and uses twice the selected condition’s measured negative resistance as
the crystal ESR. All ten have verdict `incomplete` because each lacks a
full-duration seeded waveform. No fleet job was submitted for this correction.

The source AC record covers 33,750 conditions on netlist
`5833a7298699c690a4d52d706f23e436402a86796a50426db2daa8fd8ecb653d`.
Regenerating the 25 margin decks and 25 gain-removed decks reproduced all
50 archived deck hashes. The measured AC counts are 739 margin misses and
33,750 gain-removed misses. See the [campaign commands](../../README.md#spec-run-1-marginpy)
to collect the seeded measurements into a later record.
