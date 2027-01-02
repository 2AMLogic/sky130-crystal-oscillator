# sky130-crystal-oscillator

A crystal oscillator on the [sky130](https://github.com/google/skywater-pdk) open PDK,
designed by AI agents driving
[klayout-tools](https://github.com/2AMLogic/klayout-tools) and the open-source
flow — xschem + ngspice, with layout, DRC, and LVS through klayout-tools.

It is meant to keep an external quartz crystal, connected between two pins,
vibrating at its marked frequency and to turn that into a clean on-chip clock.
It is the sky130 version of the Pierce oscillator in
[`gf180-oscillator`](https://github.com/2AMLogic/gf180-oscillator).

## Status

```
Area (measured, post-layout): not yet measured
Design stage: schematic-sim
```

<!-- The two fields above are correct as they stand for a repo where nothing is
     built yet, so there is nothing to fill in here — only to keep current. They
     are a fixed-location summary a chip-level integrator reads without parsing
     the prose below, so the keys, their spelling, and their order do not change.

     Area (measured, post-layout): the as-built area of a DRC-clean,
     LVS-matched layout, as a number with units (e.g. 1.059 mm²), taken from
     this repo's own committed measurement. Never a target, a plan, or an
     estimate — the ratified bound is the AREA row of the target-specification
     table below. Until a layout exists, the literal "not yet measured".

     Design stage: exactly one token, from this ladder, in order —
     spec | schematic-sim | layout-DRC-LVS-clean | extracted-verified | silicon
     — describing what this repo has produced and recorded evidence for, never
     what it is aiming at. One token; not a range, not a hedge, not prose. -->

**Schematic-level verification.** The current [Pierce netlist](design/netlist/pierce_osc.spice)
passed the AC portion of MARGIN at all 33,750 run 1 conditions, including the
passive and pad capacitance sweeps
([record 2026-12-30-06](sim/pierce/records/2026-12-30-06/README.md)).
Typical-corner clock measurements on earlier netlists passed the duty check
for N and H. FREQ remained incomplete because the halved-step repeat could
not be resolved to ±10 ppm
([record 2026-12-30-07](sim/pierce/records/2026-12-30-07/README.md)).
Large-signal PVT and standby results for the current netlist are incomplete
([record 2026-12-31-04](sim/pierce/records/2026-12-31-04/README.md)), and so is
the 200-draw mismatch campaign
([record 2027-01-02-02](sim/pierce/records/2027-01-02-02/README.md)).

The design is represented by a SPICE netlist. Oscillator layout, tape-out
and silicon measurements are pending.

**Not being built yet, and what it waits on:**

- **Phase-noise and jitter results.** Both rows stay `OPEN`: they cannot yet be checked.
  ngspice 47 has no periodic-noise (`pss`) analysis. A transient method recovers a planted
  level on an ideal crystal, but noise from switching transistors in an oscillator is not
  qualified ([`sim/noise/`](sim/noise/README.md), issue #5).
- **A 32.768 kHz oscillator.** Different crystal, different circuit. Not this
  block.
- **A PLL.** [`sky130-pll`](https://github.com/2AMLogic/sky130-pll) owns frequency multiplication.
- **Pads and ESD.** They belong to the pad ring
  ([`sky130-io-ring`](https://github.com/2AMLogic/sky130-io-ring)). This block budgets their capacitance.

## Built agent-native

Every specification, decision record, testbench, and line of documentation in
this repo is produced by AI agents working from a ratified spec and an
append-only evidence trail — not human-authored work that agents merely
assisted with. Verification is the product: every claim traces to a recorded
result. Where the agents hit friction with the open-source tooling — most often
[klayout-tools](https://github.com/2AMLogic/klayout-tools) — that friction gets
filed as a public issue against the tool itself, so the fix benefits everyone
using sky130, not just this repo.

## Target specification (partial ratification)

The full rows, test conditions, crystal fixtures and failure controls are in
[`spec/target-spec.md`](spec/target-spec.md); reasons are in
[DR-0001](spec/decision-records/DR-0001-target-spec.md). If this summary and the
spec differ, the spec governs. Only the load capacitance row is marked
`RATIFIED` there; every other row is still proposed.

| Parameter | Target | Stretch | Source |
|---|---|---|---|
| Supply (`VDD`) | 1.8 V ± 10 % (1.62–1.98 V), −40 °C to 125 °C | — | Same as [`sky130-rcosc`](https://github.com/2AMLogic/sky130-rcosc); DR-0001 argues it over 3.3 V |
| Crystal | 16–32 MHz fundamental, parallel-resonant AT cut, ESR ≤ 60 Ω, load capacitance 8–12 pF | 8–48 MHz | [`gf180-oscillator` draft](https://github.com/2AMLogic/gf180-oscillator/blob/e51a57f9da62018831ea4e4aaf22edb74a09bea8/spec/target-spec.md). Set by the crystal |
| Load capacitance | 8 pF per pin on chip, the rest on the board; 1–3 pF per pin for pad and ESD | — | same draft |
| Negative resistance / largest ESR | ≥ 3.0 at all 45 corners, resistor and capacitor extremes included | ≥ 5.0 | same draft |
| Crystal drive level | ≤ 100 µW at all corners | ≤ 50 µW | same draft. Set by the crystal |
| Startup | 90 % swing ≤ 2.0 ms for the 24 MHz nominal crystal at its real Q; other fixtures settled ≤ 10 ms | ≤ 1.0 ms (nominal) | same draft |
| Frequency error added by the circuit | ≤ 100 ppm with an ideal-frequency crystal | — | same draft |
| Output duty cycle and level, 50 fF load | 45–55 % at `VDD`/2; ≤ 0.1 and ≥ 0.9 `VDD` | 48–52 % | same draft |
| Active current | ≤ 600 µA with the 24 MHz nominal crystal at `tt`, 25 °C, 1.80 V; ≤ 1.2 mA at every other enabled condition (estimate) | ≤ 300 µA (nominal crystal, typical) | DR-0001 |
| Standby current (`EN` = 0) | ≤ 1 µA (estimate) | — | DR-0001 |
| Phase noise at 10 kHz offset, 24 MHz | OPEN ([#5](https://github.com/2AMLogic/sky130-crystal-oscillator/issues/5)) | — | no demonstrated method |
| RMS period jitter | OPEN ([#5](https://github.com/2AMLogic/sky130-crystal-oscillator/issues/5)) | — | no demonstrated method |
| Area, load capacitors included | ≤ 0.030 mm² (estimate) | ≤ 0.015 mm² | DR-0001; [#6](https://github.com/2AMLogic/sky130-crystal-oscillator/issues/6) draws the capacitor |

`OPEN` means no value is proposed. The simulation records above document
coverage of individual checks. Issue #12 tracks which of the seven rows awaiting
circuit test results can be submitted for ratification.

A separate EE reviewer and a separate market reviewer, neither the author of the
PR or of the design, read centrally pinned instructions and record their reviews
against the PR's current head; the operator then ratifies, and the
`2am/ratification` status turns green. The review instructions are not stored in
this repo, and a new push to the PR starts the reviews over.

## Repo layout

```
design/        circuit design and SPICE netlist
layout/        physical verification (DRC/LVS) + its tooling; artifact locations set by the adopted flow
measurements/  silicon characterization (empty until tape-out)
sim/           analog testbenches + PVT corner results
spec/          ratified spec + decision records
WORK_LOG.md    merged PRs and closed issues
WORK_PLAN.md   backlog snapshot from GitHub labels
```

## License

Apache License 2.0 — see [LICENSE](LICENSE).
