# Record 2026-12-30-03 — Fleet outputs for the typical corner (issue #28, for #16)

**This record grades nothing.** It holds the receipts and the outputs of the
two requests that [2026-12-30-01](../2026-12-30-01/README.md) could not get
admitted. Verdicts and the 45-corner estimate belong to issue #16.

Corner: sky130A, `tt`, 25 °C, 1.80 V, nominal pads. Decks generated at
revision `b915eae` from `design/netlist/pierce_osc.spice`, SHA-256
`5833a7298699c690a4d52d706f23e436402a86796a50426db2daa8fd8ecb653d`.
All 22 deck hashes matched their `inputs.json` before submission.

## Jobs

| | `s` | `transients` |
|---|---|---|
| Generator | `periodic.py decks s` | `run.py decks tran-n200,n400,h100,h200,s100,s200,nfail,hfail,fn200,fn400,fh100,fh200,fs100,fs200` |
| Job ID | `klt-sim-78b5090125b9` | `klt-sim-ae737b725d68` |
| Admitted (UTC, 2026-12-30) | 04:17:01 | 04:19:28 |
| Units that exited 0 | 8 of 8 | 14 of 14 |
| Job elapsed | 193 s | 3786 s |
| `request_sha256` | `0b9b70a330629c922dd83711cb786b4a0e247051d89af963f7b653ba84a0f8f6` | `e561011f7c02411b7dcc5bf24e482a923dcdeafecafaeeaee234121b6619bcc2` |
| Report | [`report-s.json`](report-s.json) | [`report-transients.json`](report-transients.json) |

The reports list every unit by ID with its wall time, deck hash and
diagnostics (none). A unit `pass` means the simulator exited 0; it says
nothing about the circuit. Both jobs ran ngspice 47 on `m6i.4xlarge` Spot.
The client was `klt 0.10.16.dev541+ge96ed5910d8b` at submission; the host's
`klt` had moved to `0.10.17.dev216+g4ac442252d42` by collection. The runner
reports `klt 0.10.9`.

The first launch of each request was refused `batch_no_capacity` and cancelled
([`submissions.csv`](submissions.csv)). The first collection of `transients`
failed with no space left on the worker's disk; the same job was collected
again into a memory-backed directory. Nothing was simulated on the worker.

## Bundles

[`artifacts.json`](artifacts.json) names two archives in the artifact store.
Each unpacks to one directory (`s/` or `transients/`) holding `request.json`,
`inputs.json`, the generated decks, `submit.json`, `report.json` and
`out/<unit>/` with the waveform (`out.raw`), simulator logs and `unit.json`.

## Evidence readable from a checkout

Reading the archives needs the artifact broker, which not every dispatch seat
has. This directory therefore also holds, for all 22 units, what the
collectors read from those waveforms and what identifies each run:

| Path | Contents |
|---|---|
| [`s/`](s/), [`transients/`](transients/) | `request.json`, `inputs.json` and the generated decks, copied from each archive |
| `s/units/`, `transients/units/` | each unit's `unit.json`: deck and waveform SHA-256, exit code, `duration_s`, engine and PDK stamp |
| [`summaries/orbit-s.json`](summaries/orbit-s.json) | S orbit at T/200 and T/400 (8 units) |
| `summaries/tran-*.json` | 8 transients: per-crystal analysis, envelope and tail figures |
| `summaries/start-*.json` | start-up times of the 6 `n`, `h` and `s` transients |
| `summaries/freq-*.json` | `CLK_OUT` frequency and duty of the 6 `f*` transients |

The reports are [`report-s.json`](report-s.json) and
[`report-transients.json`](report-transients.json). `submit.json` is not copied.
`start-n*` and `start-h*` are measured against `orbit.json` of
[record 2026-12-29-05](../2026-12-29-05/orbit.json), and `start-s*` against
`summaries/orbit-s.json`. The `verdict` fields in `summaries/` are collector
output; this record does not adopt them, and #16 grades. `orbit-s.json` was
collected without `--trace`.

The waveforms themselves are only in the archives. A measurement that these
summaries do not hold needs a seat with the broker.

## Reading the archives

Both archives were downloaded, verified against their manifest digests and
collected into `summaries/` on `loom-crew-7`. Run from the repository root on a
broker-enabled worker with about 900 MB free. `klt artifact get` checks each
download against its manifest digest before writing it.

```sh
set -eu
mkdir -p sim/build
work=$(mktemp -d "$PWD/sim/build/issue16.XXXXXX")
m=sim/pierce/records/2026-12-30-03/artifacts.json
for name in s-klt-sim-78b5090125b9 transients-klt-sim-ae737b725d68; do
    klt artifact get "$m#issue16/$name.tar.gz" -o "$work/$name.tar.gz"
    sha256sum "$work/$name.tar.gz"
    tar -C "$work" -xzf "$work/$name.tar.gz"
done
summary="$work/summaries"
python3 sim/pierce/periodic.py collect s "$work/s" "$summary" --report "$work/s/report.json"
for unit in n200 n400 h100 h200 s100 s200 nfail hfail; do
    python3 sim/pierce/run.py collect "tran-$unit" "$work/transients" "$summary" --report "$work/transients/report.json"
done
cp sim/pierce/records/2026-12-29-05/orbit.json "$summary/"
for unit in n200 n400 h100 h200 s100 s200; do
    python3 sim/pierce/periodic.py start "$unit" "$work/transients" "$summary" --report "$work/transients/report.json"
done
for unit in fn200 fn400 fh100 fh200 fs100 fs200; do
    python3 sim/pierce/periodic.py freq "$unit" "$work/transients" "$summary" --report "$work/transients/report.json"
done
```
