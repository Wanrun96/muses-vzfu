# SPDX-License-Identifier: GPL-3.0-only
"""Integration of downloader status, restart semantics and the selected sheet catalog."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import run
import run_checks
from partial_catalog import SKIPPED, SUPPORTED
from source_catalog import VUPOP_UNAVAILABLE


class AutomaticOutageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.gpkg = self.root / "data/ku_828459.gpkg"
        self.gpkg.parent.mkdir()
        self.gpkg.touch()
        self.settings = SimpleNamespace(
            ROOT=str(self.root), GPKG=str(self.gpkg), KU={"nazov": "Krasňany", "kod": "828459"},
            cfg=lambda k: "obvod.gpkg" if k == "obvod_shp" else None,
        )
        self.results = {"fetch.py": VUPOP_UNAVAILABLE}
        self.missing = None
        self.maps = self.root / "mapy"

    def export(self, key):
        pdf, png, report = run_checks.output_paths(self.maps, key)
        for path in (pdf, png, report):
            path.parent.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(b"%PDF-1.6")
        png.write_bytes(b"\x89PNG\r\n\x1a\n")
        report.write_text('{"validation": "passed"}', encoding="utf-8")

    def execute(self, *args, exit_code=0):
        self.calls = {}

        def script(name, env, log, language):
            self.calls[name] = dict(env)
            if name == "maps_all.py":
                catalog = SUPPORTED if env.get("KP_AUTO_WITHOUT_VUPOP") else run_checks.CATALOG
                for key in catalog:
                    if key != self.missing:
                        self.export(key)
            return self.results.get(name, 0)

        output = io.StringIO()
        with patch.dict(sys.modules, {"site_cfg": self.settings}), patch.dict(os.environ), \
                patch.object(run, "run_script", side_effect=script), contextlib.redirect_stdout(output):
            with self.assertRaises(SystemExit) as stopped:
                run.main(["--site", "ku_828459", *args])
        self.assertEqual(stopped.exception.code, exit_code, output.getvalue())
        report = max((self.root / "log").glob("run_*.json"))
        return json.loads(report.read_text(encoding="utf-8"))

    def test_outage_export_resume_and_recovery(self):
        old = next(iter(SKIPPED))
        self.export(old)
        state = self.execute()
        self.assertEqual(state["status"], "passed")
        self.assertEqual(state["mode"], "without-vupop")
        self.assertEqual(state["maps"]["expected"], 29)
        self.assertEqual(set(state["maps"]["complete"]), set(SUPPORTED))
        self.assertEqual(state["skipped_maps"], SKIPPED)
        self.assertEqual(self.calls["fetch.py"]["KP_ALLOW_VUPOP_FALLBACK"], "1")
        self.assertNotIn("KP_AUTO_WITHOUT_VUPOP", self.calls["fetch.py"])
        for name in ("fetch2.py", "prep1.py", "build_vm1.py", "build_design.py", "build_vzfu.py",
                     "maps_all.py", "maps_vzfu.py", "publish_project.py"):
            self.assertEqual(self.calls[name]["KP_AUTO_WITHOUT_VUPOP"], "1")
        self.assertFalse((self.maps / (old + ".pdf")).exists())
        self.assertEqual(len(list((self.root / "backups").rglob("*.pdf"))), 1)
        self.assertEqual(len(list(self.maps.rglob("*.pdf"))), 29)

        state = self.execute("--from", "muses")
        self.assertEqual(state["mode"], "without-vupop")
        self.assertNotIn("fetch.py", self.calls)
        self.assertEqual(self.calls["publish_project.py"]["KP_AUTO_WITHOUT_VUPOP"], "1")

        self.results.clear()
        state = self.execute()
        self.assertEqual(state["mode"], "full")
        self.assertEqual(state["maps"]["expected"], 39)
        self.assertNotIn("KP_AUTO_WITHOUT_VUPOP", self.calls["publish_project.py"])
        self.assertEqual(self.execute("--steps", "projekt")["mode"], "full")

    def test_outage_is_not_permission_to_ignore_other_errors(self):
        self.results["fetch2.py"] = VUPOP_UNAVAILABLE
        state = self.execute(exit_code=1)
        self.assertEqual(state["errors"], ["fetch2.py"])
        self.assertNotIn("maps_all.py", self.calls)
        self.assertFalse((self.root / "data/source_mode.json").exists())

    def test_stale_supported_sheet_still_fails(self):
        self.missing = SUPPORTED[0]
        self.export(self.missing)
        state = self.execute(exit_code=1)
        self.assertIn(self.missing, state["maps"]["incomplete"])
        self.assertEqual(state["errors"], ["mapy 28/29"])
        self.assertNotIn("publish_project.py", self.calls)

    def test_source_manifest_excludes_only_unused_soil_files(self):
        raw = self.root / "data/raw"
        raw.mkdir()
        meta = raw / "lpis.geojson.source.json"
        meta.write_text("invalid", encoding="utf-8")
        self.assertEqual(run_checks.input_manifest(self.root, without_vupop=True), {})
        with self.assertRaises(ValueError):
            run_checks.input_manifest(self.root)
        meta.rename(raw / "geologia50.geojson.source.json")
        with self.assertRaises(ValueError):
            run_checks.input_manifest(self.root, without_vupop=True)
