# smoke

One deck with `nfet_01v8`, `pfet_01v8`, a `res_xhigh_po_0p35` poly resistor, a
`cap_mim_m3_1` capacitor and a `.noise` analysis on a single NFET. It checks
that the pinned sky130 models load through `sim/harness`. It is not the
oscillator and says nothing about it.

From the repo root:

```
python3 -m sim.harness.cli run sim/smoke --no-write          # one point, tt / 27 C / 1.8 V
for s in smoke rc selftest; do ./sim/smoke/fleet-evidence.sh $s; done   # records and selftest
```

The second runs several points; follow the host's rules for where they run.

Resistor and capacitor corners are `<mos>_r<low|nom|high>_c<low|nom|high>`
(`sim/harness/passives.py`); `--corners rc-check` moves each passive alone from
`tt`. The legacy `rescap/` model files have no one-axis variant, so they follow
R and C only when both are at extremes.

## Records

- `records/20261228-202624-fa6f04d.md`: the nominal point. Integrated output
  noise of the single NFET is 6.19e-4 V rms (10 Hz to 100 MHz).
- `records/20261228-202853-fa6f04d.md`: passives moved one at a time. The
  resistor reads 62.5 / 73.5 / 84.6 kohm over R low / nom / high and the
  capacitor 180 / 206 / 234 fF over C low / nom / high; each is unchanged when
  the other axis moves.

`selftest --corners tt,ff` passed on the batch fleet at the same commit (group
`rs-20261228T202347Z`); it writes no record.
