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

The producer downloaded and verified both archives on `loom-crew-11`. It ran
the S orbit collector and checked the transient and clock collectors on
`n200` and `fn200`, with the output in scratch. Consumer access on the
Codex dispatch seat remains open. [Retrieval status on #16](https://github.com/2AMLogic/sky130-crystal-oscillator/issues/16#issuecomment-8211505380)

Run from the repository root on a broker-enabled worker with about 900 MB
free. `klt artifact get` checks each download against its manifest digest
before writing it. The collectors read the existing waveforms and write
summaries for all 22 units.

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
for unit in fn200 fn400 fh100 fh200 fs100 fs200; do
    python3 sim/pierce/periodic.py freq "$unit" "$work/transients" "$summary" --report "$work/transients/report.json"
done
```

Record both downloaded digests on #16. If its Builder runs on a seat without
broker access, provide the collected summaries with the corresponding
`request.json`, `inputs.json`, decks and reports from each archive.
