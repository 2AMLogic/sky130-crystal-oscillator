"""Regrade record 02 from its archived measurements and identified job receipts."""
import gzip
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "2026-12-31-02"
sys.path.insert(0, str(HERE.parents[1]))

import pvt
import pvt_record as grading


def verify(directory):
    for line in (directory / "SHA256SUMS").read_text().splitlines():
        expected, name = line.split()
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"changed archive input: {directory.name}/{name}")


def job_provenance():
    jobs = {}
    for name in ("orbit.json", "start-n200.json", "start-h100.json"):
        receipt = json.loads((pvt.AC_RECORD / name).read_text())["provenance"]
        environment = {k: receipt[k] for k in pvt.PROVENANCE}
        if jobs.setdefault(receipt["job_id"], environment) != environment:
            raise ValueError(f"conflicting environments for {receipt['job_id']}")
    return jobs


def main(directory=HERE):
    verify(SOURCE)
    verify(pvt.AC_RECORD)
    previous = json.loads((SOURCE / "summary.json").read_text())
    jobs = job_provenance()
    if jobs != previous["job_provenance"]:
        raise ValueError("identified run 1 job environments differ from record 02")
    with gzip.open(SOURCE / "startup-cases.json.gz", "rt") as f:
        measured = json.load(f)
    required, passive = pvt.required_cases()
    cases = {}
    for uid, c in required.items():
        if uid not in measured:
            cases[uid] = grading.grade_case(c, {})
            continue
        case = cases[uid] = measured[uid]
        clock = case["clock"]
        clock["nominal_corrected_error_ppm"] = clock.pop("corrected_error_ppm")
        clock["f_nominal_step_corrected_hz"] = clock.pop("f_step_corrected_hz")
        case["freq_reason"] = "actual solver steps, individual clock periods and qualifying repeat unavailable"
        if c["crystal"] != "S":
            source_job = case["input"]["job_id"]
            case["observed_crystal"] = grading.grade_crystal(clock)
            if jobs.get(source_job) == previous["provenance"]:
                case["verdict"]["CRYSTAL"] = case["observed_crystal"]
            else:
                case["verdict"]["CRYSTAL"] = "incomplete"
                case["crystal_reason"] = "no worker model revision attributable to this start-up job"

    standby = json.loads((SOURCE / "standby-cases.json").read_text())
    for case in standby.values():
        case["observed_checks"] = case["checks"]
        case.update(checks=dict.fromkeys(("clock", "pins"), "incomplete"), verdict="incomplete",
                    reason="archive lacks pre-fall cycle times and sampling coverage of the level windows")

    summary = grading.summarize(required, passive, cases, standby)
    for k in ("provenance", "ac_source", "job_ids"):
        summary[k] = previous[k]
    summary.update(source_record=SOURCE.name, job_provenance=jobs,
                   provenance_basis="Only job_provenance binds a worker environment to a job. "
                                    "Record 01 reports an unattributed fleet environment.")
    pairs = previous["frequency_pairs"]
    for pair in pairs.values():
        for k in ("base_corrected_ppm", "half_corrected_ppm", "corrected_difference_ppm"):
            if k in pair:
                pair["nominal_" + k] = pair.pop(k)
        pair["reason"] += ". Actual solver steps unavailable."
    summary["archived_nominal_step_pairs"] = pairs
    summary["standby_current_comparison"] = grading.standby_current_comparison(standby)

    controls = json.loads((SOURCE / "controls.json").read_text())
    controls.update(grading.synthetic_controls())
    controls["ctl-enabled"]["source"] = "../2026-12-31-02/ctl-enabled.json"
    pvt.run.dump(directory / "controls.json", controls)
    pvt.run.dump(directory / "summary.json", summary)
    pvt.run.dump(directory / "startup-cases.json.gz", measured)
    pvt.run.dump(directory / "standby-cases.json.gz", standby)
    grading.write_coverage(directory / "coverage.csv.gz", required, cases, standby)


if __name__ == "__main__":
    main()
