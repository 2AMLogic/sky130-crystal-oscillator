# Work Log

Chronological record of completed work in this repository, maintained by the Guide role.

Entries are grouped by date, newest first. Each entry references the merged PR or closed issue.

<!-- Maintained automatically by the Guide triage agent. Manual edits are fine but may be overwritten. -->

## Archives

## Entries

### 2027-01-01

- **PR #60**: refactor(sim): reuse measure.crossing_bound in periodic.freq_reading
- **PR #62**: refactor(sim): drop duplicate sim/ path entries in Pierce scripts
- **PR #61**: perf(sim): find high-ESR decay windows by bisection
- **PR #64**: refactor(sim): extract Pierce transient cycle measurements once
- **PR #63**: Reuse verified waveform digests in Pierce window collection
- **Issue #56** (closed): Reuse measure.crossing_bound for the frequency and duty bounds in periodic.py
- **Issue #55** (closed): Remove duplicate sim/ import path entries in four Pierce scripts
- **Issue #46** (closed): Bound high-ESR peak searches by timestamp
- **Issue #39** (closed): Extract Pierce transient cycle measurements once
- **Issue #57** (closed): Reuse verified waveform digests in Pierce window collection
- **Issue #45** (closed): Read Pierce fleet reports once during collection

### 2026-12-31

- **PR #58**: feat(sim): remeasure run 2 oscillator corners
- **PR #53**: sim: run spec run 2 PVT start-up and standby campaign
- **Issue #54** (closed): sim: close the gaps left in spec run 2 (orbits, frequency method, passive conditions)
- **Issue #19** (closed): sim: run the large-signal PVT and standby campaign (spec run 2)

### 2026-12-30

- **Issue #42** (closed): sim: resolve crossing bounds and verify the settled clock windows at typical
- **PR #48**: sim: resolve crossing bounds and verify the settled clock windows at typical
- **Issue #43** (closed): design: MARGIN misses for crystal H at 28-32 MHz with 8 pF load in place
- **PR #47**: design: 64 gain-current units close AC MARGIN at every run 1 condition (#43)
- **Issue #16** (closed): sim: qualify a transient method that meets the halved-step and settled-value rules
- **PR #41**: sim: qualify the Pierce transient method at the typical corner
- **Issue #40** (closed): design: XC1/XC2 use mf=8, so each crystal pin has 1 pF of on-chip load instead of 8 pF (S clock +186 ppm)
- **PR #44**: design: put 8 pF on each crystal pin (XC1/XC2 need m=8) and re-run
- **Issue #13** (closed): Reuse one ngspice batch launcher and error check
- **PR #38**: Share ngspice batch capture and diagnostic checks
- **Issue #32** (closed): Decode binary waveform exports once
- **PR #36**: Decode binary waveform exports once
- **Issue #25** (closed): Share Pierce fleet request generation across campaign commands
- **PR #37**: Share Pierce fleet request generation across campaigns
- **Issue #29** (closed): Reuse the Pierce clock-pulse matcher in the orbit and startup collectors
- **PR #35**: Reuse the Pierce clock-pulse matcher for orbit and startup duty
- **Issue #8** (closed): Share the simulation grid verdict between disposable and recorded runs
- **PR #34**: sim: share the grid verdict between disposable and recorded runs
- **Issue #28** (closed): Return the two 24 MHz batch job receipts and waveforms for #16
- **PR #30**: sim: fleet job receipts and outputs for the 24 MHz typical corner (#28)
- **Issue #18** (closed): sim: run the ten seeded high-ESR transients to finish spec run 1
- **PR #31**: sim: all ten seeded high-ESR transients decay, finishing spec run 1
- **PR #27**: sim: CLK_OUT tail runs for FREQ/DUTY; record refused batch submissions (#16, partial)

### 2026-12-29

- **PR #24**: sim: paired-step periodic orbit of N and H (record 2026-12-29-05, partial #16)
- **PR #23**: sim: spec run 1, small-signal sweep at all 33,750 conditions (#18)
- **PR #22**: sim: settled values from a solved periodic orbit; seeded start-up, S fixture (issue #16)
- **Issue #17** (closed): design: fix the clock-sense stage that sits in triode at 125 C
- **PR #21**: design: fix the clock-sense stage that sat in triode at 125 C
- **Issue #1** (closed): Take the draft target spec through EE and market review
- **PR #9**: spec: target spec and DR-0001 for the 1.8 V crystal oscillator
- **Issue #5** (closed): Establish a trustworthy phase-noise and jitter measurement for a crystal oscillator
- **PR #15**: sim: qualify a transient-noise method on sky130; noise rows stay OPEN (#5)
- **Issue #4** (closed): Design the first Pierce core at 1.8 V and measure its margin at the corners
- **PR #14**: design: first Pierce core at 1.8 V, with headroom and corner margin record

### 2026-12-28

- **Issue #6** (closed): Draw and extract the on-chip load capacitor and budget the crystal pins
- **PR #11**: layout: draw, extract and budget the load capacitor and crystal pin
- **Issue #2** (closed): Run one smoke simulation on sky130 models through sim/harness
- **PR #10**: sim: run a smoke simulation on sky130 models through sim/harness
- **Issue #3** (closed): Port the crystal fixture, negative-resistance sweep and waveform measurements
- **PR #7**: sim: port crystal fixture, negative-resistance sweep and waveform measurements
