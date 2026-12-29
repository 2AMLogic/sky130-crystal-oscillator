# Record 2026-12-29-05: paired-step periodic orbit of N and H (issue #16, partial)

`tt`, 25 °C, 1.80 V, nominal pads, section 2 crystals.
[Netlist](../../../../design/netlist/pierce_osc.spice) SHA-256
`5833a7298699c690a4d52d706f23e436402a86796a50426db2daa8fd8ecb653d`, the same as
records [2026-12-29-01](../2026-12-29-01/README.md) and
[2026-12-29-02](../2026-12-29-02/README.md), which this one adds to and does not
replace. Numbers: [`orbit.json`](orbit.json); tables: [`tables.md`](tables.md).

**This record does not finish issue #16.** The fleet admitted one of the jobs
it needed. S has no orbit, there are no seeded start-up transients, and N and H
have no decay run at the section 4 ESR.

## Status

| Item | N | H | S |
|---|---|---|---|
| Orbit at T/200 and T/400 | agrees | agrees | **not run** |
| Real-Q trace arrives at that orbit | **not shown**: only sampled cycles stored (below) | **not shown on this netlist** | **not run** |
| DRIVE, I-ACT, DUTY (orbit intervals) | **incomplete** | **incomplete** | not graded |
| FREQ (256 settled `CLK_OUT` periods) | **incomplete** | **incomplete** | **incomplete** |
| START, seeded from enable | **incomplete** | **incomplete** | **incomplete** |
| High-ESR decay at 2 × `R_neg` | **incomplete** | **incomplete** | decays ([record 02](../2026-12-29-02/README.md)) |

The verdicts in `orbit.json` and `tables.md` follow this table. DRIVE, I-ACT
and DUTY need a complete real-Q trace on this netlist whose whole cycles run up
to its final sample and in which each of the last 256 is within 1 % of every
value in the orbit's current and swing intervals (`orbit.json`, `reached`).
DUTY also needs `CLK_OUT` over those cycles to rise once per cycle with each
duty inside 45 to 55 %. N's [`tran-n200`](../2026-12-29-01/tran-n200.json) keeps sampled
cycles and no extremes of the individual ones, so it cannot show that, and H has
no trace. All these rows are therefore `incomplete`. The orbit intervals
themselves are unaffected. FREQ is `incomplete` from any orbit. The verdicts
were recomputed from the stored orbit values with `periodic.intervals()`.

## Paired step (section 4 "Halved step")

| Crystal | Frequency, T/200 to T/400 | Current | Drive | Supply current |
|---|---:|---:|---:|---:|
| N | 0.015 ppm | 0.039 % | 0.079 % | 0.208 % |
| H | 0.008 ppm | 0.005 % | 0.010 % | 0.081 % |

Both are inside 10 ppm and 5 %. Both values of each quantity are in `tables.md`.
S is missing: none of its units ran.

## What the intervals rest on

The method is in [`harness/orbit.py`](../../../harness/orbit.py). Each
half-width is the whole T/200 to T/400 difference, plus the curvature of the
current fit, plus what still changed between the last two 512-period windows.
The neglected harmonics of the branch current are at most 1.1e-5 of the
fundamental; that fraction is added to the frequency (through the reactance),
current, supply and swing terms. The duty half-width has a further 1/400 of a
period for edge location. At both steps `R_port` falls with current
(`dR/dI` about −2.8e5 Ω/A for N, −6.9e5 Ω/A for H), so the root found is
amplitude-stable. Roots outside the sampled currents are not excluded.

`settling()` is not used as bound evidence: on the section 5 slow trace it
reports less than 1/1000 of what is left (`sim/tests/test_orbit.py`).

### N: the trace from enable (indicative, not graded)

Two committed real-Q runs on this netlist start at the disabled operating point
and raise `EN` at t = 0. Neither has the 0.5 nA seed. The seed sets when the
oscillation arrives, not which orbit it arrives at, but that is an argument,
not a run.

| At about 1 ms, T/200 | Transient | Orbit interval |
|---|---:|---:|
| Motional current RMS (µA) | 467.15 ([`clk-1`](../2026-12-29-01/clk-1.json)) | 467.48 to 467.90 |
| Differential swing (V p-p) | 1.0949 ([`tran-n200`](../2026-12-29-01/tran-n200.json)) | 1.0956 to 1.0966 |
| Duty, single cycles (%) | 49.10 to 49.24 ([`clk-1`](../2026-12-29-01/clk-1.json)) | 48.92 to 49.44 |

Current and swing are within 0.15 % below the orbit and still rising. The duty
range is read over the last 50 µs, where every crystal cycle gives one clock
cycle. The orbit's duty is 48.9 to 49.4 %, inside 45 to 55 %, and is not graded.

### H: missing

The only H transients are from
[record 2026-12-28-01](../2026-12-28-01/README.md), on an earlier netlist. They
are not used here, so H is incomplete even though its orbit pair agrees.

## FREQ: an open problem besides capacity

The orbit puts N at +60.4 ppm from `f_L` and H at +25.3 ppm. Its frequency is
solved from the port reactance; the forced clock runs at the source frequency,
so it is not an independent count of `CLK_OUT` periods. The committed
[`tran-n200`](../2026-12-29-01/tran-n200.json) reads 23 999 962.8 Hz (−1.6 ppm)
from an unsettled window. Removing the theoretical trapezoidal shift at T/200
(−82 ppm) gives about +81 ppm, 20 ppm away from the orbit. That is more than
the 10 ppm a pair must agree within. `periodic.py`'s
`f_step_corrected_hz` uses the same theoretical shift, so it should not be
taken as qualified until seeded transients at two steps show how large the
real shift is.

## Runs and fleet time

`orbit.json` comes from job `klt-sim-5c3730801d36` (12 units, one
`m6i.4xlarge` Spot instance, 12 workers, ngspice 47, 249 s job time). It was
submitted at about 17:10 UTC and started at about 18:01 UTC.

| Unit wall time (s) | T/200 | T/400 |
|---|---|---|
| N, three currents | 159, 142, 166 | 234, 169, 169 |
| H, three currents | 167, 103, 160 | 166, 231, 208 |

Mean 173 s per unit, 2073 unit-seconds in all.

Every other request was refused (`batch_no_capacity`,
`batch_concurrency_cap`) from about 17:10 to 19:35 UTC on 2026-12-29, with the
S grid and the transients resubmitted in several groupings. The negative
resistance sweep was cancelled on purpose: records 01 and 02 already hold it.
Nothing was run on the worker host.

## 45-corner plan: an estimate with a gap

Orbit units are measured; transient units on the fleet are not.

- **Orbit.** Per corner: a current scan for three crystals (about 12 units at
  T/200) and paired steps (20 units, the `nh` and `s` grids). 45 corners give
  1440 units, about 69 unit-hours at 173 s, or 4.3 job-hours at 16 units per
  job. S timing is assumed equal to N and H.
- **Start-up and high-ESR transients.** Per corner about 6.9 ms of simulated
  time at T/200 (N 1.0, H 3.5, S 1.5, three controls of 0.3). The only rates
  available are from single local units, 0.38 s/µs (record 02) to 1.2 s/µs
  (a probe on a loaded host). That is 33 to 104 unit-hours over 45 corners. No
  single unit exceeds about 70 minutes, inside the 7000 s unit limit.
- **Total** about 100 to 170 unit-hours, 6 to 11 job-hours. With four jobs at
  once that is 2 to 3 hours of running. The shortfall seen here is admission,
  not run time: one admission in about 2.4 hours. A campaign should use few,
  large requests and be able to resume.

Halved-step repeats at the worst corner, halved-step transients and the standby
and mismatch runs (#19, #20) are not in these figures.

## Reproduce

This record was collected before `periodic.py` wrote `inputs.json` with the
decks. Decks regenerated from the netlist above have the same 12 hashes as
`orbit.json`'s `provenance`. A new run grades N only with a trace collected by
the current `run.py`, which keeps the last cycles' extremes.

```sh
python3 sim/pierce/periodic.py decks nh /tmp/nh
klt sim /tmp/nh/request.json -o /tmp/nh/out --wait-for-capacity 600 --report-out /tmp/nh/report.json
python3 sim/pierce/periodic.py collect nh /tmp/nh sim/pierce/records/<id> --report /tmp/nh/report.json \
    --trace sim/pierce/records/<id>/tran-n200.json
python3 sim/pierce/tables.py sim/pierce/records/<id>
```
