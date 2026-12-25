# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Launcher checks that do not require QGIS or downloaded data."""
import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
import run


class RunnerTests(unittest.TestCase):
    def cli(self, entry, *args):
        return subprocess.check_output(
            [sys.executable, str(REPO / entry), *args],
            env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"),
            encoding="utf-8",
        )

    def execute(self, args, results=0, boundary=None):
        with tempfile.TemporaryDirectory() as root:
            config = ModuleType("site_cfg")
            config.ROOT = root
            config.GPKG = str(Path(root) / "fixture.gpkg")
            Path(config.GPKG).touch()
            config.KU = {"nazov": "Modra", "kod": "838039"}
            config.cfg = lambda key: boundary if key == "obvod_shp" else None
            output = io.StringIO()
            with patch.dict(sys.modules, {"site_cfg": config}), patch.dict(os.environ), \
                    patch.object(run.run_checks, "verify_maps", return_value={"incomplete": {}}), \
                    patch.object(run, "run_script") as child, contextlib.redirect_stdout(output):
                if isinstance(results, list):
                    child.side_effect = results
                else:
                    child.return_value = results
                with self.assertRaises(SystemExit) as stopped:
                    run.main(args, language="en")
                return stopped.exception.code, child.call_args_list, output.getvalue()

    def test_both_entry_points_list_the_same_processing_steps(self):
        slovak = self.cli("run.py", "--list").splitlines()
        english = self.cli("run_en.py", "--list").splitlines()
        self.assertEqual([s.split()[0] for s in slovak], [s.split()[0] for s in english])
        self.assertEqual([s[s.index("["):] for s in slovak], [s[s.index("["):] for s in english])
        self.assertIn("download public data", "\n".join(english))

    def test_language_option_overrides_the_entry_point(self):
        self.assertIn("configuration name in sites/", self.cli("run.py", "--lang", "en", "--help"))
        self.assertIn("názov súboru v sites/", self.cli("run_en.py", "--lang", "sk", "--help"))

    def test_selected_steps_share_the_original_scripts_and_propagate_language(self):
        code, calls, output = self.execute(["--site", "modra", "--steps", "muses", "mapy"])
        expected = [s for name, _, scripts in run.STEPS if name in ("muses", "mapy") for s in scripts]
        self.assertEqual(code, 0)
        self.assertEqual([call.args[0] for call in calls], expected)
        self.assertTrue(all(call.args[1]["KP_LANG"] == "en" and call.kwargs["language"] == "en" for call in calls))
        self.assertIn("Area: Modra (838039)", output)
        self.assertIn("Done.", output)

    def test_required_step_failure_stops_subsequent_processing(self):
        code, calls, output = self.execute(["--site", "modra", "--steps", "obvod", "mapy"], results=1)
        self.assertEqual(code, 1)
        self.assertEqual([call.args[0] for call in calls], ["step0_obvod.py"])
        self.assertIn("Processing stopped", output)

    @unittest.skipUnless(os.name == "nt", "Windows QGIS Desktop environment")
    def test_desktop_child_can_find_pyqgis_and_grass(self):
        with tempfile.TemporaryDirectory() as root:
            bindings = Path(root) / "apps/qgis/python"
            (bindings / "qgis").mkdir(parents=True)
            grass = str(Path(root) / "apps/grass/etc/python")
            for existing in (grass, os.pathsep.join([str(bindings), grass])):
                with patch.dict(os.environ, QGIS_ROOT=root, PYTHONPATH=existing):
                    code, calls, _ = self.execute(["--site", "modra", "--steps", "obvod"])
                    self.assertEqual(code, 0)
                    self.assertEqual(calls[0].args[1]["PYTHONPATH"].split(os.pathsep), [str(bindings), grass])
                    self.assertEqual(os.environ["PYTHONPATH"], existing)

    def test_download_failure_stops_dependent_processing(self):
        code, calls, output = self.execute(
            ["--site", "modra", "--steps", "stiahnut", "priprava", "mapy"], results=1
        )
        self.assertEqual(code, 1)
        self.assertEqual([call.args[0] for call in calls], ["fetch.py"])
        self.assertIn("Processing stopped", output)

    def test_bpv_failure_stops_dependent_processing(self):
        code, calls, output = self.execute(
            ["--site", "modra", "--steps", "bpv", "ls", "mapy"], results=1
        )
        self.assertEqual(code, 1)
        self.assertEqual([call.args[0] for call in calls], ["bpv_offset.py"])
        self.assertIn("Processing stopped", output)

    def test_design_failure_stops_dependent_steps(self):
        code, calls, output = self.execute(
            ["--site", "modra", "--steps", "muses", "mapy"], results=[1, 0, 0, 0, 0, 0]
        )
        self.assertEqual(code, 1)
        self.assertEqual([call.args[0] for call in calls], ["build_design.py"])
        self.assertIn("Completed with errors: build_design.py", output)

    def test_supplied_boundary_does_not_mutate_the_step_catalog(self):
        original_names = list(run.NAMES)
        code, calls, _ = self.execute(["--site", "modra"], boundary="boundary.shp")
        self.assertEqual(code, 0)
        self.assertEqual(calls[0].args[0], "step0_obvod.py")
        self.assertEqual(run.NAMES, original_names)
        code, calls, _ = self.execute(["--site", "modra", "--steps", "obvod_ku"], boundary="boundary.shp")
        self.assertEqual(code, 0)
        self.assertEqual(calls[0].args[0], "ku_obvod.py")

    def test_missing_grass_reports_an_english_error(self):
        with tempfile.TemporaryDirectory() as root, patch.object(run, "qgis_root", return_value=root), \
                patch.object(run.shutil, "which", return_value=None):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = run.run_script("@grass ls_grass.py", {}, str(Path(root) / "run.log"), language="en")
            self.assertEqual(code, 1)
            self.assertIn("GRASS was not found", output.getvalue())

    @unittest.skipUnless(os.name == "nt", "GRASS from the QGIS installation via batch files is Windows-only")
    def test_grass_runner_preserves_child_exit_status(self):
        with tempfile.TemporaryDirectory() as root:
            grass_root = Path(root) / "apps" / "grass" / "grass84" / "etc"
            grass_root.mkdir(parents=True)
            for path in (
                Path(root) / "bin" / "grass84.bat",
                Path(root) / "bin" / "o4w_env.bat",
                Path(root) / "bin" / "python3.exe",
                grass_root / "env.bat",
                grass_root / "grass84.py",
            ):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            with patch.object(run, "qgis_root", return_value=root), \
                    patch.object(run.subprocess, "run", return_value=run.subprocess.CompletedProcess([], 17)) as child:
                code = run.run_script("@grass ls_grass.py", {}, str(Path(root) / "run.log"))
            self.assertEqual(code, 17)
            self.assertIn("grass84.py", child.call_args.args[0])
            self.assertTrue(child.call_args.kwargs["shell"])


    @unittest.skipIf(os.name == "nt", "GRASS from PATH as an argument list is the Linux runner")
    def test_linux_grass_runner_uses_path_and_preserves_exit_status(self):
        with tempfile.TemporaryDirectory() as root, patch.object(run, "qgis_root", return_value=root), \
                patch.object(run.shutil, "which", return_value="/usr/bin/grass"), \
                patch.object(run.subprocess, "run", return_value=run.subprocess.CompletedProcess([], 17)) as child:
            code = run.run_script("@grass ls_grass.py", {}, str(Path(root) / "run.log"))
        self.assertEqual(code, 17)
        command = child.call_args.args[0]
        self.assertEqual(command[:5], ["/usr/bin/grass", "--tmp-project", "EPSG:5514", "--exec", "python3"])
        self.assertTrue(command[5].endswith("ls_grass.py"))
        self.assertFalse(child.call_args.kwargs["shell"])

if __name__ == "__main__":
    unittest.main()
