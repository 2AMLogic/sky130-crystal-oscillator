#!/usr/bin/env bash
# The smoke experiment's records and selftest. Multi-point, so on a shared
# dispatch host this runs on the batch fleet (repo-script-submit.py), not locally.
set -uo pipefail
cd "$(dirname "$0")/../.."
python3 -m sim.harness.cli run sim/smoke \
    --subset-reason "model smoke test: one nominal point; this is not spec evidence" || exit 1
python3 -m sim.harness.cli run sim/smoke --corners rc-check \
    --subset-reason "R/C corner selection check: tt MOS, 27 C, 1.8 V; R and C moved one at a time" || exit 1
mkdir -p sim/smoke/_selftest
python3 -m sim.harness.cli selftest sim/smoke --corners tt,ff 2>&1 | tee sim/smoke/_selftest/selftest.txt
