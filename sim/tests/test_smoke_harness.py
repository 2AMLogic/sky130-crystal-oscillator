"""Tests for the sky130 harness settings. None needs a PDK.

Run from the repo root:  python3 -m unittest discover -s sim/tests -t sim/tests

The start-up settings test needs ngspice and the composition-versus-PDK test
needs the PDK; each is reported as skipped when its tool is absent.
"""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SIM = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SIM))

from harness import cli, corners, passives, runner, toolchain  # noqa: E402
from harness import testbench  # noqa: E402
from harness.pdk import Pdk, PdkConfigError, PdkNotFound, find_pdk  # noqa: E402

SMOKE = SIM / "smoke"
MODEL_LIB = "libs.tech/combined/sky130.lib.spice"


def _fake_section(mos: str) -> str:
    return "\n".join([
        f".lib {mos}",
        ".param corner_factor=1",
        f".include continuous/parameters_fet_{mos}.spice",
        ".include continuous/parameters_res_nom.spice",
        ".include continuous/parameters_cap_nom.spice",
        ".include continuous/models_fet.spice",
        ".include rescap/res_typical__cap_typical.spice",
        f".endl {mos}",
    ])


def _fake_pdk(root: Path, revision: str = "open_pdks 0000") -> Pdk:
    variant = root / "sky130A"
    library = variant / MODEL_LIB
    library.parent.mkdir(parents=True)
    library.write_text("\n".join(map(_fake_section, corners.CORNER_SETS["mos"])) + "\n")
    (variant / "SOURCES").write_text(revision + "\n")
    return Pdk(name="sky130", path=variant, variant="sky130A", source="test",
               model_lib_rel=MODEL_LIB)


def _includes(lines: list[str]) -> list[str]:
    return [line.split('"')[1].split("/combined/")[1]
            for line in lines if line.startswith(".include") and "/combined/" in line]


class TempDirTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)


class PinTest(TempDirTest):
    def test_other_pdk_revision_is_refused_before_any_simulation(self):
        pdk = _fake_pdk(self.tmp / "pdk", "open_pdks not-the-pinned-one")
        calls = self.tmp / "calls"
        ngspice = self.tmp / "bin" / "ngspice"
        ngspice.parent.mkdir()
        ngspice.write_text(f'#!/bin/sh\necho "$@" >> "{calls}"\necho "** ngspice-47 :"\n')
        ngspice.chmod(0o755)
        env = {"SKY130_PDK_PATH": str(pdk.path),
               "PATH": f"{ngspice.parent}{os.pathsep}{os.environ['PATH']}"}
        errors = io.StringIO()
        with mock.patch.dict(os.environ, env), contextlib.redirect_stderr(errors), \
                contextlib.redirect_stdout(io.StringIO()):
            status = cli.main(["run", str(SMOKE), "--no-write",
                               "--workdir", str(self.tmp / "work")])
        self.assertEqual(status, 3)
        self.assertIn("not-the-pinned-one", errors.getvalue())
        self.assertEqual(calls.read_text().split(), ["--version"])
        self.assertFalse((self.tmp / "work").exists())

    def test_committed_pins(self):
        pins = toolchain.load_pins(SIM)
        self.assertEqual(set(pins), {"pdk_version", "ngspice_min_major", "python_min"})


class CornerTest(TempDirTest):
    def setUp(self):
        super().setUp()
        self.pdk = _fake_pdk(self.tmp)
        self.tb = testbench.load(SMOKE)

    def deck(self, point) -> str:
        return runner.compose_deck(self.tb, self.pdk, point)

    def test_mos_temperature_supply_grid_is_45_distinct_decks(self):
        points = corners.build_grid(corners.resolve_corners(["mos"]),
                                    corners.DEFAULT_TEMPERATURES_C, corners.supply_points())
        self.assertEqual(len(points), 45)
        self.assertEqual(len({self.deck(p) for p in points}), 45)
        self.assertEqual(len({p.corner_id for p in points}), 45)

    def test_every_mos_r_c_combination_composes_without_duplicates(self):
        seen = set()
        for mos in corners.CORNER_SETS["mos"]:
            for res in passives.LEVELS:
                for cap in passives.LEVELS:
                    name = mos if res == cap == "nom" else f"{mos}_r{res}_c{cap}"
                    (corner,) = corners.resolve_corners([name])
                    deck = self.deck(corners.build_grid([corner], [27], [1.8])[0])
                    lines = deck.splitlines()
                    if res == cap == "nom":
                        self.assertEqual(sum(x.startswith(".lib ") for x in lines), 1)
                    else:
                        self.assertFalse(any(x.startswith(".lib ") for x in lines))
                        found = _includes(lines)
                        self.assertEqual(len(found), len(set(found)))
                        self.assertIn(f"continuous/parameters_fet_{mos}.spice", found)
                        self.assertIn(f"continuous/parameters_res_{res}.spice", found)
                        self.assertIn(f"continuous/parameters_cap_{cap}.spice", found)
                    seen.add(deck)
        self.assertEqual(len(seen), 45)

    def test_legacy_rescap_follows_only_when_both_are_at_extremes(self):
        def rescap(res, cap):
            lines = passives.model_lines(self.pdk, passives.section_name("tt", res, cap))
            return _includes(lines)[-1]

        self.assertEqual(rescap("low", "high"), "rescap/res_low__cap_high.spice")
        self.assertEqual(rescap("low", "nom"), "rescap/res_typical__cap_typical.spice")

    def test_a_swap_that_would_do_nothing_is_an_error(self):
        library = self.pdk.model_lib
        library.write_text(library.read_text().replace("parameters_res_nom", "renamed"))
        with self.assertRaisesRegex(ValueError, "does not include"):
            passives.model_lines(self.pdk, passives.section_name("tt", "low", "nom"))

    def test_sabotage_removes_passive_corners(self):
        sabotaged = corners.sabotage(corners.resolve_corners(["rc-check"]))
        self.assertEqual({c.sections for c in sabotaged}, {("tt",)})


class PointFailureTest(TempDirTest):
    def setUp(self):
        super().setUp()
        self.tb = testbench.load(SMOKE)

    def simulate(self):
        (point,) = corners.build_grid(corners.resolve_corners(["tt"]), [27], [1.8])
        return runner.run_point(self.tb, _fake_pdk(self.tmp / "pdk"), point,
                                self.tmp / "work", timeout_s=7, log_dir=self.tmp / "bundle")

    def test_fatal_diagnostic_fails_even_with_zero_exit_and_all_measurements(self):
        stdout = "\n".join(f"m_{name} = 1" for name in self.tb.measure)
        stderr = "Warning: check input\nError: first failure\nFatal: later failure"
        proc = subprocess.CompletedProcess([], 0, stdout, stderr)
        with mock.patch.object(subprocess, "run", return_value=proc):
            result = self.simulate()
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.message, "Error: first failure")
        self.assertEqual(result.measurements, dict.fromkeys(self.tb.measure, 1.0))
        self.assertEqual((self.tmp / "bundle" / result.log).read_text(), stdout + "\n" + stderr)

    def test_timeout_retains_partial_output_in_evidence_log(self):
        timeout = subprocess.TimeoutExpired("ngspice", 7, output=b"partial stdout\n",
                                            stderr=b"partial stderr")
        with mock.patch.object(subprocess, "run", side_effect=timeout):
            result = self.simulate()
        self.assertEqual(result.status, "error")
        self.assertEqual(result.message, "ngspice timed out after 7s")
        self.assertEqual((self.tmp / "bundle" / result.log).read_text(),
                         "partial stdout\npartial stderr\nTIMEOUT after 7s\n")


class PinnedPdkTest(unittest.TestCase):
    def test_composition_matches_the_pdk_named_sections(self):
        try:
            pdk = find_pdk(SIM)
        except (PdkNotFound, PdkConfigError):
            self.skipTest("no sky130 PDK")
        if pdk.version != toolchain.load_pins(SIM)["pdk_version"]:
            self.skipTest("PDK is not the pinned revision")
        text = pdk.model_lib.read_text()

        def normalise(lines):
            return [" ".join(x.replace(f"{pdk.model_lib.parent}/", "").replace('"', "").split())
                    for x in lines if x.strip() and not x.startswith("*")]

        compared = 0
        for mos in corners.CORNER_SETS["mos"]:
            for res, r in (("low", "l"), ("high", "h")):
                for cap, c in (("low", "l"), ("high", "h")):
                    named = r + c if mos == "tt" else f"{mos}_{r}{c}"
                    if f".lib {named}\n" not in text:
                        continue  # the pinned library has no sf_lh
                    composed = passives.model_lines(
                        pdk, passives.section_name(mos, res, cap))
                    self.assertEqual(normalise(composed),
                                     normalise(passives.library_section(text, named)), named)
                    compared += 1
        self.assertGreaterEqual(compared, 19)


@unittest.skipUnless(shutil.which("ngspice"), "ngspice not installed")
class StartupTest(TempDirTest):
    def test_repo_settings_load_instead_of_the_home_directory_ones(self):
        home = self.tmp / "home"
        home.mkdir()
        (home / ".spiceinit").write_text("set ngbehavior=ps\nset home_marker\n")
        netlist = self.tmp / "r.spice"
        netlist.write_text("V1 a 0 {vdd_val}\nR1 a 0 1k\n")
        tb = testbench.Testbench(
            directory=self.tmp, name="startup", netlist=netlist, description="", claim="",
            netlist_provenance="schematic", nominal_supply_v=1.8, supply_tolerance=0,
            temperatures_c=(27,), corners=("tt",),
            analyses=("op", "echo behavior=$ngbehavior", "echo home=$?home_marker"),
            measure={"v": "v(a)"}, params={}, checks={}, options=())
        point = corners.build_grid(corners.resolve_corners(["tt"]), [27], [1.8])[0]
        pdk = _fake_pdk(self.tmp / "pdk")
        # ngspice opens the includes of every section, not only the one asked for.
        for mos in corners.CORNER_SETS["mos"]:
            for name in _includes(passives.model_lines(pdk, f"{mos}+res=nom+cap=nom")):
                target = pdk.model_lib.parent / name
                target.parent.mkdir(exist_ok=True)
                target.write_text("* empty\n")
        with mock.patch.dict(os.environ, {"HOME": str(home)}):
            result = runner.run_point(tb, pdk, point, self.tmp / "work",
                                      log_dir=self.tmp / "bundle")
        log = (self.tmp / "bundle" / f"{point.corner_id}.log").read_text()
        self.assertEqual(result.status, "ok", log)
        self.assertIn("behavior=hsa", log)
        self.assertIn("home=0", log)
        self.assertEqual((self.tmp / "bundle" / "spiceinit").read_bytes(),
                         (SIM / "spiceinit").read_bytes())


if __name__ == "__main__":
    unittest.main()
