# Spec run 3: local mismatch on the 64-unit oscillator

Netlist SHA-256 `9d16fd9a862edf1bb1068c82ae4cbb50f9cc4c95507983111d7f86899cc442d0`.
ngspice 47, sky130A at open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, combined library, section `tt_mm`.
Condition: 1.80 V, 25 °C, 24 MHz, rated load, nominal pads ([spec §§ 2–5](../../../../spec/target-spec.md)).
Draw `d` uses ngspice seed `d`, for `d` = 1 to 200. Draw 0 is the nominal circuit: section `tt`, no seed.

## Verdicts

**The campaign is not finished. The AC sweep finished, so MARGIN passes on all 200 draws and every other row is incomplete.** The start-up, orbit and clock runs came back for 55 of the 200 draws and the standby runs for 2. The batch fleet refused the other submissions for lack of capacity. A row passes only when all 200 draws pass. No draw missed a limit.

| Row | Verdict | Draws that pass | Miss | Incomplete |
|---|---|---:|---:|---:|
| DRIVE | incomplete | 55 | 0 | 145 |
| DUTY / LEVEL | incomplete | 55 | 0 | 145 |
| FREQ | incomplete | 0 | 0 | 200 |
| I-ACT | incomplete | 55 | 0 | 145 |
| I-OFF | incomplete | 0 | 0 | 200 |
| MARGIN | pass | 200 | 0 | 0 |
| START | incomplete | 55 | 0 | 145 |
| SUPPLY / EN | incomplete | 2 | 0 | 198 |

I-ACT and I-OFF are reported here and are not submitted for ratification. No spec bound changes.
`draws.json.gz` has the verdict, seed, device digest, figures and the reason for each incomplete entry of every returned draw. `summary.json` lists the incomplete draws of each row.

Draws with start-up, orbit and clock runs: 1, 2, 4, 5, 6, 7, 8, 9, 11, 12, 36, 38, 39, 40, 41, 42, 43, 45, 46, 70, 72, 73, 74, 75, 76, 77, 79, 80, 104, 106, 107, 108, 109, 110, 111, 113, 114, 138, 140, 141, 142, 143, 144, 145, 147, 148, 172, 174, 175, 176, 177, 178, 179, 181, 182.

Draws with standby runs: 1, 2.

The AC sweep behind MARGIN came back for 200 draws.

## Extremes over the returned draws

| Figure | N | H | Limit |
|---|---|---|---|
| `R_neg` / 60 Ω | 14.49 to 19.36 | 5.42 to 6.24 | ≥ 3.0 |
| Time to 90 % of settled swing (ms) | 0.247 to 0.393 | 0.930 to 1.187 | ≤ 2.0 N |
| Settled by (ms) | 0.580 to 0.781 | 1.073 to 1.363 | ≤ 10 H |
| Drive (µW) | 7.1 to 11.1 | 31.6 to 53.0 | ≤ 100 |
| Duty | 0.481 to 0.513 | 0.479 to 0.518 | 0.45 to 0.55 |
| Supply current (µA) | 107.7 to 130.6 | 271.4 to 326.9 | ≤ 600 N, ≤ 1200 H |
| Clock error, reading (ppm) | -4.50 to -4.22 | 0.19 to 0.77 | ±100 |

The S fixture, used for FREQ only, reads -13.18 to -12.00 ppm.
In standby the quiet supply current is 1.48 to 1.55 nA over 2 draws, `CLK_OUT` stays below 0.19 µV and the crystal pins below 0.38 mV with either disturbance.

## Halved-step repeats

FREQ and I-OFF need the run repeated at half the step. A draw is graded when the nominal circuit and a draw reading at least as far out were both repeated and every repeat agreed. The largest difference widens every reading.

| Quantity | Draw | Step | Half step | Difference | Agrees |
|---|---|---:|---:|---:|---|
| Clock H (ppm) | 0 (nominal) | 0.387 | not run | | no |
| Clock H (ppm) | 143 (furthest) | 0.767 | not run | | no |
| Clock N (ppm) | 0 (nominal) | -4.406 | not run | | no |
| Clock N (ppm) | 110 (furthest) | -4.496 | not run | | no |
| Clock S (ppm) | 0 (nominal) | -12.990 | not run | | no |
| Clock S (ppm) | 72 (furthest) | -13.178 | not run | | no |
| Standby current (nA) | 0 (nominal) | 1.419 | not run | | no |
| Standby current (nA) | 1 (furthest) | 1.555 | not run | | no |

The settled references were solved at T/200 on every returned draw and again at T/400 on draws 0, 1, 2 (H); 0, 1, 2 (N); 0, 1, 2 (S). The T/400 to T/200 ratio varies between those draws by at most 4.6e-05 for the crystal current and swing and 8.3e-04 for the supply current. A draw without its own T/400 solution takes the middle of the observed ratios, and their whole range is added to its error.

## High-ESR crystal

`R_m` is at least twice the largest `R_neg` of the condition. Each case must fail to start. The campaign asks for both crystals at the nominal circuit and at the draws with the smallest and largest `R_neg`. Only the cases below ran, and the others are open.

| Draw | Crystal | `R_m` (Ω) | Over the draw's own `R_neg` | Failed to start |
|---|---|---:|---:|---|
| 142 | H | 749.2 | 2.000 | yes |

## What varies, and how `m` enters

Every deck prints the circuit ngspice expanded (`listing expand`). The spreads below are over 200 drawn AC decks. Every drawn value differs in every draw.

| Device | `W/L` (µm) | `m` | Threshold σ drawn (mV) | σ of one unit, from the model (mV) | One unit over √`m` (mV) |
|---|---|---:|---:|---:|---:|
| `XMGAINN` | 10/0.25 | 80 | 2.61 | 2.68 | 0.30 |
| `XMGAINP` | 20/1 | 64 | 1.51 | 1.31 | 0.16 |
| `XMN1` | 6/0.5 | 4 | 2.24 | 2.22 | 1.11 |
| `XMN2` | 6/0.5 | 16 | 2.37 | 2.22 | 0.56 |
| `XMPF` | 10/1 | 3 | 1.86 | 1.85 | 1.07 |
| `XMP1` | 20/1 | 1 | 1.31 | 1.31 | 1.31 |
| `XMOUTN` | 5/0.15 | 1 | 5.94 | 5.99 | 5.99 |
| `XMOUTP` | 12/0.15 | 1 | 4.40 | 4.36 | 4.36 |

| Family | Varies | Model term |
|---|---|---|
| `nfet_01v8`, `pfet_01v8` | yes | threshold (`delvto`) only, σ ∝ 1/√(W·L·`mult`) |
| `res_high_po_0p35`, `res_xhigh_po_0p35` | yes | body and both heads |
| `cap_mim_m3_1` | yes | area capacitance, one unit of `XC1` drawn at σ = 0.020 % |
| Crystal, board and pad capacitance, supply, the 50 fF load | no | ideal elements |

The library carries no current-factor or oxide mismatch. Its oxide term is
commented out. That leaves out a real contribution, so the spread of mirror
ratios and gain is **understated** by that term.

The random terms scale with the subcircuit parameter `mult`, which the netlist
never sets. It sets `m` on the FETs and `mf=8 m=8` on `XC1` and `XC2`. `m`
multiplies the finished device, and this library's MIM model has no `mf`
parameter. All units of a parallel group therefore share one draw with the
spread of a single unit, as the table shows. Real units vary independently, so
the group's spread is **overstated** by √`m`: √80 for `XMGAINN`, √64 for
`XMGAINP` and √8 for the load capacitors. For those devices the bias is
pessimistic. Differences between the units inside a group are not simulated.
The netlist comment that `mf` averages the mismatch term does not hold for this
library.

## Same circuit in every deck

`devices_sha256` in each unit is the digest of every expanded card below the
oscillator instance together with the drawn values. It is equal across the AC,
start-up, orbit, clock and any standby decks of N, H and S for 55 of the 55
draws that have more than an AC deck, and no two of the 200 returned draws share a digest. The same check makes a draw incomplete
if one of its decks differs. Draw 0 is excluded: its random terms are multiplied
by zero, but the listing still prints an unused random factor.

A repeated seed reproduces its result. The start-up, orbit and clock units of seed 2 (13)
and the AC sweeps of 55 seeds each ran in two fleet jobs. Deck, devices and every value the reduction keeps, including each
start-up cycle, are identical in 68 of 68 (`repeated_units` in
[`fleet-jobs.json`](fleet-jobs.json)).

## Method

The measurement rules and graders are those of
[record 2026-12-31-04](../2026-12-31-04/README.md), applied to one draw at a
time by [`mismatch_record.py`](../../mismatch_record.py).

- **Real Q.** Every transient uses the physical motional `L`, `C` and `R`. No
  time scaling and no lowered Q.
- **START, DRIVE, DUTY / LEVEL, I-ACT** use one cold start per crystal from the
  disabled state with the 0.5 nA seed, N at T/200 and H at T/100. The last 256
  motional cycles must lie within 1 % of an independent settled solution.
  Clock levels and duty are checked on every cycle at the solver's own points.
- **Settled solution.** Three forced currents bracket the point where the port
  cancels the crystal resistance, as in record 04.
- **FREQ** uses 256 settled clock periods at T/200. N is read from its cold
  start. H and S start with a current already near the settled value, which
  replaces only the seed. They are graded only if they arrive at the same
  independent solution. No start-up figure is taken from them.
- **SUPPLY / EN and I-OFF** use one enabled run per disturbance (quiet, `XIN`,
  `XOUT`) that starts near the settled current, drops `EN` after 0.55 ms and
  continues through the standby window.

## Coverage and how to finish it

Waveforms are about 0.5 GB per draw, so each fleet shard reduces its own draws
and returns the measurements. [`fleet-jobs.json`](fleet-jobs.json) lists each job
with its draws, source commit, instance type and times. All fleet units come from
ngspice 47 in image `ami-04c35181d1241a5fa`. Units under `local` ran one at a
time on the dispatch host, with the same ngspice, model and netlist revisions.

The shared vCPU budget was full for most of the session, and 0 of the returned
units failed. The draws without a result are incomplete only because their jobs
were never launched or were withdrawn while waiting. The missing draws can be
added to this record's measurements. Submit `sim/pierce/mismatch.py` as a
repo-script shard with `--wait-for-capacity 600`:

```sh
mismatch.py worker mm-out --draws 3,37,71,105,139,173 --no-standby   # about 35 min on 8 cores
mismatch.py worker mm-out --standby 3,4,5,6,7,8,9,10                  # quiet, XIN, XOUT
mismatch.py worker mm-out --units follow-up.json                     # from the next line
python3 sim/pierce/mismatch_record.py follow CACHE > follow-up.json
python3 sim/pierce/mismatch_record.py pack sim/pierce/records/<new id> CACHE
```

`follow` lists the half-step repeats and high-ESR cases the returned draws call
for. [`follow-up-1.json`](follow-up-1.json), [`-2`](follow-up-2.json) and
[`-3`](follow-up-3.json) are the lists submitted here. `-3` is the subset of the first two
that fitted the remaining time.

Regrade this record without a PDK:

```sh
sha256sum -c SHA256SUMS
python3 ../../mismatch_record.py grade . --out /tmp/run3-regrade
```
