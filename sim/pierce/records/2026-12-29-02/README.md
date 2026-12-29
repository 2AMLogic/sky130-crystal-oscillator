# Record 2026-12-29-02: spec run 1, small-signal sweep at every condition (issue #18)

Netlist [`design/netlist/pierce_osc.spice`](../../../../design/netlist/pierce_osc.spice),
SHA-256 `5833a7298699c690a4d52d706f23e436402a86796a50426db2daa8fd8ecb653d`.
ngspice 47, sky130A at open_pdks `f6eeac7`. No layout, no mismatch. Earlier
records are unchanged.

This covers **run 1 only**. It does not show MARGIN (run 3, #20) or CRYSTAL
(run 2, #19) as met. No spec bound changes.

## Verdicts

| Item | Result |
|---|---|
| MARGIN, AC part (`R_neg` / 60 Ω ≥ 3.0, N and H) | **miss**: 739 of 33,750 conditions below 3.0; 0 incomplete |
| Sustaining gain removed (`XMGAINN` deleted) | **fails**, as required: 33,750 of 33,750 miss (`R_neg` −150 to −46 Ω) |
| High-ESR crystal (`R_m` = 2 `R_neg`), time domain | **incomplete**: 2 of 10 cases run (both decay); see below |

| Crystal | Conditions | `R_neg` / 60 Ω | Below 3.0 |
|---|---:|---|---:|
| N | 16,875 | 6.68 to 38.72 | 0 |
| H | 16,875 | 2.38 to 8.94 | 739 |

**Every miss is crystal H at rated `C_L` = 8 pF**, at all five frequencies.
At H's own 24 MHz / 12 pF point the smallest margin is 5.01. No sweep lacked a
root. CRYSTAL asks for 8 to 12 pF, so this is a design gap (or a spec question
for a decision record), not something this record changes.

## Least margin by frequency and rated load

Smallest `R_neg` / 60 Ω over all 225 PVT-and-passive conditions and 5 pad pairs.

| f (MHz) | H, 8 pF | H, 10 pF | H, 12 pF | N, 8 pF | N, 10 pF | N, 12 pF |
|--:|--:|--:|--:|--:|--:|--:|
| 16 | 2.80 (27 miss) | 5.39 | 7.69 | 27.21 | 30.87 | 23.80 |
| 20 | 2.70 (45 miss) | 4.95 | 6.49 | 24.51 | 21.85 | 16.08 |
| 24 | 2.59 (85 miss) | 4.53 | 5.01 | 21.68 | 16.11 | 11.52 |
| 28 | 2.49 (176 miss) | 4.12 | 3.95 | 17.38 | 12.31 | 8.62 |
| 32 | 2.38 (406 miss) | 3.63 | 3.18 | 14.15 | 9.67 | 6.68 |

## For run 2

N and H at 16 and 32 MHz, rated 8 and 12 pF. Growth rate is
`(R_neg − R_m) / (dX/dω)`, with `X` the motional-loop reactance taken from the
sweep (close to `2 L_m`). `bvd.growth_rate_form` is not used: it expects the
resistance at the `XIN`–`XOUT` test plane, and this `R_neg` is in the motional
plane. In each of these eight groups the two extremes are the same condition.

| Crystal | f (MHz) | C_L (pF) | Least margin | at | Slowest growth (1/s) | at | Passive conditions below worst typical |
|---|--:|--:|--:|---|--:|---|--:|
| H | 16 | 8 | 2.80 | fs, R low, C low, -40 °C, 1.98 V, pads (1,1) | 1854 | fs, R low, C low, -40 °C, 1.98 V, pads (1,1) | 74 |
| H | 16 | 12 | 7.69 | ff, R low, C low, -40 °C, 1.98 V, pads (1,1) | 6894 | ff, R low, C low, -40 °C, 1.98 V, pads (1,1) | 87 |
| H | 32 | 8 | 2.38 | fs, R low, C low, -40 °C, 1.98 V, pads (1,1) | 5707 | fs, R low, C low, -40 °C, 1.98 V, pads (1,1) | 73 |
| H | 32 | 12 | 3.18 | ff, R high, C high, 125 °C, 1.62 V, pads (3,3) | 8981 | ff, R high, C high, 125 °C, 1.62 V, pads (3,3) | 142 |
| N | 16 | 8 | 27.21 | ff, R low, C low, 25 °C, 1.98 V, pads (1,1) | 27688 | ff, R low, C low, 25 °C, 1.98 V, pads (1,1) | 74 |
| N | 16 | 12 | 23.80 | ff, R high, C high, 125 °C, 1.62 V, pads (3,3) | 24179 | ff, R high, C high, 125 °C, 1.62 V, pads (3,3) | 68 |
| N | 32 | 8 | 14.15 | ff, R high, C high, 125 °C, 1.62 V, pads (3,3) | 56936 | ff, R high, C high, 125 °C, 1.62 V, pads (3,3) | 46 |
| N | 32 | 12 | 6.68 | sf, R high, C high, -40 °C, 1.62 V, pads (3,3) | 26171 | sf, R high, C high, -40 °C, 1.62 V, pads (3,3) | 96 |

All 30 groups are in `summary.json`. Every passive (non-typical R or MIM)
condition whose margin is below the worst typical-passive one of the same
crystal, frequency and load is listed in `passive-below-typical.csv.gz`
(2426 rows).

## High-ESR crystal

An AC grade is automatic here (`R_neg / R_m` = 0.5), so section 4 needs a time
domain run. `margin.py esr-decks` defines 10: per crystal the nominal
condition, the largest `R_neg` (most gain), the least margin and slowest growth
(which include the 16 and 32 MHz worst cases), and a halved-step repeat of
nominal. **The fleet refused this job for lack of capacity** (the shared vCPU
budget) on every attempt, so the set is incomplete. What ran is in
`high-esr.json`, as single-operating-point local probes:

| Case | `R_m` (Ω) | Motional peak, first → last eighth of 0.4 ms | Clock edges, last quarter | Result |
|---|---:|---|---:|---|
| `H_nominal` | 675 | 30.3 → 0.072 nA | 0 | decays, no clock |
| `N_nominal` | 2474 | 43.2 → 0.000 nA | 0 | decays, no clock |

Not run: `H_leastmargin`, `H_maxrneg`, `H_nominal_half`, `H_slowest`, `N_leastmargin`, `N_maxrneg`, `N_nominal_half`, `N_slowest`.

The crystal is excited by the `EN` step itself; no separate 0.5 nA seed is
injected. The clock toggles a few times after enable (4 edges) and then stops.

## Method

- One deck per composed model set (5 MOS × 5 passive = 25), each included
  once; `alter` / `set temp` step temperature, supply, `C0`, board capacitor
  and pads (270 operating points per deck).
- Removing the motional branch makes the circuit independent of frequency, so
  each operating point gets five AC windows, ±0.5 % about 16, 20, 24, 28 and
  32 MHz, 41 points each. `f_s` and `L_m` are recomputed per frequency and load.
  The largest `|Im Z|` is 0.19 of the branch reactance at a window edge, so each
  window brackets the root.
- Each pin carries the netlist's 8 pF MIM plus board capacitor (5 / 9 / 13 pF),
  pad (1, 2 or 3 pF) and 0.5 pF stray. The 0.5 pF `C_int` allowance is **not**
  added: it is left to the device models (no layout parasitics).
- A missing or short sweep grades incomplete; a complete one with no root
  grades miss.
- At the 50 points shared with record 2026-12-29-01, `R_neg` agrees to within
  1e-8 (relative).

## Sharding and runs

| Data | Shards | Job |
|---|---|---|
| `margin.csv.gz` | 1 job, 25 decks | `klt-sim-0b1e9f2659c7` |
| `removed.csv.gz` | 1 job, 25 decks | `klt-sim-cd91b1b3e09d` |
| `high-esr.json` | not sharded on the fleet | local, ngspice 47 |

The fleet runner is klt 0.10.0 and does not record the `ngspice_init` lines.
Raw sweeps are not committed.
