# design

Schematics (xschem) and candidate netlists. No xschem drawing exists yet; the
hand-written netlist is the reference.

## Candidate v1: `netlist/pierce_osc.spice`

Subcircuit `pierce_osc`, pins `VDD VSS XIN XOUT EN CLK_OUT`. Core devices only
(`nfet_01v8`, `pfet_01v8`), poly resistors and MIM capacitors. The topology
follows the third circuit of
[`gf180-oscillator`](https://github.com/2AMLogic/gf180-oscillator/tree/bae034a9d32c5af6f27b270c9798ac831cbe4b53/design);
no size is taken from it. Results are in
[`sim/pierce/records/`](../sim/pierce/records/).

| Block | Devices | Role |
|---|---|---|
| Sustaining stage | `XMGAINN` 80 × 10/0.25, `XMGAINP` 64 × 20/1 | NMOS gain device under a PMOS current source with no signal on its gate, so the mean current cannot grow with swing. The source mirrors the gain current 64:1; with 40 units, crystal H missed MARGIN at 28 and 32 MHz ([record 2026-12-30-06](../sim/pierce/records/2026-12-30-06/README.md)) |
| Reference | `XMP1`, `XMP2`, `XMN1` 4 × 6/0.5, `XMN2` 16 × 6/0.5, `XRS` (`res_high_po`), `XMSTART` | Constant-transconductance current, started when `EN` is high |
| Amplitude regulator | `XCA`, `XCD`, `XMDET`, `XMPF`, `XMN4`, `XRQ`, `XCQ`, `XMN5`, `XMPG` | The detector's mean current rises with the `XIN` swing and is subtracted from the current that sets the gain current |
| Feedback and limiter | `XRF` (`res_xhigh_po`), `XMLIM1`, `XMLIM2` | Bias of the pins; backstop across them |
| Load | `XC1`, `XC2`, 8 × 22.2 µm square MIM each | 8 pF per pin, the unit of [`layout/load_cap`](../layout/load_cap/). The instances need `m=8`: the model's `mf` does not multiply capacitance ([record 2026-12-30-04](../sim/pierce/records/2026-12-30-04/README.md)) |
| Clock | `XMSENSN` 3 × 1/0.5, `XMSENSP` 3 × 10/0.5, both AC-coupled from `XIN`; `XMSENSN` biased from `XMNB` 1/0.5 (current from `XMPB3` 10/0.5) and `XMSENSP` from `pg`; output inverter `XMOUTP`, `XMOUTN` | `CLK_OUT`. The two sense devices are three units of `XMNB` and `XMPB3`, so without signal `sense` rests at `nb` with both saturated |
| Disable | `XMCLIN`, `XMCLOUT`, `XMRESET`, `XMRESETG`, `XMSRESET` | `EN` low clamps both crystal pins to `VSS`, turns off the references and holds `CLK_OUT` low |

Local mismatch is partly simulated ([record 2027-01-02-01](../sim/pierce/records/2027-01-02-01/README.md)).

Not done: matched layout, ESD, noise.
