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
