# load_cap

The on-chip load capacitor (both sky130 MiM levels) and one crystal pin
connection: drawn, checked, extracted and budgeted. Results:
[`records/`](records/) (append-only; a later record says why it supersedes one).

```sh
uv venv .venv
uv pip install --python .venv/bin/python "$(jq -r .klt_install layout/toolchain.json)"

.venv/bin/python layout/load_cap/run_load_cap.py --record <new-id>
.venv/bin/python layout/load_cap/run_load_cap.py --compare layout/load_cap/records/2026-12-28-02
python3 layout/load_cap/run_load_cap.py --check layout/load_cap/records/2026-12-28-02
.venv/bin/python -m unittest discover -s layout/load_cap
```

`--record` and `--compare` need a KLayout application, Magic, ngspice and
sky130A under `$PDK_ROOT` (default `~/.ciel`). `--check` needs only Python.
Each run also requires its planted DRC and antenna violations to be flagged.
