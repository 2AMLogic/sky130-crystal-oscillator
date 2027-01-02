# Spec run 3, regraded: measured step pairs for DRIVE and I-ACT

This record replaces the verdicts of [record 2027-01-02-01](../2027-01-02-01/README.md).
It adds no simulation. All 966 measurements are those of record 01.
Record 01 stays as it was. Its conditions, extremes, device spreads, high-ESR
case and same-circuit checks still hold and are not repeated here.

Netlist SHA-256 `9d16fd9a862edf1bb1068c82ae4cbb50f9cc4c95507983111d7f86899cc442d0`,
ngspice 47, sky130A at open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, `tt_mm`, 1.80 V, 25 °C.

## Why it was regraded

Record 01 passed DRIVE and I-ACT on 55 draws. Only draws 0, 1 and 2 were solved at
both T/200 and T/400. For the other draws it estimated the T/400 solution from
those three and counted the estimate as an agreeing pair. Spec § 4 asks for a
measured repeat at the worst case, and the draws with the highest drive and
supply current had none.

## Verdicts

**MARGIN passes on all 200 draws. Every other row is incomplete.** No draw missed a limit.

| Row | Verdict | Draws that pass | Incomplete | Record 01 passed |
|---|---|---:|---:|---:|
| MARGIN | pass | 200 | 0 | 200 |
| START | incomplete | 55 | 145 | 55 |
| DUTY / LEVEL | incomplete | 55 | 145 | 55 |
| DRIVE | incomplete | 12 | 188 | 55 |
| I-ACT | incomplete | 7 | 193 | 55 |
| SUPPLY / EN | incomplete | 2 | 198 | 2 |
| FREQ | incomplete | 0 | 200 | 0 |
| I-OFF | incomplete | 0 | 200 | 0 |

I-ACT and I-OFF are reported only. No spec bound changes.

## Step pairs for DRIVE and I-ACT

A draw is graded if the nominal circuit and a draw reading at least as high were
both solved at T/200 and T/400, and every pair agrees within 5 %. The largest
difference widens the draws without their own pair. This is the rule FREQ and
I-OFF already use.

| Quantity | Highest measured pair (draw) | Largest difference | Highest draw, no T/400 | Draws graded |
|---|---:|---:|---:|---:|
| Drive N (µW) | 7.84 (2) | 0.074 % | 11.08 (143) | 12 |
| Drive H (µW) | 35.4 (2) | 0.017 % | 53.0 (143) | 15 |
| Supply N (µA) | 115.0 (1) | 0.21 % | 130.4 (39) | 23 |
| Supply H (µA) | 279.6 (2) | 0.10 % | 326.5 (143) | 7 |

DRIVE passes on draws 1, 2, 7, 41, 72, 79, 110, 114, 145, 147, 178 and 182.
I-ACT passes on 1, 2, 7, 145, 147, 178 and 182. `current_pairs` in
`summary.json` has every pair.

START, DUTY / LEVEL and SUPPLY / EN still use the estimated T/400 solution as
their settled reference on draws without their own. `step_error` in
`draws.json.gz` says `estimated` or `measured` for each draw and crystal.

## What else changed

- **Repeats are checked, not trusted by name.** A halved-step run counts only with
  the same draw, devices, condition and length as its base, its own deck, and a
  measured solver step that fits. Both standby runs must be shown settled up to
  `EN` falling, with no gap in any window. No repeat of a clock or standby run
  exists yet, so this changes no verdict here.
- **Start-up times can be taken again.** `units.json.gz` now keeps the cycles around
  the 90 % crossing and the settling region. They give the same times as the whole
  record for any settled reference within 0.15 % of the one used here. This was
  checked on all 114 returned cold starts with four random references each: 456
  of 456 were identical.
- **Jobs.** Each unit now names the fleet job it came from. One ran on the
  dispatch host (`local`).
- **Decks.** Packing rebuilt all 966 decks from the recorded inputs, and every
  digest matched the simulated deck.

## Finish the campaign

[`follow-up.json`](follow-up.json) lists the step repeats and high-ESR cases that
the returned draws call for. Issue #68 tracks these and the missing draws. Pack
the new results together with this record:

```sh
python3 sim/pierce/mismatch_record.py pack sim/pierce/records/<new id> sim/pierce/records/2027-01-02-02 CACHE
python3 sim/pierce/mismatch_record.py follow sim/pierce/records/<new id> > follow-up.json
```

The worst draw can change as draws arrive, so run `follow` again after each pack.

If a new orbit lies outside the kept cycles, START and DUTY / LEVEL of that draw
become incomplete with that reason. The whole cycles are in the fleet outputs while
the fleet keeps them. Collect each group named in `fleet-jobs.json` (the job ID
without `-sNN`) with `repo-script-submit.py --collect <group> --allow-partial --out CACHE/<group>`
and pack from `CACHE`. If they are gone, rerun the cold start: one seed
reproduces every value (record 01).

Regrade without a PDK:

```sh
sha256sum -c SHA256SUMS
python3 ../../mismatch_record.py grade . --out /tmp/run3-regrade
```

Record 01's own regrade command reproduces its verdicts only with the code at
commit `82236e8`, because the grader has changed since.
