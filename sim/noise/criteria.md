# Noise qualification (issue #5): limits, stated before any run

Committed before the runs it judges. A limit is not changed after its result
is seen; a miss is recorded as a failure.

## Source type under test

Held behavioural source: a sine hash of `floor(time/NT)` (the sibling's
"dense streams", `2AMLogic/gf180-oscillator` at `bae034a`,
`sim/harness/noise.py`). It sets no breakpoints.

## Device noise (one `nfet_01v8`, one `pfet_01v8`, `tt`, 27 °C)

* Bias `|VGS| = 0.9 V`, `|VDS| = 0.9 V` at DC; nfet W/L = 5/0.5 um, pfet
  10/0.5 um; 2 kohm noiseless load.
* Transient output-noise PSD against `.noise` in the bands 10-100 kHz,
  0.1-1 MHz, 1-10 MHz, 10-100 MHz: within +/-1.5 dB in each band (band means of
  power). The raw reading is judged; the hold roll-off is reported beside it.

## Ideal ringing crystal (N fixture motional branch, real Q, ideal amplifier)

* Growth rate with the source enabled differs from the noiseless run at the
  same step settings by no more than 1 % of the noiseless rate, both with the
  source connected to nothing and with it in series with the crystal.
* Planted `S_phi = 2e-12 rad^2/Hz` (-120 dBc/Hz) at 10 kHz: recovered within
  +/-1.5 dB on each of three streams, at each of two steps (T/100 and T/200).
* A noiseless run at the same settings must read at least 10 dB under the plant.
* Halved step: the two steps' mean readings differ by no more than 0.5 dB.
