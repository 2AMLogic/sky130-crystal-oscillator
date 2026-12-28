# DR-0001 — Targets for the 1.8 V sky130 Pierce crystal oscillator

Status: proposed, except for the rows marked `RATIFIED` in the spec (partial ratification)

Date: 2026-12-28. Issue:
[#1](https://github.com/2AMLogic/sky130-crystal-oscillator/issues/1).
Classification: **sets spec rows**, so it needs an EE review and a market review.

## Decision

Adopt [`../target-spec.md`](../target-spec.md) as the measurement contract (only
the rows marked there bind),
including its fixtures, conditions, measurement rules and failure controls. The
choice of 1.8 V core devices is **proposed**, not ratified (see Ratification).

No design exists. Every limit is a target. Figures marked **estimate** below have
no recorded circuit result behind them.

## Sources

| Key | Source |
|---|---|
| sibling draft | [`gf180-oscillator` `spec/target-spec.md` at `e51a57f`](https://github.com/2AMLogic/gf180-oscillator/blob/e51a57f9da62018831ea4e4aaf22edb74a09bea8/spec/target-spec.md): a proposal in an unmerged pull request, not a ratified document |
| sibling design | [`gf180-oscillator` design record at `bae034a`](https://github.com/2AMLogic/gf180-oscillator/blob/bae034a9d32c5af6f27b270c9798ac831cbe4b53/design/README.md), 3.3 V, another process |
| probe | [`../evidence/supply-headroom/`](../evidence/supply-headroom/README.md), sky130 device operating points |
| arithmetic | [`../evidence/fixtures/fixtures.txt`](../evidence/fixtures/fixtures.txt), ideal linear stage |
| datasheets | [TI SWRA495](https://www.ti.com/lit/an/swra495/swra495.pdf) (crystal model, margin), [ST AN2867](https://www.st.com/resource/en/application_note/an2867-oscillator-design-guide-for-stm8afals-stm32-mcus-and-mpus-stmicroelectronics.pdf) (margin, load), [Abracon ABM8](https://abracon.com/Resonators/abm8.pdf) (100 µW drive), [TI CDCS502](https://www.ti.com/lit/ds/symlink/cdcs502.pdf) (8–32 MHz, 10 pF load) |
| public comparable | [`sky130_ef_ip__xtal_osc_16M`](https://github.com/RTimothyEdwards/sky130_ef_ip__xtal_osc_16M) at `421553c`: 17.2032 MHz, 40 Ω, 7 pF shunt, 22 pF load, with both `01v8` and `g5v0d10v5` devices. Not reused as a fixture |

The datasheet figures are carried from the sibling draft and were not re-read for
this record.

## Supply: 1.8 V core devices

**For 1.8 V.**

- The block it serves and its sibling on this process
  ([`sky130-rcosc`](https://github.com/2AMLogic/sky130-rcosc)) use 1.8 V logic.
  A 3.3 V oscillator needs a second rail and a level shifter on `CLK_OUT`.
- The gain the crystal asks for does not depend on the supply. H at 24 MHz needs
  4.9 mA/V for 3× margin (arithmetic). For the same current, 3.3 V costs 1.8×
  the power.
- Drive is easier to hold. With the two pins swinging rail to rail in antiphase
  into H, motional power is about 773 µW at 1.98 V and 2598 µW at 3.63 V
  (arithmetic: sine, differential peak equal to `VDD`, motional current
  `2·pi·f·(C_L + C0)·V_diff`). Both exceed 100 µW, so amplitude control is needed
  either way; the uncontrolled power is 3.4× larger at 3.3 V.
- Thin-oxide devices give more transconductance per unit of pin capacitance than
  the 5 V devices (**estimate**; not measured here).

**Against: headroom.** At `ss`, −40 °C, from the probe (`w=5 l=0.5`, 10 µA):

| Branch element | `\|Vgs\|` | Left of 1.62 V | Left of 2.97 V with `g5v0d10v5` |
|---|---:|---:|---:|
| diode `pfet_01v8` | 1.24 V | 0.38 V | — |
| diode `pfet_01v8_lvt` | 0.78 V | 0.84 V | — |
| diode `nfet_01v8` | 0.74 V | 0.88 V | — |
| diode `pfet_g5v0d10v5` | 1.26 V | — | 1.71 V |

A branch with one diode-connected standard-Vt PMOS has 0.38 V for everything
else (1.10 V and 0.52 V at 1 µA). That fits one saturated device and little more.
A lower current density, the low-Vt PMOS, or a topology without that stack are
the ways out. **Estimate:** one of them works. Issue
[#4](https://github.com/2AMLogic/sky130-crystal-oscillator/issues/4) had no
results when this was written; its headroom table is the test. If the stack does
not fit, a new record changes the supply. Nothing here is relaxed to make it fit.

## Margin and startup time together

The sibling's EE review found that a margin at exactly the 3.0 floor on N could
not reach a large swing within 2 ms from the seed. Here:

- To reach 90 % of 1 V peak-to-peak in 2 ms, N needs `R_neg` ≥ 204 Ω (arithmetic,
  constant growth rate). This is a sizing figure, not a bound: it ignores enable
  delay, gain compression and the final 1 % settling tail, which only a seeded
  real-Q transient of a circuit can show.
- MARGIN is set by H. A stage with just enough gain for 180 Ω on H gives about
  428 Ω on N.

So the two rows can be met together. START is still checked on its own: meeting
MARGIN does not prove it.

H's 3× row can be met in an ideal stage up to 48 MHz (`R_neg` max 234 Ω), but
needs 23 mA/V there, and 5× is out of reach. The 8–48 MHz crystal stretch and
the 5× margin stretch cannot both hold for H.

## Basis by row

| Row | Basis |
|---|---|
| SUPPLY / EN | 1.8 V ± 10 %, −40…125 °C as `sky130-rcosc`; `CLK_OUT` standby window from the sibling draft. The crystal pins are judged later, after `7 · 2·L_m/R_m`: the sibling's 10 µs falls inside the real-Q ring-down (unloaded time constant 1.29 ms on N), where pin voltage measures the ringing crystal and not the clamp. After seven time constants a pin that started at `VDD`/2 amplitude is below 1 mV (arithmetic), leaving the 10 µA step as the current present. Clamps go to `VSS`, which leaves no DC across the crystal. A quiet, discharged pin looks clamped even with no clamp, so a 10 µA disturbance is applied; 10 µA × 16 kΩ = 0.160 V is within 0.1·`VDD` at 1.62 V (**estimate** that a real clamp is well under it) |
| CRYSTAL | Set by the crystal. Sibling draft; CDCS502 covers 8–32 MHz. The single-branch fixtures limit qualification to fundamental-mode operation |
| LOAD | Sibling draft split: 8 pF on chip, the rest on the board, 1–3 pF for pad and ESD. 0.5 pF stray and 0.5 pF internal are allowances (**estimate**) until extraction. The direct `XIN`–`XOUT` term `C_bridge` is zero in the reference fixture, as in the sibling draft, and no allowance is set for the on-chip part: it is recorded at extraction, and a 0.1 pF bridge must fail the check |
| MARGIN | ≥ 3.0 starts from TI's guidance, which TI qualifies by application and amplitude compensation. This block adopts it as its own floor at every condition, with or without amplitude control, measured at the enabled bias; it does not replace START; ST asks ≥ 5 for high-speed oscillators, kept as stretch. The sibling met it at 3.3 V with 8.91 (N) and 3.61 (H) at `ss`, −40 °C |
| DRIVE | 100 µW crystal rating (ABM8). Allows about 1.4 V peak-to-peak differential on H |
| START | Sibling draft; ST quotes 2 ms typical to stable oscillation at 8 MHz |
| FREQ | ±100 ppm for circuit pulling, separate from crystal tolerance, temperature and aging |
| DUTY / LEVEL | Sibling draft; packaged clock parts specify 45–55 % |
| PHASE-NOISE, PERIOD-JITTER | No demonstrated method. `OPEN` until [#5](https://github.com/2AMLogic/sky130-crystal-oscillator/issues/5); the sibling's numbers have not been shown there either |

LOAD and DUTY/LEVEL are taken over from the sibling draft. Its **AREA-EFF** row
(≥ 40 % device-footprint utilization) is **not** taken over: it grades drawing
style, a user of the block cannot observe it, and AREA already bounds the cost.

## Current (estimate)

- **I-ACT.** The sibling allowed 600 µA at 3.3 V and its third circuit read about
  127 µA at nominal N (that row is recorded there as incomplete). Here, 4.9 mA/V
  at a `gm/I_D` of 15–25 /V is 0.2–0.33 mA in one device, less if two devices
  reuse the current; at 32 MHz about twice that. The 50 fF load is 2 µA. 600 µA
  at N typical (300 µA stretch) and 1.2 mA elsewhere leave room for bias,
  detector and buffer. `gm/I_D` is assumed, not simulated.
- **I-OFF.** From the probe at `ff`, 125 °C, 1.98 V: `nfet_01v8` leaks about
  24 pA per µm and `pfet_01v8` under 1 pA per µm, so 1 mm of off width is about
  24 nA. 1 µA holds with wide margin for standard-Vt devices. `pfet_01v8_lvt`
  leaks about 82 nA per µm: 12 µm of it across the rails uses the whole budget,
  so an LVT device needs a switch in series. The limit stays at the sibling's
  1 µA.

## Area (estimate)

Two 8 pF capacitors at 2 fF/µm² are about 8,000 µm² on one MIM level, or about
4,000 µm² of footprint if both levels are stacked. The sibling drew 0.0269 mm²
with one level. 0.030 mm² is carried as the target and 0.015 mm² as the stretch.
Issue #6 draws the capacitor; layout of the block is not scheduled by this record.

## What differs from the sibling draft

Its own reviews raised points this version answers in the text:

| Point | Here |
|---|---|
| Passive corners held typical | R and MIM low/high are swept (spec § 3) |
| Settled value from adjacent windows | a bounded reference, else incomplete (§ 4) |
| Non-physical H crystal used for pulling | fixture S added for FREQ (§ 2) |
| Margin against startup time | worked above |
| Noise rows with no runnable method | left `OPEN` |

f_L for FREQ is held at the marked frequency at rated `C_L`, so pad pulling
counts against the circuit. S joins the mismatch draws.

The campaign is smaller: transients at typical passives plus the cases the AC
sweep picks out, not the full matrix at every passive setting.

## For a buyer

FREQ is the circuit's share only. For a named crystal, the system error adds its
tolerance, temperature drift, aging and the board capacitor tolerance. Example
(**estimate**): ±30 ppm initial, ±30 ppm over temperature, ±5 ppm aging and up
to ±100 ppm circuit pulling give ±165 ppm worst case. The block is a clock for
general digital and serial use, not a radio or precision timing reference.
Publish the time to a usable clock beside the swing-based START figure.

## Ratification

Submitted and marked `RATIFIED`: LOAD only. Its evidence is the passive network
in [`../evidence/load-fixture/`](../evidence/load-fixture/load.txt): nominal
allowances give 8, 10 and 12 pF, and a 4 pF pad on one pin, a shunt counted
twice or a 0.1 pF bridge fails the check. That is a check of the named capacitances, not of a
circuit or a layout.

An EE review of head `880d9b3` asked that rows without testbench evidence stay
proposed. SUPPLY / EN, CRYSTAL, MARGIN, DRIVE, START, FREQ and DUTY / LEVEL were
submitted there and are now proposed, including the 1.8 V supply choice; each
needs results from a circuit before it is submitted again. I-ACT, I-OFF and AREA
wait for results from #4 and #6, and the noise rows for #5.
