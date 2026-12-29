# pierce

Campaigns for candidate v1 ([`design/netlist/pierce_osc.spice`](../../design/netlist/pierce_osc.spice)).
Results are in [`records/`](records/) (append-only).

```sh
python3 sim/pierce/run.py decks op  /tmp/op          # headroom, EN-low current
python3 sim/pierce/run.py decks neg /tmp/neg         # 25 points, crystals N and H
python3 sim/pierce/run.py decks clk-1 /tmp/clk-1     # CLK_OUT, points 1-13 (clk-2, clk-half)
python3 sim/pierce/run.py decks op  /tmp/opbase --netlist OLD.spice   # baseline for comparison
python3 sim/pierce/run.py decks tran-n200,n400,nfail,hfail,noff,hoff /tmp/short
python3 sim/pierce/run.py decks tran-h100 /tmp/h100
python3 sim/pierce/run.py decks tran-h200 /tmp/h200

klt sim /tmp/op/request.json -o /tmp/op/out --wait-for-capacity 600 --report-out /tmp/op/report.json
python3 sim/pierce/run.py collect op /tmp/op sim/pierce/records/<id> --report /tmp/op/report.json
python3 sim/pierce/run.py grade n /tmp/short /tmp/short     # halved-step verdicts
python3 sim/pierce/tables.py sim/pierce/records/<id>
```

## Spec run 1 (`margin.py`)

[`margin.py`](margin.py) covers all 33,750 conditions of the small-signal
sweep and the high-ESR transients that go with it:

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

`decks` needs the PDK; the requests run on the batch fleet. `collect` takes one
transient at a time (`collect tran-n200 /tmp/short …`). A single unit run with
`--backend local` needs `PDK_ROOT` set, because the decks name the models
through it.

Each pin carries the netlist's 8 pF MIM plus, outside the netlist, the board
capacitor (9 pF for N, 13 pF for H), a 2 pF pad with ESD and 0.5 pF stray, as
in the draft specification under review (PR #9).
