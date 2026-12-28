# Record 2026-12-28-02: load capacitor and crystal pin (issue #6)

**Supersedes [2026-12-28-01](../2026-12-28-01/README.md)**, which is kept
unchanged. Drawing, DRC, extraction and capacitance figures are re-run and the
conclusions on them stand. Review of PR #11 found that:

- 01's trim row claimed +/-0.9 ppm from a 3.9 pF bank that was never swept. It
  cannot reach that: with the 8.956 pF board capacitor, a 3 pF pad and high
  MiM, code 0 is already at -12.4 ppm and higher codes only go lower. See
  [`options.md`](options.md).
- 01's board-only row kept the on-chip capacitor's top-plate parasitic (0.051
  pF) although it has no on-chip capacitor. It is 17.000 pF per board capacitor.
- The pin check compared only the capacitor, so a floating clamp passed. It now
  compares device counts, gate connections, diode polarity and rails.
- The sidewall script rounded a ratio before grading it, and passed a layout
  with no gate. Both are fixed.
- 01's `klt_commit` was copied from the pin, not read from the installed build.
  `tools.json` now records both, and a run from another build is refused.

`run_load_cap.py --check` of 01 needs the runner at commit `c9893e3`.

Numbers are in [`summary.json`](summary.json), recomputed from the reports in
this directory by `run_load_cap.py --check`. Tool versions are in
[`tools.json`](tools.json): klt 0.10.14 (`06e558f`), KLayout 0.30.12, Magic
8.3.683, ngspice 47, open_pdks `f6eeac7`. These are layout and model results,
not silicon data. No LVS was run and nothing here is post-layout simulation of
an oscillator. No spec bound is changed.

The fixed-or-board-or-trim comparison is in [`options.md`](options.md).

## Value

Equal legs, no direct capacitance across the crystal, so
`C_L = C_leg / 2`, and per pin

    C_leg = C_mim + C_top_par + C_ext + C_pad + C_board + C_int

Assumed: `C_pad` 2 pF (1 to 3, pad and ESD), `C_board` 0.5 pF, `C_int` 0.5 pF
(gate, clamps, wiring). `C_ext` is a fixed board capacitor.

The on-chip part must leave `C_ext >= 0` for the smallest rated load with the
largest pad: `C_mim <= 2*8 - 3 - 0.5 - 0.5 = 12 pF`. **The stated value is
8 pF**, which stays under 12 pF at the high corner too (8.99 pF). The drawn
capacitor is 7.99 pF at the nominal corner. For a 10 pF crystal this leaves
`C_ext` = 8.96 pF; for 12 pF, 12.96 pF.

## Drawn capacitor, per level

Eight square 22.2 um units in two rows of four, in parallel, over one
continuous bottom plate. 22.2 um is under the PDK generator's 30 um plate
limit, gives 8 pF with a whole number of units in a 2:1 outline, and keeps the
effect of the corner plate-size term (`sw_cap_mim_dw`, +/-95 nm) below 1 %.

| | met3 level (`capm`) | met4 level (`cap2m`) |
|---|---|---|
| Plate area, 8 units | 3943 um2 | 3943 um2 |
| Drawn outline (bottom plate, straps, tab) | 99.4 x 49.6 = 4930 um2 | same |
| Model capacitance low / nom / high | 7.053 / 7.992 / 8.987 pF (-11.8 % / +12.4 %) | same |
| `klt extract` device | 8 x `..._cap_mim`, total 8.020 pF (adds a perimeter term) | 8 x `..._cap_mim_m4`, 8.020 pF |
| Magic device | `sky130_fd_pr__cap_mim_m3_1` | `..._m3_2` |
| Bottom plate to substrate, klt (nom) | 66.0 fF | 47.3 fF |
| Bottom plate to substrate, Magic lrlc / nom / hrhc | 67.2 / 79.1 / 99.2 fF | 55.4 / 62.7 / 75.7 fF |
| Top plate to substrate, klt (nom) | 51.4 fF | 57.2 fF |
| Top plate to substrate, Magic (all three) | 0 | 0 |
| Extra plate-to-plate, Magic lrlc / nom / hrhc | 79 / 99 / 154 fF | 115 / 148 / 221 fF |
| Under the bottom plate | nothing drawn: oxide and substrate (met1, met2 empty) | nothing drawn (met1 to met3 empty) |

**The bottom plate faces ground** (`VSS`) and the top plate faces the crystal
pin, so the larger, always-present bottom-plate parasitic is shorted out. The
pin cell draws it that way.

The two extractors disagree about the top plate, and neither is taken as
truth. klt charges the top straps to substrate although the bottom plate lies
between. Magic reports no top-plate term, but adds strap-to-bottom-plate
capacitance although the top plate lies between. The budget uses the larger
top-plate figure. Magic's extra plate-to-plate term, if real, would be 0.1 pF
(about 1.4 ppm), absorbed by the board capacitor.

Stacking both levels on one footprint would roughly halve the area. It was not
drawn or checked.

## Frequency across the MiM spread

    f_s = 24 MHz / sqrt(1 + C_m/(C0 + C_L_rated))
    f_L = f_s sqrt(1 + C_m/(C0 + C_leg/2))
    ppm = 1e6 (f_L / 24 MHz - 1)

`C_m` = 3.4 fF. `C_ext` is solved at nominal MiM and pad, then held.

| Crystal | MiM low | MiM high | Pad 1 pF / 3 pF | MiM and pad together |
|---|---|---|---|---|
| N: 20 ohm, C0 1.2 pF, C_L 10 pF | +6.6 ppm | -6.5 ppm | +7.1 / -6.5 ppm | -12.4 to +14.4 ppm |
| H: 60 ohm, C0 5.0 pF, C_L 12 pF | +2.8 ppm | -2.8 ppm | +3.0 / -2.9 ppm | -5.5 to +6.0 ppm |

ESR does not enter the lossless frequency; H differs through `C0` and `C_L`.
Both MiM levels give the same figures. Board capacitor and crystal tolerance,
temperature, and active-circuit pulling are not included.

## DRC

| Cell | klt curated `sky130` | PDK `sky130A_mr.drc` (feol, beol, offgrid) |
|---|---|---|
| `cap_m3`, `cap_m4`, `pin_xin` | 0 violations (`clean_partial`) | 0 violations (klt status `coverage_unknown`, exit 4) |
| `drc_control` (planted) | 8, incl. `capm`/`capm2` width, space, via enclosure | 8, incl. `capm.1/2a/4`, `cap2m.1/2a/4` |

The PDK deck's MiM rules are in its FEOL block, which is off by default;
`feol=1` turns them on and the planted control shows they ran on both levels.
`coverage_unknown` is klt's statement that it cannot tell which rules a native
deck applied to a clean stream; the control is the evidence used here. PDK
antenna rules are not in this deck.

**Curated deck, MiM rules it does not check** (from `coverage.unmodeled_rules`,
full list in `summary.json` under `drc.curated_unmodeled_rules`): `capm.10`,
`capm.11`, `capm.2b`, `capm.2b_a`, `capm.3 (sky130A.lydrc)`,
`capm.4 (sky130A.lydrc)`, `capm.5 (sky130A.lydrc)`, `capm.6`, `capm.7`,
`capm.8`, `cap2m.11`, `cap2m.2b`, `cap2m.2b_a`, `cap2m.3`. It also checks no
latch-up tap distance and no implant enclosure. The `sky130A.lydrc` variants
were not run.

## Pin connection and antenna check

`pin_xin` is `XIN`: the met3-level capacitor, an nfet gate (W = 4 x 2.5 um,
L = 0.15 um), a pfet gate (W = 8 x 2.5 um, L = 0.15 um), and two 2 x 2 um
clamp diodes (to `VSS` and to `VDD`). Total gate area 4.5 um2. These sizes are
**assumptions**, chosen no larger than the amplifier is likely to need;
re-check once issue #4 has sizes. FET sources, drains and bodies are not
wired. It extracts with the capacitor between `XIN` and `VSS`.

Three checkers, because no single one grades every level:

| Level | Sidewall script (ratio / limit) | `klt erc` (ratio / limit) | Magic `antennacheck` |
|---|---|---|---|
| poly | 4.35 / 50 | not graded | no violation (does not flag poly) |
| licon1 (cut) | 0.02 / 3 | - | no violation |
| li1 | 0.11 / 75 | 3.55 / 75 | no violation (flags only above 400) |
| mcon (cut) | 0.02 / 3 | - | no violation |
| met1 | 12.34 / 400 | 8.83 / 400 | no violation |
| via1 (cut) | 0.01 / 6 | - | no violation |
| met2 | 0.22 / 400 | 8.94 / 400 | no violation |
| via2 (cut) | 0.01 / 6 | - | no violation |
| met3 | 0.50 / 400 | 9.05 / 400 | no violation |
| via3 (cut) | 0.01 / 6 | - | no violation |
| met4 | 238.16 / 400 | 113.45 / 400 | no violation |

- **Sidewall script** (`antenna_sidewall.py`): perimeter x film thickness /
  gate area per level, cut area / gate area for cuts. Limits and thicknesses:
  SkyWater `table-Ie-antenna-rules-s8p.csv` at `google/skywater-pdk`
  `7198cf647113`, "without diode" column. No diode credit. It is this repo's
  own script, not a foundry checker.
- **`klt erc --pdk sky130`**: cumulative drawn area / gate area, no diode
  credit. li1/met1/met2 limits from klt's table (same source repository);
  met3/met4 = 400 from `../../erc-antenna-spec.json`.
- **Magic**: the PDK's `sky130A.tech` (`model partial`; li 75, m1-m5 400,
  poly 50 as written).

Controls (`pin_control_<level>`: no clamps, an oversized comb of one level on
the pin): the sidewall script flags all six conductor levels, `klt erc` flags
li1 to met4, Magic flags li1 to met4. The cut levels have no control. met5 is
not used by the pin here. The met4 margin covers this cell only: longer routing
to a pad must be re-checked.

## klt gaps

- [klayout-tools#11774](https://github.com/2AMLogic/klayout-tools/issues/11774): `klt erc` cannot grade the poly antenna rule.
- [klayout-tools#11775](https://github.com/2AMLogic/klayout-tools/issues/11775): `gen cap_array` has no upper-level-only or two-row bank on sky130.
