# Pierce crystal oscillator target specification

Status: proposed, except the rows marked `RATIFIED` in section 5 (partial ratification)

A `RATIFIED` mark takes effect only once the operator has ratified the reviewed
head, `2am/ratification` is green and that head is merged.

This macro keeps an external AT-cut quartz crystal, connected between `XIN` and
`XOUT`, vibrating in its fundamental mode and delivers it as an on-chip clock.
Every limit below is an acceptance criterion for a design that does not exist
yet: **no row has been met or simulated on a circuit.** LOAD alone has a passive
network check. Sources and reasons are
in [DR-0001](decision-records/DR-0001-target-spec.md). Arithmetic is in
[`evidence/fixtures/`](evidence/fixtures/fixtures.py).

## 1. Boundary

| Pin | Connection |
|---|---|
| `VDD`, `VSS` | One 1.8 V ± 10 % supply (1.62–1.98 V). Current is measured at this feed for the whole macro. |
| `XIN`, `XOUT` | Amplifier input and output. One crystal between them; board capacitors from each to ground. |
| `EN` | Active high, `VSS` to `VDD`, driven with a 10 ns edge. Low stops the oscillator, clamps both crystal pins to `VSS` and holds `CLK_OUT` low. |
| `CLK_OUT` | 1.8 V CMOS clock into an on-chip receiver: 50 fF to `VSS`. |

### Load capacitance: what is where

Per pin, the capacitance to ground is
`C_i = C_chip + C_board_cap + C_pad + C_stray + C_int`, and the load the crystal
sees is `C_L = C1·C2/(C1 + C2) + C_bridge`. `C_bridge` is capacitance directly
between `XIN` and `XOUT` outside the crystal: board coupling, pad and wiring
coupling, and the amplifier's gate–drain capacitance. Shunt capacitance `C0` is
part of the crystal, not of `C_L` or `C_bridge`.

| Term (per pin) | Value | Where |
|---|---|---|
| `C_chip` | 8 pF fixed MIM | on chip |
| `C_board_cap` | 5 / 9 / 13 pF for a crystal marked 8 / 10 / 12 pF | on the board |
| `C_pad` | pad **and** ESD together: 1–3 pF, 2 pF nominal | pad ring allowance |
| `C_stray` | 0.5 pF | package and trace allowance |
| `C_int` | 0.5 pF | device and wiring allowance, replaced by extraction |

At nominal allowances `C_i` = 16 / 20 / 24 pF and `C_bridge` = 0, so
`C_L` = 8 / 10 / 12 pF. Zero is the reference value, not a claim about a circuit:
after layout the on-chip bridge (extracted coupling plus the device model's
gate–drain capacitance at the enabled bias) is recorded beside the pin
capacitances. Board capacitors are fixed while process, voltage, temperature and
pads vary; `C_chip` moves with the MIM corner, and `C_L` with it.

## 2. Crystal fixtures

Each fixture is `R_m`, `L_m`, `C_m` in series, in parallel with `C0`, between
`XIN` and `XOUT`. ESR means the series-resonance motional resistance `R_m`. The
marked frequency is the **loaded** one:

```
f_s = f_mark / sqrt(1 + C_m / (C0 + C_L))      (series resonance)
L_m = 1 / ((2·pi·f_s)^2 · C_m)
f_L = f_s · sqrt(1 + C_m / (C0 + C_L))         (recovers f_mark)
Q   = 2·pi·f_s·L_m / R_m
```

| Fixture, 24 MHz marked | Rated `C_L` | `R_m` | `C0` | `C_m` | `f_s` | `L_m` | Q | Pulling |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| N, nominal | 10 pF | 20 Ω | 1.2 pF | 3.4 fF | 23.996358 MHz | 12.93811 mH | 97,500 | −13.6 ppm/pF |
| H, worst case for gain | 12 pF | 60 Ω | 5.0 pF | 3.4 fF | 23.997600 MHz | 12.93677 mH | 32,500 | −5.9 ppm/pF |
| S, pulling-sensitive | 8 pF | 20 Ω | 3.0 pF | 10 fF | 23.989098 MHz | 4.40162 mH | 33,200 | −41.3 ppm/pF |

Recomputing `f_L` from the rounded `L_m`, `C_m`, `C0` and `C_L` gives 24 MHz
within 0.2 ppm for all three. N and H are the qualification fixtures. H pairs the
ESR ceiling with a high shunt capacitance; `C0/C_m` = 1471 is not a physical AT
crystal, so it stresses gain and says little about pulling. S covers pulling and
is used for FREQ only.

Each fixture has one motional branch, so none can select an overtone.
Qualification covers fundamental-mode operation with these fixtures only; it
does not show that a physical crystal's overtone is rejected.

For another frequency or load, keep `R_m`, `C0`, `C_m` and recompute `f_s` and
`L_m`. A real part is qualified with a fit of its own vendor or measured data.

## 3. Conditions

| Name | Content |
|---|---|
| **PVT** | `tt, ff, ss, fs, sf` × 1.62, 1.80, 1.98 V × −40, 25, 125 °C = **45 corners**. "25 °C" is meant literally; it is not the harness default of 27 °C. |
| **Passives** | At each PVT corner: resistor and MIM typical, and the four combinations of resistor low/high with MIM low/high (225 conditions). Each composed deck includes the model set once. The combined library has no `sf_lh` section at the pinned revision, so that condition must be composed. |
| **Pads** | `(XIN, XOUT)` = (2,2) pF nominal, and (1,1), (1,3), (3,1), (3,3) pF. |
| **Mismatch** | 200 seeded draws with the PDK local mismatch models (`tt_mm`), 1.80 V, 25 °C, N, H and S on the same draw. The record lists which device families actually vary. |

### Which runs are required

1. **Small-signal (AC) sweep**: N and H at 16, 20, 24, 28, 32 MHz × rated 8,
   10, 12 pF × all five pad pairs, at all 225 PVT-and-passive conditions.
2. **Large-signal transients**: N and H (24 MHz, rated load, nominal pads) at all
   45 PVT corners with typical passives; S at the same 45 corners for FREQ; N and
   H at 16 and 32 MHz, rated 8 and 12 pF, at the conditions where the AC sweep
   found the least margin and the slowest growth, with the four off-nominal pad
   pairs; and any passive condition whose AC margin is below the worst
   typical-passive one.
3. **Mismatch**: the 200 draws, for MARGIN, START, DRIVE, DUTY/LEVEL, FREQ,
   I-ACT and I-OFF. S is used for FREQ only.

A campaign with an omitted condition, a convergence failure or a repeated seed is
**incomplete**. A row passes only if every required case passes.

## 4. Measurement rules

- **Real Q.** Transients use the Q in section 2. A reduced-Q or envelope shortcut
  counts only beside (a) the negative-resistance sweep and (b) paired real-Q
  transients for N and H at typical and at the slowest predicted corner, agreeing
  within 10 % on early growth rate, time to 90 % and time to settle, compared
  separately. It is valid only over the conditions it was checked on. A
  shortcut time `t` carries that 10 % into the deadline: it passes only if
  `t/0.9` meets the limit and fails only if `t/1.1` exceeds it. A case between
  the two is settled by a real-Q transient.
- **Halved step.** Every frequency, current or power figure is quoted with a
  repeat at half the maximum timestep, at least at typical and at the worst
  corner. The pair must agree within 10 ppm (frequency) or 5 % (current, power).
  A missing or disagreeing pair makes the result incomplete.
- **Settled values.** A settled figure is an interval that contains the value on
  the steady orbit reached after enable, from a justified bound on the remaining
  change (or an independently solved periodic orbit). Two adjacent windows that
  agree are not enough. A ceiling passes only if the upper bound meets it and
  fails only if the lower bound exceeds it; otherwise the result is incomplete.
- **Negative resistance.** At the enabled bias, remove only the series motional
  branch; keep `C0`, both load legs, pads and buffer. Drive an AC current into
  `XIN`, out of `XOUT`, and form `Z = (V_XIN − V_XOUT)/I`. `R_neg = −Re(Z)` at
  the root of `Im(Z) + 2·pi·f·L_m − 1/(2·pi·f·C_m) = 0` near the loaded
  resonance. MARGIN is `R_neg / 60 Ω`, for N as well as H. A missing root fails.
- **Startup.** `EN` rises at t = 0 from the disabled operating point with a
  0.5 nA seed in `L_m`. Time is to the first cycle at 90 % of the settled
  differential crystal swing that stays there for 32 cycles. Settled means both
  swing and motional current stay within 1 % of their steady values. Both
  steady values are bounded references under **Settled values**, and the trace
  starts at enable, so it includes enable delay, gain compression and the tail.
- **Drive.** `R_m × mean(i_m²)` over whole cycles, with `i_m` the current in the
  series branch only (not the pin current).
- **Standby.** Two kinds of run on the circuit with the crystal connected,
  starting from settled oscillation. The **standby window** is the 100 µs from
  `t_q` after `EN` falls, where `t_q = 7 · 2·L_m/R_m` of the fixture in the run
  (about 9.1 ms for N and 3.0 ms for H at 24 MHz). `2·L_m/R_m` is the slowest
  ring-down a passive network across the crystal allows, so by `t_q` less than
  0.1 % of the initial swing is left. *Quiet*: no added source. *Disturbed*: a
  10 µA current from `VSS` into one crystal pin, applied from 10 µs before the
  window, once for `XIN` and once for `XOUT`; that pin must stay within
  0.1·`VDD` of `VSS`. A working clamp of up to 16 kΩ passes, and an open one
  cannot hold the pin. Only a pull above `VSS` is tested; behaviour under a
  current drawn out of a pin is deliberately not covered. I-OFF is taken from
  the quiet run, over the standby window.
- **Every campaign** includes a crystal with `R_m` set to twice the largest
  `R_neg` of that condition, all else unchanged. It must decay and give no
  sustained clock.

## 5. Rows

"All conditions" means every required run of section 3. The stretch column is a
goal, not a pass limit.

| Row | Target | Stretch | Test condition and corners | Source | Must fail its check |
|---|---|---|---|---|---|
| SUPPLY / EN | 1.62–1.98 V, −40…125 °C; with `EN` low, `CLK_OUT` ≤ 0.1·`VDD` from 10 µs to 110 µs after `EN` falls; in the standby window (§ 4) each crystal pin stays within 0.1·`VDD` of `VSS`, quiet and disturbed (§ 4), and moves ≤ 0.1·`VDD` peak to peak when quiet | — | All conditions; standby, quiet and disturbed, at all 45 PVT | `sky130-rcosc` supply row; DR-0001 § Supply | a standby run with `CLK_OUT` held high; a stage left oscillating with `EN` low; each pin clamp removed in turn, the other kept, in the disturbed run; a coverage record missing the 1.62 V corner |
| CRYSTAL | 16–32 MHz fundamental, parallel-resonant AT, ESR ≤ 60 Ω, `C_L` 8–12 pF: one clock cycle per crystal cycle | 8–48 MHz | Runs 1 and 2; buffered `CLK_OUT` transients at 16, 24, 32 MHz; fundamental mode of the § 2 fixtures only | sibling draft | a doubled or overtone clock; a coverage record missing 16 or 32 MHz |
| LOAD — `RATIFIED` | applied `C_L` within 0.01 pF of the marked value in the passive fixture with nominal allowances and `C_bridge` = 0 | — | [Passive network check](evidence/load-fixture/load.py) at 8, 10, 12 pF; extracted pin and bridge capacitance (§ 1) recorded after layout | sibling draft | a 4 pF pad on one pin, `C0` counted twice, or a 0.1 pF `XIN`–`XOUT` bridge |
| MARGIN | `R_neg` / 60 Ω ≥ 3.0 | ≥ 5.0 | Run 1 at all 225 conditions; run 3 | sibling draft | sustaining gain removed |
| DRIVE | ≤ 100 µW | ≤ 50 µW | N, H in runs 2 and 3 | crystal datasheets | a 2 mA RMS motional current in 60 Ω (240 µW) |
| START | N, 24 MHz, nominal pads: 90 % swing ≤ 2.0 ms. All other fixtures: settled ≤ 10 ms | ≤ 1.0 ms (N) | Runs 2 and 3 | sibling draft | the high-ESR crystal; a 2.1 ms N trace; the slow-settling trace below |
| FREQ | \|`f_out`/`f_L` − 1\| ≤ 100 ppm with an ideal-frequency crystal; `f_L` is the marked frequency at rated `C_L` and is not recomputed for pads or other conditions | — | N, H, S in runs 2 and 3; `f_out` from 256 settled `CLK_OUT` periods, with the halved-step repeat | sibling draft | a clock offset by +200 ppm |
| DUTY / LEVEL | 45–55 % at `VDD`/2; low ≤ 0.1·`VDD`, high ≥ 0.9·`VDD`, 50 fF, every settled cycle | 48–52 % | Runs 2 and 3, `CLK_OUT` loaded with 50 fF; both `VDD`/2 crossings, minimum and maximum of each cycle | sibling draft | each on its own: a 60 % duty clock; a 50 % clock swinging 0.2–0.8·`VDD` |
| I-ACT | ≤ 600 µA mean at N, `tt`, 25 °C, 1.80 V; ≤ 1.2 mA at every other enabled condition | ≤ 300 µA (N typical) | Runs 2 and 3, buffer and 50 fF included | **estimate**, DR-0001 § Current | 650 µA added at the feed on N; 1.3 mA added on H |
| I-OFF | ≤ 1 µA, `EN` low, mean over the standby window of the quiet run (§ 4) | — | All 45 PVT, all passives; run 3 | **estimate**, DR-0001 § Current | a 2 µA `VDD`–`VSS` leak |
| PHASE-NOISE | OPEN ([#5](https://github.com/2AMLogic/sky130-crystal-oscillator/issues/5)) | — | When set: N, `CLK_OUT` at 10 kHz offset, 24 MHz, 45 PVT, device and `R_m` noise | sibling draft value −130 dBc/Hz, not a target here | injected phase noise at −120 dBc/Hz |
| PERIOD-JITTER | OPEN ([#5](https://github.com/2AMLogic/sky130-crystal-oscillator/issues/5)) | — | When set: N, RMS of single periods at `VDD`/2, 45 PVT, noise bandwidth and step stated | sibling draft value 10 ps, not a target here | periods alternating ±20 ps about the mean |
| AREA | ≤ 0.030 mm², placement boundary with the on-chip load capacitors | ≤ 0.015 mm² | Width × height of a DRC-clean, LVS-matched top cell | **estimate**, DR-0001 § Area; confirmed by [#6](https://github.com/2AMLogic/sky130-crystal-oscillator/issues/6) | a 200 µm × 160 µm boundary (0.032 mm²) |

**Slow-settling trace** (START control): with `t` in ms,
`A(t) = (1 − 0.015·e^(−t/30)) / (1 + k·e^(−t/0.08))`,
`k = ((1 − 0.015·e^(−1.5/30))/0.9 − 1)·e^(1.5/0.08)`, sampled once per 24 MHz
cycle as both swing and motional current, settled value 1. It crosses 90 % at
1.5 ms but is within 1 % only after 12 ms, so the 10 ms check must fail it.

## 6. Ratification state

| Rows | State |
|---|---|
| LOAD | `RATIFIED`: target, conditions and failure control, with sections 1–2 as they apply to it |
| SUPPLY / EN, CRYSTAL, MARGIN, DRIVE, START, FREQ, DUTY / LEVEL | proposed: waiting on testbench results from a circuit |
| I-ACT, I-OFF, AREA | proposed: estimates, waiting on #4 and #6 |
| PHASE-NOISE, PERIOD-JITTER | proposed, `OPEN`: waiting on #5 |

Ratifying a target does not say that any design meets it.
