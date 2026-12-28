# Fixed, board, or trim (record 2026-12-28-01)

Nominal crystal (C0 1.2 pF, rated C_L 10 pF), same equations and strays as
[`README.md`](README.md). This informs a later choice; it sets no bound.
"Board cost" is the number of capacitors added to the board; no price was
looked up. Board tolerance is **assumed** +/-5 %.

| Option | On-chip MiM area, both pins | Frequency error (ppm) | Board capacitors |
|---|---|---|---|
| Fixed on chip only, 16.9 pF per pin | 20910 um2 | MiM: +14.8 / -13.1. A crystal rated 8 pF: -33; 12 pF: +23. Pad spread on top | 0 |
| Board only, 16.9 pF per pin | 0 | Board tolerance: +6.0 / -5.5. Pad spread on top | 2 |
| Drawn: 8 pF on chip + 9.0 pF board | 9860 um2 | MiM: +6.6 / -6.5; board tolerance: +3.1 / -3.0. Pad spread on top | 2 |
| Drawn + 4-bit trim, 3.9 pF range | 14715 um2, capacitors only | +/-0.9 after calibration (half step) | 2 |

- The area of both unbuilt options is scaled from the drawn capacitor's
  density. The trim figure has no switches, decoder or control, whose area,
  series resistance and off capacitance were not estimated. It also needs a
  production frequency measurement and somewhere to keep the code.
- One on-chip value serves only one rated load; board capacitors let the board
  pick 8, 10 or 12 pF.
- Every error here is small against the draft 100 ppm circuit row, so on these
  numbers trim buys little. That row also has to cover the active circuit,
  which is not measured yet.
