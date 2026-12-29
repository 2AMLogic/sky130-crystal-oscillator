# Record 2026-12-29-01: clock-sense stage resized (issue #17)

Netlist [`design/netlist/pierce_osc.spice`](../../../../design/netlist/pierce_osc.spice),
SHA-256 `5833a729…653d`. Baseline for comparison: `f6ab1b69…1911`, the netlist of
[record 2026-12-28-01](../2026-12-28-01/README.md), which stays as it is for
everything not repeated here. ngspice 47, sky130A at open_pdks `f6eeac7`. No
layout, no mismatch, no passive corners.

Numbers are in the JSON files beside this page; tables are in
[`tables.md`](tables.md).

## The change

`XMSENSP` was 30/0.5, biased from the reference's 20/1 diode, and `XMSENSN` was
3/0.5, biased from a 1/0.5 diode. The two currents did not match, so `sense`
rose until the PMOS went into triode. Now both are three units of the `nb` leg:

| Device | Before | After |
|---|---|---|
| `XMPB3` | 20/1 | 10/0.5 |
| `XMSENSN` | 3/0.5 | 1/0.5, m=3 |
| `XMSENSP` | 30/0.5 | 10/0.5, m=3 |

`XMSENSP` shares its gate voltage with `XMPB3`, and `XMSENSN` with `XMNB`, so
`sense = nb` is the no-signal solution with matched drain voltages. Mismatch,
which decides where this high-impedance node really rests, is not simulated.

## Headroom at the 25 points, enabled

`|vds| − |vdsat|`, operating point with the motional branch removed.

| Device | Smallest, this netlist (V) | Smallest, baseline (V) | Points negative, baseline |
|---|---:|---:|---:|
| `xmsensp` | **+0.424** | −0.097 | 22 (either device) |
| `xmsensn` | **+0.578** | +1.208 | 0 |

No branch of `BRANCHES` is negative at any point on this netlist, so none is
newly out of saturation; the per-branch comparison is in `tables.md`.

## `CLK_OUT`, crystal N at real Q, 50 fF load

Each run raises `EN` at t = 0 from the disabled operating point, runs 1 ms and
keeps the last 50 µs at 200 samples per period. **At all 25 points every crystal
cycle has exactly one rising clock edge and every clock cycle one falling edge.**
These are reported values, not row verdicts.

| Quantity, over the 25 points (T/200) | Range |
|---|---|
| Duty, mean per point | 48.65 to 49.68 % |
| Duty, any single cycle | 48.62 to 49.72 % |
| Low level, halfway through the low interval | 0.000 V |
| High level, halfway through the high interval | VDD (to 1 mV) |
| Edge undershoot / overshoot, all samples | down to −0.049 V, up to 52 mV above VDD |
| Motional current, RMS | 0.366 to 0.572 mA |

The motional current changes by at most 0.03 % across the kept window. A cycle
count one apart between crystal and clock in `tables.md` is the window's edge.

Must fail to start (0.3 ms, `tt`): N with 5 kΩ and H with 1 kΩ are both
`not_oscillating`.

@@HALF@@

## Negative resistance, 25 points

| Crystal | R_neg range (Ω) | R_neg / 60 Ω, min | ratio to the crystal's own R_m, min |
|---|---|---:|---:|
| N | 1147 to 1306 | 19.1 | 57.3 |
| H | 323 to 346 | 5.39 | 5.39 |

All are at least 3.0. The high-ESR controls grade `fail` at all 25 points.

## What it costs

- The DC supply current with no signal rises, from 550 to 743 µA at `tt` and from
  720 to 1249 µA at `ff` 125 °C 1.98 V: with `sense` mid-supply the output
  inverter conducts until the oscillation builds up.
@@ACTIVE@@
- `EN` low: 0.14 nA to 2.16 µA over the 25 points, as before. The ring-down
  runs were not repeated.

## Not shown

Startup time, frequency and drive were not re-graded across corners. `CLK_OUT`
with crystal H, other loads, passive corners and mismatch are not simulated.

## Runs

All on the batch fleet.

| File | Job |
|---|---|
| `op.json`, `op-base.json`, `neg.json` | `klt-sim-f06f16a9a9af` (one merged request, unit ids prefixed by campaign) |
| `clk-1.json` | `klt-sim-3fba277c1810` |
| `clk-2.json` | `klt-sim-e12faa4d744b` |
@@JOBS@@

The fleet runner is klt 0.10.0 and does not record the `ngspice_init` lines
(`sim/spiceinit` plus `set num_threads=1`) in its report. Raw waveforms are not
committed.
