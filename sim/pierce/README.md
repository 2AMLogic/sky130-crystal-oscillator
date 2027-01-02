# pierce

Campaigns for candidate v1 ([`design/netlist/pierce_osc.spice`](../../design/netlist/pierce_osc.spice)).
Results are in [`records/`](records/) (append-only).
The [run 2 follow-up](records/2026-12-31-04/README.md) gives the PVT and
passive coverage, settled-orbit measurements and bounded clock repeats.

```sh
python3 sim/pierce/run.py decks op  /tmp/op          # headroom, EN-low current
python3 sim/pierce/run.py decks neg /tmp/neg         # N and H at 25 points, S at typical
python3 sim/pierce/run.py decks neg-s /tmp/neg-s     # S at typical only
python3 sim/pierce/run.py decks clk-1 /tmp/clk-1     # CLK_OUT, points 1-13 (clk-2, clk-half)
python3 sim/pierce/run.py decks op /tmp/opbase --netlist OLD.spice   # baseline for comparison
python3 sim/pierce/run.py decks tran-n200,n400,nfail,hfail,sfail,s100,s200,noff,hoff /tmp/short
python3 sim/pierce/run.py decks tran-h100 /tmp/h100
python3 sim/pierce/run.py decks tran-h200 /tmp/h200
python3 sim/pierce/periodic.py decks nh /tmp/nh      # paired steps for N and H
python3 sim/pierce/periodic.py decks s /tmp/s        # paired steps for S

klt sim /tmp/nh/request.json -o /tmp/nh/out --wait-for-capacity 600 --report-out /tmp/nh/report.json
python3 sim/pierce/periodic.py collect nh /tmp/nh sim/pierce/records/<id> --report /tmp/nh/report.json \
    --trace TRACE.json   # once per crystal: a real-Q tran-*.json or start-*.json
klt sim /tmp/h100/request.json -o /tmp/h100/out --wait-for-capacity 600 --report-out /tmp/h100/report.json
python3 sim/pierce/periodic.py start h100 /tmp/h100 sim/pierce/records/<id> --report /tmp/h100/report.json   # needs orbit.json
python3 sim/pierce/run.py collect tran-h100 /tmp/h100 sim/pierce/records/<id> --report /tmp/h100/report.json
```

## Method

Settled frequency, amplitude, drive, supply current and duty come from a
periodic orbit solved independently of start-up
([`periodic.py`](periodic.py), [`harness/orbit.py`](../harness/orbit.py)):
the series branch is replaced by a sinusoidal current whose amplitude and
frequency are solved for. Real-Q transients from enable, with the 0.5 nA seed,
give the start-up times and show that the orbit is the one reached; without
such a trace `collect` grades DRIVE, I-ACT and DUTY `incomplete`. The trace
must cover its whole record, and each of its last 256 cycles must be within
1 % of the orbit's current and swing. Their
frequency is not used: trapezoidal integration moves it by about
`-(2*pi*step/period)^2/12`, -82 ppm at T/200.

The FREQ and DUTY transients run from enable and save solver points at the end.
The example below collects the first set of clock runs. Units `fh400` and
`fs400` supply the T/400 repeats for H and S.

```sh
python3 sim/pierce/run.py decks tran-fn200,fn400,fs100,fs200,fh100,fh200 /tmp/freq
klt sim /tmp/freq/request.json -o /tmp/freq/out --wait-for-capacity 600 --report-out /tmp/freq/report.json
python3 sim/pierce/periodic.py freq fn200 /tmp/freq sim/pierce/records/<id> --report /tmp/freq/report.json   # once per unit
```

`window_s` spans the last 256 whole clock periods. Frequency, duty, midpoint
levels and voltage extrema all use this interval. The collector also records
the range of per-period RMS motional current and differential swing in
`window_amplitude`, measured between the same rising edges. Each bounding clock
rise belongs to the crystal cycle starting at or before it. `one_per_cycle` checks
that successive clock rises occupy successive crystal cycles, including the
partial cycles at the ends. `window_one_per_cycle` checks every whole crystal
cycle in the longer `saved_window_s` interval. A complete reading requires both
the clock and the motional current to have crossed in each direction within one
observed period plus one maximum solver step of the final sample.

`decks` needs the PDK; the requests run on the batch fleet. `collect` takes one
transient at a time (`collect tran-n200 /tmp/short …`). `decks` writes
`inputs.json`; keep it with the decks and the job report, because every
`collect` and `start` takes the netlist digest from it and checks the deck
hashes. A single unit run with
`--backend local` needs `PDK_ROOT` set, because the decks name the models
through it.

The `scan` orbit grid locates the amplitude brackets at T/200. The `nh` and
`s` grids run T/200 and T/400 around those amplitudes on the 8 pF netlist and
collect into `orbit.json` and `orbit-s.json`, respectively.

`qualify.py RECORD_DIR` regenerates the method qualification for the archived
1 pF campaign. Each clock step needs arrival evidence for its counted window.
FREQ also requires agreement of the bounded corrected repeat and an independent
comparison to the orbit. [Record 2026-12-30-05](records/2026-12-30-05/README.md)

Each pin carries the netlist's 8 pF MIM plus, outside the netlist, the board
capacitor (9 pF for N, 13 pF for H, 5 pF for S), a 2 pF pad with ESD and
0.5 pF stray. See the [target specification](../../spec/target-spec.md).

## Settled clock windows (`window.py`)

FREQ and DUTY at typical, with per-period swing and current over the same 256
clock periods, a crossing bound, and a step correction summed over the steps
the solver took. Method: the docstrings of [`window.py`](window.py) and
`crossing_bound` in [`harness/measure.py`](../harness/measure.py).

[Record 2026-12-30-07](records/2026-12-30-07/README.md) reports the archived
typical windows for the 40-unit netlists. For new windows, use an orbit
collected with the same netlist as the transient decks.

```sh
python3 sim/pierce/window.py decks h /tmp/wh      # H at T/200 and T/400
python3 sim/pierce/window.py decks ns /tmp/wns    # N and S
klt sim /tmp/wh/request.json -o /tmp/wh/out --wait-for-capacity 600 --report-out /tmp/wh/report.json
python3 sim/pierce/window.py collect h /tmp/wh sim/pierce/records/<id> --report /tmp/wh/report.json
python3 sim/pierce/window.py grade sim/pierce/records/<id> grade \
    --orbit ORBIT.json --orbit ORBIT-S.json wn200 wn400 wh200 wh400 ws200 ws400
```

## Spec run 2 (`pvt.py`, `pvt_record.py`)

Use [record 2026-12-31-04](records/2026-12-31-04/README.md) for the current
verdicts and coverage. It extends the regrade in
[record 03](records/2026-12-31-03/README.md) with new orbit, standby, start-up
and clock measurements.

```sh
python3 sim/pierce/pvt.py decks start   /tmp/run2      # one directory per batch job (also: standby, scan)
klt sim /tmp/run2/start-00/request.json -o /tmp/run2/start-00/out \
    --report-out /tmp/run2/start-00/report.json --backend batch --wait-for-capacity 600   # each job
python3 sim/pierce/pvt.py collect start /tmp/run2 /tmp/run2-work   # also: standby, scan
python3 sim/pierce/pvt.py decks orbit   /tmp/run2 --scan SCAN_JSON_DIR   # then submit, collect orbit
python3 sim/pierce/pvt.py record /tmp/run2-work sim/pierce/records/<id>
```

`collect` reads the reported job directories whose name contains the kind, and `--scan` takes a
directory holding only the reduced scan units. A start-up unit keeps its whole
trace at 20 samples per period and its last periods at the solver's own points,
so START and `CLK_OUT` come from one real-Q transient. A standby unit starts
from enable, drops `EN`, and saves the fall and the standby window. Required
cases with no result are written to `coverage.csv.gz` as `incomplete`.

Each reduction is keyed by unit ID, fleet job ID and deck SHA-256. The collector
requires a successful simulator unit and checks the bytes of every waveform
it reads against that unit's reported output digest. Recollect older results
from the job directories to obtain these receipts.
If several jobs returned the same unit, pass `--selection choices.json` to
`record` (or `decks orbit` for duplicate scans). Map each disputed unit ID to
the exact `{"job_id": "...", "deck_sha256": "..."}` from the intended grid.
Both timesteps must use the same currents. The case JSON records every selected
orbit input, and the coverage CSV identifies the transient deck and job.

Start-up reductions retain the 257 rises, intervening falls, 256 period lengths
and per-period clock extrema in the solver-point tail. Frequency corrections
use the solver steps over the counted window. A typical and a worst observed
frequency comparison both need settled base and half-step windows. Both
crossing-time uncertainties enter the repeat bound used in the case verdict.
DUTY / LEVEL also needs coverage back to the first possibly settled cycle.
The quiet standby current is retained with a separate comparison status.

## Spec run 3 (`mismatch.py`, `mismatch_record.py`)

Use [record 2027-01-02-02](records/2027-01-02-02/README.md) for the verdicts and
coverage of the 200-draw mismatch campaign, and
[record 2027-01-02-01](records/2027-01-02-01/README.md) for its method and device
spreads. Draw `d` is ngspice seed `d` on the
`tt_mm` models, and draw 0 is the nominal circuit. A fleet shard runs whole
draws and returns measurements, because the waveforms are about 0.5 GB per draw.

```sh
python3 sim/pierce/mismatch.py worker mm-out --draws 3,37 --no-standby   # on a fleet instance
python3 sim/pierce/mismatch.py worker mm-out --standby 3,37              # likewise
python3 sim/pierce/mismatch_record.py follow CACHE > follow-up.json      # repeats and high-ESR cases to run
python3 sim/pierce/mismatch_record.py pack sim/pierce/records/<new id> sim/pierce/records/<id> CACHE
```

`pack` writes a new record from an earlier one plus new fleet outputs. It never
writes into an existing record, and it needs the PDK to rebuild the decks.

A row passes only when all 200 draws pass. A draw that is missing, fails to
converge, repeats a seed or holds different devices in two decks is incomplete.
DRIVE, I-ACT, FREQ and I-OFF also need halved-step runs of the nominal circuit and
of a draw reading at least as far out.

## Spec run 1 (`margin.py`)

[Record 2026-12-30-06](records/2026-12-30-06/README.md) is the current run, with
64 gain-current units (issue #43). It supersedes
[2026-12-30-04](records/2026-12-30-04/README.md) (40 units, 795 misses) and the
results below, which are for a netlist that had 1 pF per pin.

The [AC sweep](records/2026-12-29-03/README.md) covers all 33,750 conditions.
The [high-ESR correction](records/2026-12-29-04/README.md) identifies two
unseeded probes. The [seeded controls](records/2026-12-30-02/README.md) ran
all ten, and each decays with no sustained clock.

To collect a new AC campaign, generate both sets of decks from the same
oscillator netlist. Keep each generated `inputs.json` with its decks and job
report so collection can verify the worker's deck hashes.

```sh
work=$(mktemp -d)
ac_record=sim/pierce/records/YOUR-AC-RECORD
for campaign in margin removed; do
    dir="$work/$campaign"
    python3 sim/pierce/margin.py decks "$campaign" "$dir"
    klt sim "$dir/request.json" -o "$dir/out" --report-out "$dir/report.json" \
        --wait-for-capacity 600
done
python3 sim/pierce/margin.py collect "$work/margin" "$work/removed" "$ac_record"
python3 sim/pierce/margin.py checksums "$ac_record"
```

To run the ten seeded controls, use the archived AC record
as the input and a new record for the measured waveforms' grades. Generation
checks the checkout netlist against the AC record. Collection checks the AC
CSV and the transient deck hashes, so it can run after the checkout moves.

```sh
ac_record=sim/pierce/records/2026-12-30-06
result=sim/pierce/records/YOUR-FOLLOW-UP-RECORD
dir=$(mktemp -d)
python3 sim/pierce/margin.py esr-decks "$ac_record" "$dir"
klt sim "$dir/request.json" -o "$dir/out" --report-out "$dir/report.json" \
    --wait-for-capacity 600
python3 sim/pierce/margin.py esr-collect "$ac_record" "$dir" "$result"
python3 sim/pierce/margin.py checksums "$result"
```

The default window is 0.4 ms. A case that decays too slowly for it is rerun
over a longer one; the decay threshold is unchanged and the result goes to
`high-esr-window.json` beside the 0.4 ms grades:

```sh
dir=$(mktemp -d)
python3 sim/pierce/margin.py esr-decks "$ac_record" "$dir" --case H_slowest --stop 1e-3
```

Submit and collect it with the same `klt sim` and `esr-collect` commands, into
the same new record, before `checksums`.
