# Fixed, board, or trim (record 2026-12-28-02)

Nominal crystal (C0 1.2 pF, rated C_L 10 pF), same equations and strays as
[`README.md`](README.md). This informs a later choice; it sets no bound.
"Board cost" is the number of capacitors added to the board; no price was
looked up. Board tolerance is **assumed** +/-5 %.

| Option | On-chip MiM area, both pins | Frequency error (ppm) | Board capacitors |
|---|---|---|---|
| Fixed on chip only, 16.9 pF per pin | 20910 um2 | MiM: +14.8 / -13.1. A crystal rated 8 pF: -33; 12 pF: +23. Pad spread on top | 0 |
| Board only, 17.0 pF per pin | 0 | Board tolerance: +6.0 / -5.5. Pad spread on top | 2 |
| Drawn: 8 pF on chip + 9.0 pF board | 9860 um2 | MiM: +6.6 / -6.5; board tolerance: +3.1 / -3.0. Pad spread on top | 2 |
| Drawn + 4-bit trim, 4.8 pF range, 6.8 pF board | 15782 um2, capacitors only | Worst after calibration: 1.2; with board tolerance 1.37 | 2 |

- The area of both unbuilt options is scaled from the drawn capacitor's
  density. The trim figure has no switches, decoder or control, whose area,
  series resistance and off capacitance were not estimated. It also needs a
  production frequency measurement and somewhere to keep the code.
## Trim sweep

Per pin: 8 pF drawn, plus a binary bank of 4.8 pF at nominal MiM (0.32 pF per
step) built from the same MiM, plus a fixed 6.8 pF board capacitor. All 16
codes were evaluated at each MiM corner with the pad swept from 1 to 3 pF (201
points). Frequency error in ppm (`summary.json` has every code at pad 1, 2 and
3 pF):

| MiM | Pad | Code 0 | Code 15 | Best code | Residual at best code |
|---|---|---|---|---|---|
| low | 1 pF | +33.95 | -0.94 | 15 | -0.94 |
| low | 2 pF | +24.33 | -7.35 | 11 | -0.07 |
| low | 3 pF | +15.66 | -13.23 | 7 | +0.81 |
| nom | 1 pF | +24.89 | -10.37 | 10 | -0.30 |
| nom | 2 pF | +16.16 | -16.02 | 7 | -0.57 |
| nom | 3 pF | +8.26 | -21.23 | 4 | -0.83 |
| high | 1 pF | +16.20 | -19.16 | 6 | +0.01 |
| high | 2 pF | +8.30 | -24.13 | 3 | +0.56 |
| high | 3 pF | +1.10 | -28.75 | 0 | +1.10 |

Worst residual over the whole pad range: low 0.95, nom 1.07, high **1.2 ppm**.
The bank covers every corner, with little to spare at the two ends (about 1
ppm, or 0.15 pF). With the board capacitor also 5 % off, the worst is 1.37 ppm.
Not included: switch off and on capacitance and series resistance, the bank's
own top-plate parasitic, bit mismatch, and crystal tolerance. Switch off
capacitance in particular uses up the margin at code 0, so a drawn trim would
need the board value and range chosen again.

- One on-chip value serves only one rated load; board capacitors let the board
  pick 8, 10 or 12 pF.
- Every error here is small against the draft 100 ppm circuit row, so on these
  numbers trim buys little. That row also has to cover the active circuit,
  which is not measured yet.
