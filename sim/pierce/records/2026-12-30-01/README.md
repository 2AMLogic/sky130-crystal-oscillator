# Record 2026-12-30-01: no measurement, batch admission refused (issue #16)

**This record holds no simulation result.** It adds to, and does not replace,
[2026-12-29-05](../2026-12-29-05/README.md) (N and H orbit) and
[2026-12-29-02](../2026-12-29-02/README.md) (S high-ESR decay).
Netlist SHA-256
`5833a7298699c690a4d52d706f23e436402a86796a50426db2daa8fd8ecb653d`.

## What was submitted

| Request | Units |
|---|---|
| `s` | S orbit, paired step: `periodic.py decks s` (8) |
| `nh` | N and H orbit again, to grade it with traces: `periodic.py decks nh` (12) |
| `tr` | `run.py decks tran-n200,n400,nfail,hfail,s100,s200,h100,h200` (8) |
| `fr` | `run.py decks tran-fn200,fn400,fs100,fs200,fh100,fh200` (6) |
| `short` | `run.py decks tran-n200,n400,nfail,hfail,s100,s200,fn200,fn400,fs100,fs200`: `tr` and `fr` without `h100`, `h200`, `fh100`, `fh200`, in one job (10) |

## Outcome

Between about 23:35 UTC on 2026-12-29 and 02:05 UTC on 2026-12-30 every launch
was refused with `batch_no_capacity` or `batch_concurrency_cap`, each request
resubmitted with `--wait-for-capacity 600`. The job ids are in
[`submissions.csv`](submissions.csv); each was cancelled, none is queued.
The refusals named the shared `BATCH_MAX_VCPU` = 1024 budget, counted as
running instances plus launches in flight or with unconfirmed admission.
`klt sim --list-jobs` showed 400 vCPU in use just before the first
submission; that figure does not include the reservations. Nothing was run on
the worker host.

## Status against issue #16

| Item | N | H | S | Limiting check |
|---|---|---|---|---|
| Orbit, paired step | agrees (record 05) | agrees (record 05) | **incomplete** | admission |
| Real-Q trace from enable arrives at it | **incomplete** | **incomplete** | **incomplete** | admission |
| START against 2.0 ms / 10 ms | **incomplete** | **incomplete** | not graded | admission |
| FREQ and its repeat | **incomplete** | **incomplete** | **incomplete** | admission; step correction unvalidated (record 05) |
| DUTY | **incomplete** | **incomplete** | not graded | admission |
| Decay at 2 x `R_neg` (applied ESR) | **incomplete** (2473.73 ohm) | **incomplete** (674.71 ohm) | decays (973.48 ohm, record 02) | admission |
| 45-corner estimate | not updated: the estimate with its gaps is in record 05 | | | no transient run |

The open follow-up for every incomplete row is issue #16.

## New since record 05, not yet run on the fleet

`run.py` has `freq` units (`fn200` … `fs200`): the circuit and solver settings
of the matching start-up run, keeping the last 14 µs at the solver's own time
points. `periodic.py freq` reads 256 `CLK_OUT` periods from one, with the
bracketing-sample bound on each crossing. The 32 samples per period of the
start-up traces are too coarse to support a 10 ppm repeat. Both are covered by
known-answer tests only.
