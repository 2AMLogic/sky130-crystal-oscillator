#!/usr/bin/env bash
# The smoke experiment's records and selftest: fleet-evidence.sh {smoke|rc|selftest}.
# Several simulator points in total, so on a shared dispatch host these run on the
# batch fleet (repo-script-submit.py, one shard per argument), not locally.
set -euo pipefail
cd "$(dirname "$0")/../.."
case "${1:?usage: $0 smoke|rc|selftest}" in
    smoke)
        python3 -m sim.harness.cli run sim/smoke \
            --subset-reason "model smoke test: one nominal point; this is not spec evidence" ;;
    rc)
        python3 -m sim.harness.cli run sim/smoke --corners rc-check \
            --subset-reason "R/C corner selection check: tt MOS, 27 C, 1.8 V; R and C moved one at a time" ;;
    selftest)
        mkdir -p sim/smoke/_selftest
        python3 -m sim.harness.cli selftest sim/smoke --corners tt,ff 2>&1 \
            | tee sim/smoke/_selftest/selftest.txt ;;
    *)
        echo "usage: $0 smoke|rc|selftest" >&2; exit 2 ;;
esac
