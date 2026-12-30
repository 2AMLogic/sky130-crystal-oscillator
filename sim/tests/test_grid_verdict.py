"""The grid verdict is the same for a disposable and a recorded run.

Simulation and record writes are mocked; neither ngspice nor the PDK is used.
"""

from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SIM = Path(__file__).resolve().parents[1]
if str(SIM) not in sys.path:
    sys.path.insert(0, str(SIM))

from harness import cli, corners, evidence, runner  # noqa: E402

POINTS = corners.build_grid([corners.CORNERS["tt"]], [27.0], [1.62, 1.8])


def _result(point, status="ok", value=1.0):
    measurements = {"v": value} if status == "ok" else {}
    return runner.PointResult(point, status, measurements)


GOOD = [_result(p) for p in POINTS]
FOREIGN = corners.build_grid([corners.CORNERS["ss"]], [27.0], [1.8])[0]

# name: (requested points, results, record kind, record status, limits pass)
CASES = {
    "pass": (POINTS, GOOD, "corner-matrix", "pass", True),
    "failing limit": (
        POINTS, [GOOD[0], _result(POINTS[1], value=9.0)],
        "corner-matrix", "fail", False),
    "failed worker": (
        POINTS, [GOOD[0], _result(POINTS[1], "error")],
        "corner-matrix", "error", None),
    "missing result": (POINTS, GOOD[:1], "corner-matrix", "error", True),
    "duplicate result": (
        POINTS, GOOD + GOOD[:1], "corner-matrix", "error", True),
    "unexpected result": (
        POINTS, GOOD + [_result(FOREIGN)], "corner-matrix", "error", True),
    "empty grid": ([], [], "corner-matrix", "error", None),
    "characterization": (
        POINTS, GOOD, "characterization", "characterized", True),
    # An error outranks a failing limit, and neither becomes "characterized".
    "missing result and failing limit": (
        POINTS, [_result(POINTS[0], value=9.0)],
        "corner-matrix", "error", False),
    "characterization with failing limit": (
        POINTS, [GOOD[0], _result(POINTS[1], value=9.0)],
        "characterization", "fail", False),
}


class GridVerdictTest(unittest.TestCase):
    def _run(self, points, results, kind, record_id):
        """Exit code and, for a recorded run, the record it wrote."""
        tb = SimpleNamespace(
            experiment="verdict", experiment_dir=Path("/nonexistent/verdict"),
            measure={"v": "v(out)"}, checks={"v": {"max": 2.0}}, claim="",
            nominal_supply_v=1.8, provenance=dict,
            evidence=evidence.BaseExtensions(
                record_kind=kind, data_provenance="simulated"),
        )
        args = SimpleNamespace(jobs=1, num_threads=1, claim="", supersedes="")
        with mock.patch.object(cli, "run_grid", return_value=results), \
                mock.patch.object(cli, "write_netlist_snapshot"), \
                mock.patch.object(cli, "write_record") as write, \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            rc = cli._simulate_and_record(
                args, tb, SimpleNamespace(provenance=dict), points,
                Path("/nonexistent/work"), None,
                cli._dt.datetime.now(cli._dt.timezone.utc), {}, "ngspice", {},
                record_id=record_id,
            )
        return rc, write.call_args.args[0] if record_id else None

    def test_disposable_and_recorded_runs_agree(self):
        for name, (points, results, kind, status, limits) in CASES.items():
            with self.subTest(name):
                disposable, _ = self._run(points, results, kind, None)
                recorded, record = self._run(points, results, kind, "r-01")
                expected = 0 if status in ("pass", "characterized") else 1
                self.assertEqual(disposable, expected)
                self.assertEqual(recorded, expected)
                self.assertEqual(record["status"], status)
                if limits is not None:
                    self.assertIs(record["checks"]["passed"], limits)


if __name__ == "__main__":
    unittest.main()
