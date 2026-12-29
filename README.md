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

**First candidate simulated at schematic level.** A netlist
([`design/`](design/)) and its first simulation record
([`sim/pierce/`](sim/pierce/)) exist. No row of the draft table below is shown
as met yet, nothing has been taped out, and nothing has been measured.

**What does not exist yet:** no xschem schematic, no oscillator layout, and no
simulation over passive corners, pad capacitance or mismatch.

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

## Target specification (DRAFT — engineering to ratify, see issue #1)

| Parameter | Target | Stretch | Source |
|---|---|---|---|
| Supply (`VDD`) | 1.8 V ± 10 % (1.62–1.98 V), −40 °C to 125 °C | — | Same as [`sky130-rcosc`](https://github.com/2AMLogic/sky130-rcosc). The sibling runs at 3.3 V; issue #1 must confirm 1.8 V or choose 3.3 V devices |
| Crystal | 16–32 MHz fundamental, parallel-resonant AT cut, ESR ≤ 60 Ω, load capacitance 8–12 pF | 8–48 MHz | [`gf180-oscillator` draft](https://github.com/2AMLogic/gf180-oscillator/blob/e51a57f9da62018831ea4e4aaf22edb74a09bea8/spec/target-spec.md). Set by the crystal, not by the process |
| Negative resistance / largest ESR | ≥ 3.0 at all 45 corners | ≥ 5.0 | same draft |
| Crystal drive level | ≤ 100 µW at all corners | ≤ 50 µW | same draft. Set by the crystal |
| Startup to 90 % swing, 24 MHz nominal crystal at its real Q | ≤ 2.0 ms | ≤ 1.0 ms | same draft |
| Frequency error added by the circuit | ≤ 100 ppm with an ideal-frequency crystal | — | same draft |
| Output duty cycle at `VDD`/2, 50 fF load | 45–55 % | 48–52 % | same draft |
| Active current, 24 MHz, `tt`, 25 °C | OPEN. Sibling value ≤ 600 µA at 3.3 V | OPEN | same draft; re-derive at 1.8 V |
| Standby current (`EN` = 0) | OPEN. Sibling value ≤ 1 µA | OPEN | same draft; re-derive from sky130 leakage at 125 °C |
| Phase noise at 10 kHz offset, 24 MHz | OPEN. Sibling value ≤ −130 dBc/Hz | — | same draft; not shown there either |
| RMS period jitter | OPEN. Sibling value ≤ 10 ps | — | same draft; not shown there either |
| Area, load capacitors included | OPEN. Sibling target ≤ 0.030 mm², drawn at 0.0269 mm² | OPEN | same draft, and the sibling's layout record |

`OPEN` means no value is proposed yet. A sibling value is quoted to show what
has to be re-derived; it is not a target of this repo.

Issue #1 takes this target spec through review. A separate EE reviewer and a
separate market reviewer, neither the author of the PR or of the design, read centrally pinned
instructions and record their reviews against the PR's current head; the
operator then ratifies, and the `2am/ratification` status turns green. The
review instructions are not stored in this repo, and a new push to the PR
starts the reviews over.

## Repo layout

```
design/        schematics (xschem)
layout/        physical verification (DRC/LVS) + its tooling; artifact locations set by the adopted flow
measurements/  silicon characterization (empty until tape-out)
sim/           analog testbenches + PVT corner results
spec/          ratified spec + decision records
```

## License

Apache License 2.0 — see [LICENSE](LICENSE).
