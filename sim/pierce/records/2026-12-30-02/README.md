# Record 2026-12-30-02 — Run 1 seeded high-ESR transients

**All ten seeded high-ESR cases are `fail`, the required result:** the motional
current decays and the clock gives no edge in the last quarter. No case
sustains. This record supersedes the high-ESR state of records
[2026-12-29-03](../2026-12-29-03/README.md) (two unseeded probes) and
[2026-12-29-04](../2026-12-29-04/README.md) (0 of 10 seeded). It does not
change their AC results or any spec bound, and it does not show MARGIN or
CRYSTAL as met. The 739 H / 8 pF MARGIN misses of record -03 stand.

## Inputs and jobs

- Conditions come from `margin.csv.gz` of record -03
  (SHA-256 `3cd649a115e6a749f9c71afea3aa848ea8f469a039e591f8d08a4a0285844e46`).
- Netlist SHA-256 `5833a7298699c690a4d52d706f23e436402a86796a50426db2daa8fd8ecb653d`,
  the one record -03 names.
- Each deck starts from the disabled operating point, raises EN, seeds 0.5 nA
  in the motional inductor, and uses `R_m` = twice that condition's `R_neg`.
- Batch jobs `klt-sim-f3ba5bbc89c1` (the ten decks, 0.4 ms) and
  `klt-sim-92855f5cad35` (`H_slowest`, 1 ms), ngspice 47 on Spot.
- Deck hashes and provenance are in [`high-esr.json`](high-esr.json) and
  [`high-esr-window.json`](high-esr-window.json).

## Conditions run in time

The AC sweep grades all 33,750 conditions; only these were run in time. For
each of N and H they are: nominal; the largest `R_neg` (most gain to sustain
with); the least margin; the slowest small-signal growth; the least margin at
16 and at 32 MHz; and nominal again at half the step. One run serves several
reasons, giving five per crystal.

| Case | Reason | MHz | Rated `C_L` pF | Process / R / C | °C | V | Pads pF |
|---|---|---:|---:|---|---:|---:|---|
| N_nominal | nominal | 24 | 10 | tt / nom / nom | 25 | 1.8 | 2, 2 |
| N_maxrneg | maxrneg | 16 | 10 | ss / low / low | -40 | 1.98 | 1, 3 |
| N_leastmargin | leastmargin, least32 | 32 | 12 | sf / high / high | -40 | 1.62 | 3, 3 |
| N_slowest | slowest, least16 | 16 | 12 | ff / high / high | 125 | 1.62 | 3, 3 |
| N_nominal_half | halved step | 24 | 10 | tt / nom / nom | 25 | 1.8 | 2, 2 |
| H_nominal | nominal | 24 | 12 | tt / nom / nom | 25 | 1.8 | 2, 2 |
| H_maxrneg | maxrneg | 16 | 12 | ss / high / high | -40 | 1.98 | 3, 3 |
| H_leastmargin | leastmargin, least32 | 32 | 8 | fs / low / low | -40 | 1.98 | 1, 1 |
| H_slowest | slowest, least16 | 16 | 8 | fs / low / low | -40 | 1.98 | 1, 1 |
| H_nominal_half | halved step | 24 | 12 | tt / nom / nom | 25 | 1.8 | 2, 2 |

## Results

Peaks are of the motional current in the first and last eighth of the window.
`fail` needs falling peaks over the second half, a last peak under 0.1 of the
largest, and no clock edge in the last quarter.

| Case | Window ms | Max step | `R_m` Ω | Peak nA, first → last | last / largest | last / second | Edges, last quarter | Verdict |
|---|---:|---|---:|---:|---:|---:|---:|---|
| N_nominal | 0.4 | T/200 | 2473.7 | 42.9 → 1.09e-06 | 2.5e-08 | 6.7e-07 | 0 | `fail` |
| N_maxrneg | 0.4 | T/200 | 4646.0 | 58.6 → 4.52e-05 | 7.7e-07 | 6.4e-06 | 0 | `fail` |
| N_leastmargin | 0.4 | T/200 | 801.8 | 27.9 → 0.00033 | 1.2e-05 | 0.00026 | 0 | `fail` |
| N_slowest | 0.4 | T/200 | 2855.8 | 38.1 → 0.00426 | 0.00011 | 0.00064 | 0 | `fail` |
| N_nominal_half | 0.4 | T/400 | 2473.7 | 42.9 → 9.46e-07 | 2.2e-08 | 5.9e-07 | 0 | `fail` |
| H_nominal | 0.4 | T/200 | 674.7 | 30.3 → 0.0702 | 0.0023 | 0.02 | 0 | `fail` |
| H_maxrneg | 0.4 | T/200 | 1073.3 | 25.7 → 0.498 | 0.019 | 0.063 | 0 | `fail` |
| H_leastmargin | 0.4 | T/200 | 286.1 | 37.9 → 0.101 | 0.0027 | 0.052 | 0 | `fail` |
| H_slowest | 0.4 | T/200 | 335.9 | 42.6 → 1.54 | 0.036 | 0.42 | 0 | `fail` |
| H_nominal_half | 0.4 | T/400 | 674.7 | 30.3 → 0.0702 | 0.0023 | 0.02 | 0 | `fail` |
| H_slowest (long) | 1 | T/200 | 335.9 | 42.6 → 0.339 | 0.0079 | 0.12 | 0 | `fail` |

The clock edges each run does have are all in the first 6 µs, at enable.

## `H_slowest` and the longer window

At 0.4 ms `H_slowest` meets the 0.1 threshold only because the largest peak is
the enable transient in the first eighth. From the second eighth to the last it
falls to 0.42. A linear estimate made before the run (issue #18) predicted this
slow decay, so the same deck was also run for 1 ms, submitted before the 0.4 ms
result was known. The threshold is the same, applied over eighths of 1 ms. It
is `fail` there too: 0.0079 of the largest peak, and 0.115 of the second
eighth's, falling in every eighth after the first at about 2.9e3 /s.

## Halved step

Change in each eighth's motional peak from T/200 to T/400, percent:

| Crystal | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| N | +0.02 | -0.32 | -0.36 | -0.00 | -0.09 | -0.09 | -1.70 | -12.93 |
| H | -0.03 | +0.07 | +0.14 | +0.09 | +0.04 | +0.07 | +0.07 | +0.04 |

Verdicts and clock edge counts agree. The large N difference in the eighth
eighth is at about 1e-15 A, some 2e-8 of the first peak.

## Grading correction: the last exported interval

The collector first graded `N_leastmargin` and `H_leastmargin` (both 32 MHz)
`incomplete`, "gap in exported waveform". Both had all 409,601 samples of
0.4 ms at 32 per period. One interval, the last but one point to the stop time,
was 9.765664e-10 s against a step of 9.765625e-10 s (4 ppm): ngspice's summed
time grid drifts, and its last point is put on the stop time. The collector
allowed 1 ppm. It now allows 100 ppm; a missing sample makes an interval 100 %
long, so it is still rejected. The decay and clock tests are unchanged, and all
grades here come from the corrected collector on the unchanged waveforms.

## Waveform hashes

The raw waveforms are not committed. SHA-256 of each `out.raw` in the job
reports:

| Case | SHA-256 |
|---|---|
| N_nominal | `b324d8c90d254474e27102761458d1fd41143f9f86b2ea2d9041b956ea24a878` |
| N_maxrneg | `60ac9d7cc01c460214e0778918fb07c62b56f499c922c5fdaa6003fb2ce85791` |
| N_leastmargin | `20fdaac148717e65a4bed2b5f8f0d033519741a1c73c825d69be40b076891342` |
| N_slowest | `d7a7a3b7c06d27593a3cefa3a868e9ddf6a40fed894b62ee1556d00a98dd7523` |
| N_nominal_half | `137e88d366c45bfa5ca807a7e7f128249f5c70157db3b909a72914cc37525373` |
| H_nominal | `3047fd43578d48c8c0ba2a18c3b5a85a8f8ebb6e52d8f2db9a9e45246e9998b4` |
| H_maxrneg | `0243008f3b38e7d3d3ed25676347f584b06933ed121e55bab674163d7e082ad2` |
| H_leastmargin | `ac2999a7cd2201f89abab38ae878c9fea0bbb51a34b41e68e6677760cb56d0e5` |
| H_slowest | `76b5bf015ac723a69b87b3cc33b818f0d52399bd50e8b01de9fd51856ef0f523` |
| H_nominal_half | `6e449401417e1c2d2e99083535d4c52eaa3d9ae95af6667ddafc202e07fbb371` |
| H_slowest (long) | `6427413e92327f2b964f46e89cec09e8a34fd4c464968aac40b95dedbeb63608` |
