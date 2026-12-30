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

**FREQ is incomplete for every crystal on both netlists**: with a justified
crossing bound the halved-step repeat is not resolved to ±10 ppm. DUTY passes
for N and H on both.

## Verdicts, post-#40 netlist (40 gain-current units)

| Row | N | H | S |
|---|---|---|---|
| Halved-step repeat, T/400 − T/200 (ppm, limit ±10) | −28.70 to +28.89 | −31.04 to +31.02 | −28.81 to +28.85 |
| T/400 clock − independent orbit (ppm) | −14.34 to +14.50 | −15.55 to +15.55 | −14.27 to +14.31 |
| FREQ (±100 ppm) | **incomplete** | **incomplete** | **incomplete** |
| Duty, both steps, with step-pair widening (%) | 48.38 – 49.88 | 48.32 – 50.08 | not graded |
| DUTY (45–55 %) | **pass** | **pass** | not graded (S is FREQ only) |

## Verdicts, pre-#40 netlist

| Row | N | H | S |
|---|---|---|---|
| Repeat (ppm) | −28.11 to +28.17 | −30.19 to +30.08 | −27.57 to +27.39 |
| T/400 clock − orbit (ppm) | −14.30 to +14.31 | −15.18 to +15.05 | −13.74 to +13.53 |
| FREQ | incomplete | incomplete | incomplete |
| DUTY | pass | pass | not graded |

The step-corrected T/400 clocks of this netlist are +60.38 (N), +25.28 (H) and
+186.16 ppm (S). The S value is the offset that #40 addresses, but without a
resolved repeat this record does not grade it.

`grade*.json` also lists `settled_frequency_error_ppm`, the T/400 clock and
orbit together widened by the unresolved repeat. It is not a verdict.

## The windows

Each is 256 consecutive `CLK_OUT` periods at the solver's own time points, one
rise per crystal cycle, ending at the last whole period of the record.
`window-UNIT.json` holds the job, deck and waveform SHA-256, netlist hash and
window times; `periods-UNIT.csv` holds every period: its three `VDD/2`
crossings, their bounds, duty and duty bounds, differential swing and motional
RMS current.

| Unit | Netlist | Max step | Window (ms) | Swing, min – max (V p-p) | Motional current, min – max (µA rms) | Farthest from orbit (current, swing) | Duty limiting periods (min, max) | Job |
|---|---|---|---|---|---|---|---|---|
| `wn200` | post-#40 | T/200 | 1.189324 – 1.199991 | 0.99773 – 0.99777 | 610.877 – 610.897 | 0.110 %, 0.092 % | 255, 255 | `klt-sim-56ffd54a812a` |
| `wn400` | post-#40 | T/400 | 1.189295 – 1.199962 | 0.99799 – 0.99802 | 611.036 – 611.068 | 0.084 %, 0.066 % | 1, 167 | `klt-sim-56ffd54a812a` |
| `wh200` | post-#40 | T/200 | 1.989308 – 1.999976 | 0.85612 – 0.85623 | 750.055 – 750.087 | 0.022 %, 0.016 % | 219, 142 | `klt-sim-5e1754a12903` |
| `wh400` | post-#40 | T/400 | 1.989313 – 1.999980 | 0.85620 – 0.85622 | 750.092 – 750.111 | 0.017 %, 0.006 % | 248, 4 | `klt-sim-5e1754a12903` |
| `ws200` | post-#40 | T/200 | 0.989331 – 0.999999 | 1.00748 – 1.00753 | 605.406 – 605.408 | 0.065 %, 0.052 % | 219, 203 | `klt-sim-56ffd54a812a` |
| `ws400` | post-#40 | T/400 | 0.989315 – 0.999982 | 1.00775 – 1.00776 | 605.562 – 605.583 | 0.039 %, 0.028 % | 11, 254 | `klt-sim-56ffd54a812a` |
| `fn200` | pre-#40 | T/200 | 0.989330 – 0.999997 | 1.09492 – 1.09507 | 467.172 – 467.203 | 0.157 %, 0.156 % | 220, 220 | `klt-sim-ae737b725d68` |
| `fn400` | pre-#40 | T/400 | 0.989313 – 0.999980 | 1.09551 – 1.09555 | 467.402 – 467.422 | 0.107 %, 0.103 % | 0, 219 | `klt-sim-ae737b725d68` |
| `fh200` | pre-#40 | T/200 | 3.489296 – 3.499963 | 0.90959 – 0.90966 | 641.455 – 641.474 | 0.027 %, 0.020 % | 227, 204 | `klt-sim-ae737b725d68` |
| `fh400` | pre-#40 | T/400 | 3.489297 – 3.499963 | 0.90964 – 0.90966 | 641.494 – 641.506 | 0.021 %, 0.015 % | 237, 237 | `klt-sim-90ae0d321f8b` |
| `fs200` | pre-#40 | T/200 | 1.489306 – 1.499971 | 1.11346 – 1.11356 | 462.389 – 462.401 | 0.088 %, 0.102 % | 147, 124 | `klt-sim-ae737b725d68` |
| `fs400` | pre-#40 | T/400 | 1.489302 – 1.499967 | 1.11402 – 1.11403 | 462.615 – 462.618 | 0.062 %, 0.052 % | 113, 57 | `klt-sim-90ae0d321f8b` |

| Unit | Raw error (ppm) | Step shift (ppm) | Corrected (ppm) | Crossing bound (ppm) | Duty bounds (%) |
|---|---:|---:|---:|---:|---|
| `wn200` | -82.934 | -78.783 | -4.151 | 14.39 | 48.591 – 49.696 |
| `wn400` | -24.251 | -20.190 | -4.061 | 14.40 | 48.490 – 49.786 |
| `wh200` | -78.754 | -78.933 | +0.180 | 15.49 | 48.446 – 49.969 |
| `wh400` | -20.031 | -20.201 | +0.170 | 15.54 | 48.570 – 49.858 |
| `ws200` | -90.984 | -78.731 | -12.254 | 14.57 | 48.583 – 49.720 |
| `ws400` | -32.415 | -20.182 | -12.233 | 14.25 | 48.507 – 49.802 |
| `fn200` | -18.490 | -78.837 | +60.352 | 13.85 | 48.532 – 49.817 |
| `fn400` | +40.210 | -20.173 | +60.384 | 14.29 | 48.587 – 49.771 |
| `fh200` | -53.526 | -78.852 | +25.327 | 15.04 | 48.563 – 49.982 |
| `fh400` | +5.069 | -20.206 | +25.276 | 15.09 | 48.630 – 49.919 |
| `fs200` | +107.414 | -78.818 | +186.246 | 13.90 | 48.550 – 49.841 |
| `fs400` | +165.947 | -20.209 | +186.160 | 13.57 | 48.624 – 49.786 |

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

- **Crossing bound** (`crossing_bound` in
  [`measure.py`](../../../harness/measure.py)): the width of the solver step
  that brackets the crossing. It assumes only that the edge is monotonic inside
  that step. It is about 14–16 ppm of a 256-period window, which is why the
  repeat is unresolved. A tighter bound estimated from the curvature of
  neighbouring samples was tried and withdrawn: the second differences can
  vanish while the edge curves between samples (known-answer test
  `test_bounds_an_edge_that_curves_only_between_samples`), so it is not a bound.
- **DUTY** is graded on the envelope of all periods, widened by the step-pair
  difference. A period whose own interval lies wholly outside 45–55 % fails the
  row and is listed in `duty_failing_periods`; there is none here.
- **Step correction.** Earlier records assumed every step was the maximum one.
  The solver takes shorter steps at edges, so the shift is now summed over the
  steps in the window (−78.8 instead of −82.2 ppm at T/200). This removes the
  steady −3 ppm difference between the two steps. No verdict depends on it
  (`repeat_with_nominal_step_correction_ppm` is unresolved too).

## Pre-#40 T/400 repeat of `klt-sim-7533f947896b`

[Record 2026-12-30-05](../2026-12-30-05/README.md) holds that job's summaries.
Its waveforms were not archived, and `klt sim --job-status` could not be used to
recover them, so `fh400` and `fs400` were run again. The deck SHA-256
match that job's (`87d0a876…`, `dcba18d4…`), and the raw errors, +5.069 and
+165.947 ppm, match its reported values (+5.1, +165.9). The rawfile digests
differ. `fn200`, `fn400`, `fh200`, `fs200` are re-read from the archive of
[record 2026-12-30-03](../2026-12-30-03/README.md).

## Runs

`window.py collect` refuses a unit whose `out.raw` SHA-256 differs from the
simulator report's `output_sha256`.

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
