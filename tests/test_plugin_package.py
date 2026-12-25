# SPDX-License-Identifier: GPL-3.0-only
"""Verify the ZIP independently of QGIS, local sites and cached map products."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from configparser import ConfigParser
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from tools.package_plugin import ROOT, build


class PluginPackageTests(unittest.TestCase):
    def test_only_distributable_files_and_reproducible_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "muses_vzfu.zip"
            original = build(target).read_bytes()
            self.assertEqual(original, build(target).read_bytes())
            with ZipFile(target) as archive:
                self.assertIsNone(archive.testzip())
                names = archive.namelist()
                self.assertEqual(names, sorted(set(names)))
                for name in names:
                    self.assertTrue(name.startswith("muses_vzfu/"))
                    self.assertFalse({"..", "work", "sites", "__pycache__", "tests"} & set(Path(name).parts))
                    if not name.endswith(".py"):
                        self.assertIn(name, {
                            "muses_vzfu/logo.svg",
                            "muses_vzfu/metadata.txt",
                            "muses_vzfu/LICENSE",
                            "muses_vzfu/runtime/scripts/map_catalog.txt",
                            "muses_vzfu/runtime/scripts/slovakia_overview.geojson",
                        })
                self.assertIn("muses_vzfu/site_dialog.py", names)
                metadata = ConfigParser(interpolation=None)
                metadata.read_string(archive.read("muses_vzfu/metadata.txt").decode("utf-8"))
                icon = metadata["general"]["icon"]
                self.assertEqual(icon, "logo.svg")
                svg = archive.read("muses_vzfu/" + icon)
                self.assertEqual(svg, (ROOT / "plugin/muses_vzfu/logo.svg").read_bytes())
                self.assertEqual(ElementTree.fromstring(svg).tag, "{http://www.w3.org/2000/svg}svg")
                self.assertIn("muses_vzfu/runtime/scripts/layout_engine/rendering/renderer.py", names)
                self.assertEqual(archive.read("muses_vzfu/review_store.py"),
                                 archive.read("muses_vzfu/runtime/scripts/review_store.py"))

    def test_locator_data_and_attribution(self):
        data = json.loads((ROOT / "scripts/slovakia_overview.geojson").read_bytes())
        self.assertIn("GKÚ Bratislava", data["source"]["attribution"])
        self.assertEqual(data["source"]["license"], "CC BY 4.0")
        records = [feature["properties"] for feature in data["features"]]
        self.assertEqual(sum(r["kind"] == "sr" for r in records), 1)
        districts = [r for r in records if r["kind"] == "okres"]
        self.assertEqual(len({r["code"] for r in districts}), 79)
        self.assertEqual({r["date"] for r in districts}, {"2024-12-31", "2026-06-30"})

    def test_extracted_runner_lists_all_stages_outside_checkout(self):
        with tempfile.TemporaryDirectory(prefix="QGIS Žilina ") as tmp:
            folder = Path(tmp)
            with ZipFile(build(folder / "bundle.zip")) as archive:
                archive.extractall(folder)
            runtime = folder / "muses_vzfu/runtime"
            # Keep PYTHONHOME for OSGeo4W, but exclude the checkout and all site packages.
            env = dict(os.environ, PYTHONPATH="", PYTHONIOENCODING="utf-8")
            command = [sys.executable, "-S", str(runtime / "run.py"), "--list"]
            steps = subprocess.check_output(command, cwd=folder, env=env, encoding="utf-8").splitlines()
            self.assertTrue(steps[-1].startswith("projekt "))
            for step in steps:
                scripts = step.rsplit("[", 1)[1].rstrip("]").split(", ")
                for script in scripts:
                    self.assertTrue((runtime / "scripts" / script).is_file(), script)
            for name in ("common.py", "site_cfg.py", "map_catalog.txt", "project_sheets.py", "source_catalog.py",
                         "complete_vupop.py", "complete_soil.py", "completion_report.py",
                         "cadastral.py", "input_cache.py", "zbgis_zones.py",
                         "slovakia_overview.py", "slovakia_overview.geojson"):
                self.assertEqual((runtime / "scripts" / name).read_bytes(), (ROOT / "scripts" / name).read_bytes())
