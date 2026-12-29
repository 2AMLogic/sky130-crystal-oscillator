# Record 2026-12-29-02 — Typical-corner S high-ESR control

Both units used `tt`, 25 °C, 1.80 V and nominal pads. The
[resized netlist](../../../../design/netlist/pierce_osc.spice) has SHA-256
`5833a7298699c690a4d52d706f23e436402a86796a50426db2daa8fd8ecb653d`,
the same as [record 2026-12-29-01](../2026-12-29-01/README.md).
The runs used local ngspice 47 through klt `0.9.2.dev111+g978f7464fae1`.
The installed sky130A `SOURCES` line was
`open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`.

| Unit | Wall time | Output |
|---|---:|---|
| `neg_S_tt_25_1.8` | 2.121 s | [AC sweep result](neg-s.json) |
| `sfail` | 114.78 s | [Transient envelope](tran-sfail.json), [tail measurements](start-sfail.json) |

The motional-plane reactance crossed zero at 24.018090778 MHz and gave
`R_neg = 486.741111789 Ω`. The seeded T/200 transient used twice that value,
973.482223577 Ω, for the control ESR. It ran to 0.300 ms. In the last 30 µs
the peak motional current was 30.5 fA, and `CLK_OUT` stayed near 0.29037 V
with 7.34 nV peak-to-peak swing, below the 0.9 V switching threshold.
Both collectors reported `not_oscillating`.

The paired-step orbit and real-Q nominal startup qualification are tracked in
[issue #16](https://github.com/2AMLogic/sky130-crystal-oscillator/issues/16).

## Reproduce

With `PDK_ROOT` pointing to the pinned installation, run each unit
individually from the repository root.

```sh
set -e
record=$(mktemp -d)
for campaign in neg-s tran-sfail; do
    dir=$(mktemp -d)
    python3 sim/pierce/run.py decks "$campaign" "$dir"
    klt sim "$dir/request.json" --backend local -o "$dir/out" --report-out "$dir/report.json"
    python3 sim/pierce/run.py collect "$campaign" "$dir" "$record" --report "$dir/report.json"
    if [ "$campaign" = tran-sfail ]; then
        python3 sim/pierce/periodic.py start sfail "$dir" "$record" --report "$dir/report.json"
    fi
done
printf '%s\n' "$record"
```
