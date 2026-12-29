# sim

Testbenches and PVT corner results (ngspice). harness/ carries the generic sim-harness-core scaffold (see harness/README.md). `smoke/` is the model smoke test (see `smoke/README.md`); it says nothing about the oscillator. `pierce/` holds the campaigns and records of the first candidate (see `pierce/README.md`). `noise/` holds the phase-noise and jitter method qualification (see `noise/README.md`); it says nothing about the oscillator's own noise.

## Crystal fixture and measurements

| Module | Holds |
|---|---|
| `harness/bvd.py` | BVD crystal, ideal Pierce stage, closed-form and exact references |
| `harness/fixtures.py` | The nominal (`N`), worst-case (`H`) and pulling-sensitive (`S`) crystals; motional-plane negative resistance |
| `harness/measure.py` | Waveform and sweep extractors |
| `harness/spice.py` | PDK-free behavioural decks and runner |
| `harness/verdicts.py` | Settling screen, halved-step and supply-current rules; interval grading and start-up times |
| `harness/orbit.py` | Periodic orbit by harmonic balance on the crystal branch: settled-value intervals |
| `harness/noise.py` | Held noise source, noise decks and spectrum, phase-noise and jitter estimators |

A transient deck for `verdicts.py` must export the solver-integrated feed
charge (`verdicts.charge_integrator_lines`); exported current samples alias.
Limits and step bounds are arguments: the target table is not ratified.

## Tests

No PDK needed. From the repository root:

```
python3 -m unittest discover -s sim/tests -t sim/tests -v
```

Simulator benches are reported as skipped when ngspice is not on `PATH`; set
`OSC_REQUIRE_NGSPICE=1` to make that a failure.
