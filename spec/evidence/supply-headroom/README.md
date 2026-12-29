# Supply headroom and off-leakage probe (2026-12-28)

Two single operating-point runs behind the supply and standby arguments in
[DR-0001](../../decision-records/DR-0001-target-spec.md). They are device
probes, not a circuit, and they cover two PVT points only.

- PDK: `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, `sky130A`,
  `libs.tech/combined/sky130.lib.spice`
- Simulator: ngspice 47, with the PDK's `libs.tech/combined/spinit` as `.spiceinit`
- Decks: `probe_ss_m40.cir.in`, `probe_ff_125.cir.in`; output: the `.log` files
- Re-run: replace `@PDK@` with the `sky130A` directory, put the `spinit` file
  beside the deck as `.spiceinit`, then `ngspice -b <deck>`

All devices are `w=5 l=0.5` (µm). `|Vgs|` is diode-connected. Off leakage has
gate, source and body at the off rail and 1.98 V across drain to source.

| Device | \|Vgs\| at 1 µA, `ss` −40 °C | \|Vgs\| at 10 µA, `ss` −40 °C | Off leakage, `ff` 125 °C |
|---|---:|---:|---:|
| `nfet_01v8` | 0.644 V | 0.744 V | 119 pA |
| `pfet_01v8` | 1.104 V | 1.242 V | 2.8 pA |
| `pfet_01v8_lvt` | 0.624 V | 0.776 V | 411 nA |
| `nfet_g5v0d10v5` | 0.885 V | 0.993 V | 1.34 nA |
| `pfet_g5v0d10v5` | 1.106 V | 1.256 V | 35 pA |

Limits of this probe: the −40 °C leakage figures in the log (about 2 pA) are the
simulator's `gmin` floor, not device leakage. The `g5v0d10v5` leakage was taken
at 1.98 V, not at a 3.3 V rail. Junction diodes of the pads are not included.
