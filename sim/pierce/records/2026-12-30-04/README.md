# Record 2026-12-30-04: 8 pF of on-chip load per pin (issue #40)

New netlist [`design/netlist/pierce_osc.spice`](../../../../design/netlist/pierce_osc.spice),
SHA-256 `75112e8c7b56ef96beeb3322b4f89be14e2d1b5516bfa76a9a93ef15ec79de17`.
sky130A at open_pdks `f6eeac7`, ngspice 47. No layout, no mismatch.

## Why earlier results are superseded

`XC1` and `XC2` were written `w=22.2 l=22.2 mf=8`. In the pinned
`sky130_fd_pr__cap_mim_m3_1` model `mf` enters only the mismatch term, so each
pin had **1 pF** of on-chip load, not 8 pF
([`test_load_capacitance.py`](../../../tests/test_load_capacitance.py) measures
both). They are now `mf=8 m=8`.

Every circuit result on netlist SHA-256
`5833a7298699c690a4d52d706f23e436402a86796a50426db2daa8fd8ecb653d` is therefore
a result for a different circuit: records
[2026-12-29-01](../2026-12-29-01/README.md) to
[-05](../2026-12-29-05/README.md), and
[2026-12-30-02](../2026-12-30-02/README.md) and
[-03](../2026-12-30-03/README.md). That covers MARGIN, START, DRIVE, DUTY,
current, `R_neg`, high-ESR and orbit figures. The earlier netlist of
[2026-12-28-01](../2026-12-28-01/README.md) had the same `mf=8` cards. Those
records are kept unchanged.

## Results at tt, 25 °C, 1.80 V, nominal pads

Orbits at T/200 and T/400 ([`orbit.json`](orbit.json),
[`orbit-s.json`](orbit-s.json)):

| Crystal | Offset from marked 24 MHz (ppm) | Limit (ppm) | T/200 to T/400 (ppm) | Small-signal root offset (ppm) |
|---|---:|---:|---:|---:|
| N | -4.15 to -4.13 | ±100 | 0.010 | +46 |
| H | +0.16 to +0.18 | ±100 | 0.007 | +32 |
| S | -12.29 to -12.22 | ±100 | 0.030 | +265 |

All three are inside ±100 ppm and inside the 10 ppm pair limit, so no further
design change and no spec decision record is needed for this. These are orbit
frequencies, solved from the port reactance. They are **not** the FREQ verdict,
which counts `CLK_OUT` periods and belongs to issues #16 and #19.

| Crystal | Current peak (µA) | Drive (µW) | Supply current (µA) | Swing (V p-p) | Duty (%) |
|---|---:|---:|---:|---:|---:|
| N | 864.2 to 864.9 | 7.47 to 7.48 | 114.2 to 114.7 | 0.998 to 0.999 | 48.9 to 49.4 |
| H | 1060.8 to 1061.0 | 33.76 to 33.77 | 282.9 to 283.3 | 0.856 | 48.9 to 49.5 |

### Real-Q transients from enable

Each starts at the disabled operating point, raises EN and seeds 0.5 nA
(`tran-*.json`, `start-*.json`). The last 256 cycles of `n200`, `h100` and
`s200` are within 1 % of the orbit's current and swing, so each orbit is the one
reached (`reached` in `orbit*.json`).

| Unit | Max step | 90 % swing (ms) | Settled within 1 % (ms) | Record (ms) | Tail I_m rms (µA) |
|---|---|---:|---:|---:|---:|
| `n200` | T/200 | 0.460 to 0.461 | 0.738 to 0.749 | 1.5 | 611.11 |
| `n400` | T/400 | 0.460 to 0.461 | 0.735 to 0.746 | 1.5 | 611.28 |
| `h100` | T/100 | 1.457 | 1.663 to 1.664 | 3.5 | 750.00 |
| `s200` | T/200 | 0.170 | 0.273 to 0.276 | 1.5 | 605.41 |

With that, `orbit.json` grades DRIVE (≤ 100 µW), I-ACT (N ≤ 600 µA,
H ≤ 1.2 mA) and DUTY (45 to 55 %) **pass** for N and H, and `start-*.json`
grades START pass for both. **This is the typical corner only.** `h200` was not
run, so H's start-up time has no halved-step comparison (`h200` took longer
than the default profile's job limit on an earlier run).

N and H were previously run for 1.0 and 3.5 ms. `run.py` now runs N for 1.5 ms,
because N starts more slowly with the load in place.

The `clock_tail` frequencies in `start-*.json` come from waveforms exported at
32 points per period. They scatter by tens of ppm between steps and are not
frequency evidence.

## Spec run 1: MARGIN

[`summary.json`](summary.json), [`margin.csv.gz`](margin.csv.gz),
[`removed.csv.gz`](removed.csv.gz),
[`passive-below-typical.csv.gz`](passive-below-typical.csv.gz).

| Item | Result |
|---|---|
| MARGIN, AC part (`R_neg` / 60 Ω ≥ 3.0) | **miss**: 795 of 33,750 conditions below 3.0; 0 incomplete |
| Sustaining gain removed | fails, as required: 33,750 of 33,750 miss |
| High-ESR crystal (`R_m` = 2 `R_neg`) | all 10 cases decay with no clock ([`high-esr.json`](high-esr.json)) |

| Crystal | `R_neg` / 60 Ω | Below 3.0 |
|---|---:|---:|
| N | 3.66 to 37.72 | 0 |
| H | 2.20 to 9.57 | 795 |

The misses moved. They were all at H with rated `C_L` = 8 pF; with the load in
place they are all at H, high frequency and heavy load:

| H, f (MHz) / rated `C_L` | Least margin | Conditions below 3.0 |
|---|---:|---:|
| 28 / 12 pF | 2.83 | 27 |
| 32 / 10 pF | 2.67 | 107 |
| 32 / 12 pF | 2.20 | 661 |

Every other H group, including 24 MHz / 12 pF (3.75), is at or above 3.0.
MARGIN stays unmet and this record changes no bound.

At tt, 25 °C, 1.80 V, nominal pads and 24 MHz ([`neg.json`](neg.json), 25
points for N and H), `R_neg` is 730.5 Ω (N), 288.1 Ω (H) and 568.6 Ω (S).
`run.py`'s high-ESR controls use twice these values. `nfail`, `hfail` and
`sfail` ([`tran-nfail.json`](tran-nfail.json) and siblings) show no sustained
oscillation.

## Not covered

- Run 2 (PVT large-signal, standby) and run 3 (mismatch): #19, #20.
- The `CLK_OUT` campaign (`run.py decks clk-*`) was not repeated. It keeps the
  end of a 1 ms start-up, and N now grows about 1.7 times more slowly, so #19
  should check that 1 ms is still long enough.
- `op` (headroom and disabled state) was not repeated. The capacitors carry no
  DC current.

## Runs

| Data | Job |
|---|---|
| `neg.json` | `klt-sim-3f316b0f046a` |
| `margin.csv.gz` | `klt-sim-97738c8e862f` |
| `removed.csv.gz` | `klt-sim-d197e7508f09` |
| `high-esr.json` | `klt-sim-07eae590505f` |
| `tran-*fail.json` | `klt-sim-25e0f5fffd16` |
| `orbit.json` | `klt-sim-a37e07282ffd` |
| `orbit-s.json` | `klt-sim-87ba47a6d71f` |
| Amplitude scan that placed the orbit grids (not stored) | `klt-sim-3fc5b0a5c066` |
| Real-Q transients | `klt-sim-801c536b74d8` |

All ran on the batch fleet. The first transient job, `klt-sim-8bd5238fe50b`,
lost its Spot instance and gave no results. The long-job (`simlong`) slice was
then full, so the reruns used the default profile: for `request.json` files
generated by `periodic.py`, `margin.py esr-decks` and `run.py`, `batch` was
set to `{"job_timeout_s": 3500}` and unit timeouts were capped at 3400 s. Decks
are unchanged.
