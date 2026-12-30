# Record 2026-12-30-07: settled clock windows at typical (issue #42)

`tt`, 25 °C, 1.80 V, nominal pads, section 2 crystals, `CLK_OUT` into 50 fF.
Method: [`window.py`](../../window.py). No spec row or bound changes. It takes up
the FREQ and DUTY rows that
[record 2026-12-30-05](../2026-12-30-05/README.md) (issue #16, pre-#40 netlist)
left incomplete. This is typical-corner evidence for #16, #19 and #20 for the
two netlists below. The 64-unit design introduced by #43
([record 2026-12-30-06](../2026-12-30-06/README.md)) needs its own settled
clock windows.

## Two netlists, never mixed

| Name | Netlist SHA-256 | Grades |
|---|---|---|
| Post-#40, 40 gain-current units (commit `5ffab14`) | `75112e8c7b56ef96beeb3322b4f89be14e2d1b5516bfa76a9a93ef15ec79de17` | [`grade.json`](grade.json), units `w*` |
| Pre-#40 (`1d90986`), a superseded circuit kept to answer #42's numbers | `5833a7298699c690a4d52d706f23e436402a86796a50426db2daa8fd8ecb653d` | [`grade-pre40.json`](grade-pre40.json), units `f*` |

## Verdicts, post-#40 netlist (40 gain-current units)

| Row | N | H | S |
|---|---|---|---|
| Halved-step repeat, T/400 − T/200 (ppm, limit ±10) | −1.56 to +1.74 | −1.45 to +1.43 | −1.66 to +1.70 |
| T/400 clock − independent orbit (ppm) | −0.75 to +0.92 | −0.69 to +0.69 | −1.02 to +1.06 |
| Settled frequency error (ppm of 24 MHz) | −6.63 to −1.49 | −1.96 to +2.30 | −14.94 to −9.52 |
| FREQ (±100 ppm) | **pass** | **pass** | **pass** |
| Settled duty, both steps (%) | 49.00 – 49.28 | 48.99 – 49.40 | not graded |
| DUTY (45–55 %) | **pass** | **pass** | not graded (S is FREQ only) |

## Verdicts, pre-#40 netlist

| Row | N | H | S |
|---|---|---|---|
| Repeat (ppm) | −1.43 to +1.49 | −1.49 to +1.39 | −1.58 to +1.41 |
| T/400 clock − orbit (ppm) | −0.66 to +0.67 | −0.81 to +0.68 | −0.95 to +0.73 |
| Settled frequency error (ppm) | +58.2 to +62.5 | +23.1 to +27.5 | +183.8 to +188.5 |
| FREQ | pass | pass | **fail** (the #40 defect) |
| DUTY | pass | pass | not graded |

## The windows

Each is 256 consecutive `CLK_OUT` periods at the solver's own time points, one
rise per crystal cycle, ending at the last whole period of the record.
`window-UNIT.json` holds the job, deck and waveform SHA-256, netlist hash and
window times; `periods-UNIT.csv` holds every period: its three `VDD/2`
crossings, their bounds, duty and duty bounds, differential swing and motional
RMS current.

| Unit | Netlist | Max step | Window (ms) | Swing, min – max (V p-p) | Motional current, min – max (µA rms) | Farthest from orbit (current, swing) | Duty limiting periods (min, max) | Job |
|---|---|---|---|---|---|---|---|---|
| `wn200` | post-#40 | T/200 | 1.189324 – 1.199991 | 0.99773 – 0.99777 | 610.877 – 610.897 | 0.110 %, 0.092 % | 251, 255 | `klt-sim-56ffd54a812a` |
| `wn400` | post-#40 | T/400 | 1.189295 – 1.199962 | 0.99799 – 0.99802 | 611.036 – 611.068 | 0.084 %, 0.066 % | 166, 186 | `klt-sim-56ffd54a812a` |
| `wh200` | post-#40 | T/200 | 1.989308 – 1.999976 | 0.85612 – 0.85623 | 750.055 – 750.087 | 0.022 %, 0.016 % | 1, 137 | `klt-sim-5e1754a12903` |
| `wh400` | post-#40 | T/400 | 1.989313 – 1.999980 | 0.85620 – 0.85622 | 750.092 – 750.111 | 0.017 %, 0.006 % | 247, 5 | `klt-sim-5e1754a12903` |
| `ws200` | post-#40 | T/200 | 0.989331 – 0.999999 | 1.00748 – 1.00753 | 605.406 – 605.408 | 0.065 %, 0.052 % | 223, 93 | `klt-sim-56ffd54a812a` |
| `ws400` | post-#40 | T/400 | 0.989315 – 0.999982 | 1.00775 – 1.00776 | 605.562 – 605.583 | 0.039 %, 0.028 % | 11, 254 | `klt-sim-56ffd54a812a` |
| `fn200` | pre-#40 | T/200 | 0.989330 – 0.999997 | 1.09492 – 1.09507 | 467.172 – 467.203 | 0.157 %, 0.156 % | 150, 150 | `klt-sim-ae737b725d68` |
| `fn400` | pre-#40 | T/400 | 0.989313 – 0.999980 | 1.09551 – 1.09555 | 467.402 – 467.422 | 0.107 %, 0.103 % | 219, 219 | `klt-sim-ae737b725d68` |
| `fh200` | pre-#40 | T/200 | 3.489296 – 3.499963 | 0.90959 – 0.90966 | 641.455 – 641.474 | 0.027 %, 0.020 % | 122, 134 | `klt-sim-ae737b725d68` |
| `fh400` | pre-#40 | T/400 | 3.489297 – 3.499963 | 0.90964 – 0.90966 | 641.494 – 641.506 | 0.021 %, 0.015 % | 144, 156 | `klt-sim-90ae0d321f8b` |
| `fs200` | pre-#40 | T/200 | 1.489306 – 1.499971 | 1.11346 – 1.11356 | 462.389 – 462.401 | 0.088 %, 0.102 % | 147, 124 | `klt-sim-ae737b725d68` |
| `fs400` | pre-#40 | T/400 | 1.489302 – 1.499967 | 1.11402 – 1.11403 | 462.615 – 462.618 | 0.062 %, 0.052 % | 164, 153 | `klt-sim-90ae0d321f8b` |

| Unit | Raw error (ppm) | Step shift (ppm) | Corrected (ppm) | Crossing bound (ppm) | Bracket bound (ppm) | Cubic − linear, share of bound | Duty bounds (%) |
|---|---:|---:|---:|---:|---:|---:|---|
| `wn200` | -82.934 | -78.783 | -4.151 | 0.83 | 14.4 | 0.17 | 49.106 – 49.177 |
| `wn400` | -24.251 | -20.190 | -4.061 | 0.82 | 14.4 | 0.22 | 49.055 – 49.228 |
| `wh200` | -78.754 | -78.933 | +0.180 | 0.75 | 15.5 | 0.22 | 49.067 – 49.343 |
| `wh400` | -20.031 | -20.201 | +0.170 | 0.68 | 15.5 | 0.22 | 49.140 – 49.290 |
| `ws200` | -90.984 | -78.731 | -12.254 | 0.68 | 14.6 | 0.11 | 49.111 – 49.187 |
| `ws400` | -32.415 | -20.182 | -12.233 | 1.00 | 14.2 | 0.22 | 49.068 – 49.239 |
| `fn200` | -18.490 | -78.837 | +60.352 | 0.81 | 13.8 | 0.22 | 49.067 – 49.272 |
| `fn400` | +40.210 | -20.173 | +60.384 | 0.65 | 14.3 | 0.12 | 49.109 – 49.245 |
| `fh200` | -53.526 | -78.852 | +25.327 | 0.72 | 15.0 | 0.22 | 49.142 – 49.398 |
| `fh400` | +5.069 | -20.206 | +25.276 | 0.73 | 15.1 | 0.22 | 49.203 – 49.354 |
| `fs200` | +107.414 | -78.818 | +186.246 | 0.72 | 13.9 | 0.22 | 49.076 – 49.311 |
| `fs400` | +165.947 | -20.209 | +186.160 | 0.78 | 13.6 | 0.16 | 49.157 – 49.248 |

## Remaining change

The reference is the independently solved periodic orbit (spec section 4,
"Settled values"): for the post-#40 netlist
[`orbit.json` and `orbit-s.json` of record 2026-12-30-04](../2026-12-30-04/README.md);
for pre-#40, N and H from
[record 2026-12-29-05](../2026-12-29-05/orbit.json) and S from
[`orbit-s.json` of record 2026-12-30-05](../2026-12-30-05/orbit-s.json). Every one of the 256 periods of
every window is within 0.16 % of the whole orbit interval in both swing and
current (limit 1 %). The means of the two half windows differ by at most
0.0021 %.

## Crossing bound and step correction

These are what differ from earlier records, so they are what to review.

- **Crossing bound** (`crossing_bound` in
  [`measure.py`](../../../harness/measure.py)): chord error `|y''| h²/8` with
  `y''` taken as twice the larger second difference at the two bracketing
  samples, plus solver voltage tolerance, over the least slope. It is an
  **estimate from the samples, not a proof**. A cubic interpolant of the same
  samples moves no crossing by more than 0.23 of the bound, and a known-answer
  test checks it on a clock-like edge. The rigorous bracket bound is in the
  table too: with it (about 14–16 ppm per run) the repeat would stay
  **unresolved**, as before. So the FREQ verdicts rest on the estimate.
  A first version, which also used the triples one sample further out, gave
  3.7 to 5.9 ppm on the archived pre-#40 runs; it was narrowed to the bracket
  after seeing those values.
- **Step correction.** Earlier records assumed every step was the maximum one.
  The solver takes shorter steps at edges, so the shift is now summed over the
  steps in the window (−78.8 instead of −82.2 ppm at T/200). This removes the
  steady −3 ppm difference between the two steps. The verdicts do not depend
  on it: with the old nominal correction the post-#40 repeats lie within
  −4.80 to −1.35 ppm (`repeat_with_nominal_step_correction_ppm`), still inside
  ±10 ppm.
- The settled frequency interval is the T/400 clock with its bound and the
  orbit interval together, widened on both sides by the largest repeat
  difference.

## Pre-#40 T/400 repeat of `klt-sim-7533f947896b`

[Record 2026-12-30-05](../2026-12-30-05/README.md) holds that job's summaries.
Its waveforms were not archived, and `klt sim --job-status` could not be used to
recover them, so `fh400` and `fs400` were run again. The deck SHA-256
match that job's (`87d0a876…`, `dcba18d4…`), and the raw errors, +5.069 and
+165.947 ppm, match its reported values (+5.1, +165.9). The rawfile digests
differ. `fn200`, `fn400`, `fh200`, `fs200` are re-read from the archive of
[record 2026-12-30-03](../2026-12-30-03/README.md).

## Runs

N and S records stop at 1.2 and 1.0 ms and H at 2.0 ms (post-#40 netlist); each
window is shown settled above. [`ns/`](ns/), [`h/`](h/) and
[`repeat400/`](repeat400/) hold requests, inputs, decks, reports and per-unit
records. `h/` ran on the default fleet profile with `batch.job_timeout_s` 3600
and unit timeouts of 3550 s, edited into the generated `request.json` because
the long-job slice was full; its decks are unchanged.
[`submissions.csv`](submissions.csv) lists every launch.
[`artifacts.json`](artifacts.json) names the three raw-waveform archives.

## Reproduce

```sh
r=sim/pierce/records/2026-12-30-07
(cd $r && sha256sum -c SHA256SUMS)
work=$(mktemp -d)
for name in ns-klt-sim-56ffd54a812a h-default-klt-sim-5e1754a12903 repeat400-klt-sim-90ae0d321f8b; do
    klt artifact get "$r/artifacts.json#issue42/$name.tar.gz" -o $work/$name.tar.gz
    tar -C $work -xzf $work/$name.tar.gz
done
out=$work/record
python3 sim/pierce/window.py collect ns $work/ns $out --report $work/ns/report.json
python3 sim/pierce/window.py collect h $work/h-default $out --report $work/h-default/report.json
python3 sim/pierce/window.py collect repeat400 $work/old $out --report $work/old/report.json
o=sim/pierce/records/2026-12-30-04
python3 sim/pierce/window.py grade $out grade --orbit $o/orbit.json --orbit $o/orbit-s.json \
    wn200 wn400 wh200 wh400 ws200 ws400
```

For `grade-pre40.json`, also unpack the `transients` archive of record
2026-12-30-03 (see its README) into `$work`, then:

```sh
python3 sim/pierce/window.py collect archive $work/transients $out \
    --report $work/transients/report.json --units fn200,fn400,fh200,fs200
python3 sim/pierce/window.py grade $out grade-pre40 \
    --orbit sim/pierce/records/2026-12-29-05/orbit.json --orbit sim/pierce/records/2026-12-30-05/orbit-s.json \
    fn200 fn400 fh200 fh400 fs200 fs400
```
