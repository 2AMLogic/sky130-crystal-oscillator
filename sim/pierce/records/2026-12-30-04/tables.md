| Process | T (°C) | VDD (V) | N: R_neg (Ω) | N: ratio | H: R_neg (Ω) | H: ratio |
|---|---:|---:|---:|---:|---:|---:|
| tt | 25 | 1.80 | 730 | 36.52 | 288 | 4.80 |
| ss | -40 | 1.62 | 684 | 34.21 | 274 | 4.57 |
| ss | -40 | 1.98 | 788 | 39.41 | 305 | 5.09 |
| ss | 25 | 1.62 | 694 | 34.71 | 277 | 4.62 |
| ss | 25 | 1.98 | 780 | 39.02 | 303 | 5.05 |
| ss | 125 | 1.62 | 688 | 34.41 | 275 | 4.58 |
| ss | 125 | 1.98 | 756 | 37.79 | 295 | 4.92 |
| ff | -40 | 1.62 | 668 | 33.40 | 269 | 4.48 |
| ff | -40 | 1.98 | 775 | 38.74 | 301 | 5.02 |
| ff | 25 | 1.62 | 676 | 33.79 | 271 | 4.52 |
| ff | 25 | 1.98 | 764 | 38.22 | 298 | 4.96 |
| ff | 125 | 1.62 | 663 | 33.17 | 267 | 4.44 |
| ff | 125 | 1.98 | 733 | 36.64 | 288 | 4.80 |
| sf | -40 | 1.62 | 664 | 33.20 | 268 | 4.46 |
| sf | -40 | 1.98 | 771 | 38.53 | 300 | 5.00 |
| sf | 25 | 1.62 | 676 | 33.79 | 271 | 4.52 |
| sf | 25 | 1.98 | 764 | 38.21 | 298 | 4.96 |
| sf | 125 | 1.62 | 672 | 33.60 | 269 | 4.49 |
| sf | 125 | 1.98 | 741 | 37.04 | 290 | 4.84 |
| fs | -40 | 1.62 | 688 | 34.40 | 275 | 4.59 |
| fs | -40 | 1.98 | 792 | 39.60 | 306 | 5.10 |
| fs | 25 | 1.62 | 694 | 34.70 | 277 | 4.62 |
| fs | 25 | 1.98 | 781 | 39.03 | 303 | 5.05 |
| fs | 125 | 1.62 | 682 | 34.09 | 273 | 4.55 |
| fs | 125 | 1.98 | 750 | 37.49 | 293 | 4.89 |

| Crystal | Quantity | T/200 | T/400 | Difference |
|---|---|---:|---:|---:|
| S | Frequency (Hz) | 23999705.16 | 23999705.89 | 0.030 ppm |
| S | Motional current, peak (µA) | 856.29 | 856.43 | 0.017 % |
| S | Drive power (µW) | 7.3323 | 7.3348 | 0.035 % |
| S | Supply current (µA) | 113.51 | 113.34 | 0.151 % |
| H | Frequency (Hz) | 24000003.89 | 24000004.06 | 0.007 ppm |
| H | Motional current, peak (µA) | 1060.96 | 1060.90 | 0.006 % |
| H | Drive power (µW) | 33.7693 | 33.7651 | 0.012 % |
| H | Supply current (µA) | 283.32 | 283.11 | 0.076 % |
| N | Frequency (Hz) | 23999900.36 | 23999900.61 | 0.010 ppm |
| N | Motional current, peak (µA) | 864.38 | 864.53 | 0.018 % |
| N | Drive power (µW) | 7.4716 | 7.4742 | 0.035 % |
| N | Supply current (µA) | 114.60 | 114.43 | 0.152 % |

| Crystal | Quantity | Settled interval | Verdict |
|---|---|---:|---|
| S | Frequency (Hz) | 23999705.0 to 23999706.8 | — |
| S | Frequency error (ppm) | -12.29 to -12.22 | incomplete |
| S | Motional current, peak (µA) | 856.14 to 856.73 | — |
| S | Drive power (µW) | 7.3298 to 7.3398 | — |
| S | Supply current (µA) | 113.13 to 113.56 | — |
| S | Differential swing (V p-p) | 1.0075 to 1.0080 | — |
| S | Duty, shortest cycle (%) | 48.89 to 49.40 | — |
| S | Duty, longest cycle (%) | 48.90 to 49.41 | — |
| H | Frequency (Hz) | 24000003.9 to 24000004.3 | — |
| H | Frequency error (ppm) | 0.16 to 0.18 | incomplete |
| H | Motional current, peak (µA) | 1060.82 to 1060.98 | — |
| H | Drive power (µW) | 33.7602 to 33.7701 | pass |
| H | Supply current (µA) | 282.88 to 283.33 | pass |
| H | Differential swing (V p-p) | 0.8562 to 0.8563 | — |
| H | Duty, shortest cycle (%) | 48.95 to 49.47 | pass |
| H | Duty, longest cycle (%) | 48.96 to 49.48 | pass |
| N | Frequency (Hz) | 23999900.3 to 23999900.9 | — |
| N | Frequency error (ppm) | -4.15 to -4.13 | incomplete |
| N | Motional current, peak (µA) | 864.20 to 864.86 | — |
| N | Drive power (µW) | 7.4685 to 7.4799 | pass |
| N | Supply current (µA) | 114.20 to 114.66 | pass |
| N | Differential swing (V p-p) | 0.9981 to 0.9986 | — |
| N | Duty, shortest cycle (%) | 48.87 to 49.39 | pass |
| N | Duty, longest cycle (%) | 48.89 to 49.39 | pass |

- S, orbit reached after enable: `sim/pierce/records/2026-12-30-04/tran-s200.json` arrives at it.
- H, orbit reached after enable: `sim/pierce/records/2026-12-30-04/tran-h100.json` arrives at it.
- N, orbit reached after enable: `sim/pierce/records/2026-12-30-04/tran-n200.json` arrives at it.

| Unit | Max step | 90 % swing (ms) | Settled within 1 % (ms) | Record (ms) | Tail swing (V p-p) | Tail I_m rms (µA) | START |
|---|---|---:|---:|---:|---:|---:|---|
| `h100` | T/100 | 1.457 to 1.457 | 1.663 to 1.664 | 3.50 | 0.8559 | 750.00 | pass |
| `n200` | T/200 | 0.460 to 0.461 | 0.738 to 0.749 | 1.50 | 0.9980 | 611.11 | pass |
| `n400` | T/400 | 0.460 to 0.461 | 0.735 to 0.746 | 1.50 | 0.9983 | 611.28 | pass |
| `s200` | T/200 | 0.170 to 0.170 | 0.273 to 0.276 | 1.50 | 1.0075 | 605.41 | — (FREQ only) |

| Unit | `CLK_OUT` periods / crystal cycles | Periods after settled | f raw (Hz) | f, step shift removed (Hz) | Duty, single cycles (%) | One rise per crystal cycle |
|---|---:|---:|---:|---:|---:|---|
| `h100` | 256 / 256 | 44056 | 23992716.9 | 24000612.8 | 47.11 to 50.00 | yes |
| `n200` | 256 / 256 | 18031 | 23997082.5 | 23999056.3 | 47.02 to 50.00 | yes |
| `n400` | 256 / 256 | 18104 | 23998017.2 | 23998510.7 | 47.02 to 49.09 | yes |
| `s200` | 256 / 256 | 29369 | 23997091.6 | 23999065.5 | 47.02 to 50.00 | yes |
