# pierce

Campaigns for candidate v1 ([`design/netlist/pierce_osc.spice`](../../design/netlist/pierce_osc.spice)).
Results are in [`records/`](records/) (append-only).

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
python3 sim/pierce/periodic.py collect nh /tmp/nh sim/pierce/records/<id> --report /tmp/nh/report.json
python3 sim/pierce/periodic.py start h100 /tmp/h100 sim/pierce/records/<id>   # needs orbit.json
python3 sim/pierce/run.py collect tran-h100 /tmp/h100 sim/pierce/records/<id>
```

## Method

Settled frequency, amplitude, drive, supply current and duty come from a
periodic orbit solved independently of start-up
([`periodic.py`](periodic.py), [`harness/orbit.py`](../harness/orbit.py)):
the series branch is replaced by a sinusoidal current whose amplitude and
frequency are solved for. Real-Q transients from enable, with the 0.5 nA seed,
give the start-up times and show that the orbit is the one reached. Their
frequency is not used: trapezoidal integration moves it by about
`-(2*pi*step/period)^2/12`, -82 ppm at T/200.

`decks` needs the PDK; the requests run on the batch fleet. `collect` takes one
transient at a time (`collect tran-n200 /tmp/short …`). A single unit run with
`--backend local` needs `PDK_ROOT` set, because the decks name the models
through it.

The `scan` orbit grid locates the S amplitude bracket at T/200. Use `s` to
run both T/200 and T/400 and collect the S reference into `orbit-s.json`;
`nh` writes `orbit.json` in the same record directory.

Each pin carries the netlist's 8 pF MIM plus, outside the netlist, the board
capacitor (9 pF for N, 13 pF for H, 5 pF for S), a 2 pF pad with ESD and
0.5 pF stray. See the [target specification](../../spec/target-spec.md).

## Spec run 1 (`margin.py`)

[`margin.py`](margin.py) covers all 33,750 conditions of the small-signal
sweep and the high-ESR transients that go with it. Results are in the
[run 1 record](records/2026-12-29-03/README.md).

```sh
python3 sim/pierce/margin.py decks margin  /tmp/margin    # 25 decks, one per model set
python3 sim/pierce/margin.py decks removed /tmp/removed   # sustaining gain removed
klt sim /tmp/margin/request.json -o /tmp/margin/out --report-out /tmp/margin/report.json \
    --wait-for-capacity 600                               # likewise /tmp/removed
python3 sim/pierce/margin.py collect /tmp/margin /tmp/removed sim/pierce/records/<id>
python3 sim/pierce/margin.py esr-decks   sim/pierce/records/<id> /tmp/esr
klt sim /tmp/esr/request.json -o /tmp/esr/out --report-out /tmp/esr/report.json \
    --wait-for-capacity 600
python3 sim/pierce/margin.py esr-collect sim/pierce/records/<id> /tmp/esr
python3 sim/pierce/margin.py checksums   sim/pierce/records/<id>
```
