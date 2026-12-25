# SPDX-License-Identifier: GPL-3.0-only
"""Exercise run.py restart boundaries without launching QGIS or contacting providers."""
import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import run
import run_checks
from partial_catalog import SUPPORTED


class WaitingRunTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "ku_828459"
        gpkg = self.root / "data/ku_828459.gpkg"
        gpkg.parent.mkdir(parents=True)
        # A pre-existing design should be backed up once, before the first attempt.
        with contextlib.closing(sqlite3.connect(gpkg)) as db:
            db.execute("CREATE TABLE vm1(kod INTEGER)")
        self.config = self.root / "nastavenia/ku_828459.yaml"
        self.config.parent.mkdir()
        ku = {"nazov": "Krasňany", "kod": "828459"}
        self.config.write_text(json.dumps({"ku": ku, "pracovny_priecinok": ".."}), encoding="utf-8")
        self.settings = SimpleNamespace(ROOT=str(self.root), GPKG=str(gpkg), KU=ku,
                                        SITE={"_path": str(self.config)}, cfg=lambda key, default=None: default)
        self.sequence = 0

    def execute(self, *args, results=None, expected=0):
        self.sequence += 1
        token = f"run_20261225_120000_{self.sequence:06d}"
        self.calls = []
        self.partial = []

        def script(name, env, log, language):
            self.calls.append(name)
            if env.get("KP_AUTO_WITHOUT_VUPOP") == "1":
                self.partial.append(name)
            with open(log, "a", encoding="utf-8") as file:
                file.write(name + "\n")
            if name == "maps_all.py":
                catalog = SUPPORTED if env.get("KP_AUTO_WITHOUT_VUPOP") else run_checks.CATALOG
                for key in catalog:
                    pdf, png, report = run_checks.output_paths(self.root / "mapy", key)
                    for path in (pdf, png, report):
                        path.parent.mkdir(parents=True, exist_ok=True)
                    pdf.write_bytes(b"%PDF-1.6")
                    png.write_bytes(b"\x89PNG\r\n\x1a\n")
                    report.write_text('{"validation":"passed"}', encoding="utf-8")
            return (results or {}).get(name, 0)

        console = io.StringIO()
        with patch.dict(sys.modules, {"site_cfg": self.settings}), patch.dict(os.environ, MUSES_RUN_ID=token), \
                patch.object(run, "run_script", side_effect=script), contextlib.redirect_stdout(console):
            with self.assertRaises(SystemExit) as stopped:
                run.main(["--site", str(self.config), *args])
        self.assertEqual(stopped.exception.code, expected, console.getvalue())
        self.report = self.root / "log" / (token + ".json")
        self.state = json.loads(self.report.read_bytes())
        return token

    def assert_waiting(self, code, step, script):
        self.assertEqual(self.state["status"], "waiting-service")
        self.assertEqual(self.state["retry"], {"code": code, "step": step, "script": script})
        self.assertEqual(self.state["errors"], [script])

    def assert_refused(self, token):
        self.execute("--resume-waiting", token, expected=1)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.state["status"], "failed")
        self.assertNotIn("retry", self.state)

    def test_two_successive_outages_keep_partial_mode_and_completed_work(self):
        first = self.execute(results={"fetch.py": 42, "fetch2.py": 44}, expected=44)
        self.assert_waiting(44, "stiahnut", "fetch2.py")
        self.assertEqual(self.calls, ["ku_obvod.py", "step0_obvod.py", "fetch.py", "fetch2.py"])
        self.assertEqual(self.partial, ["fetch2.py"])
        self.assertEqual(self.state["mode"], "without-vupop")
        backup = self.state["backup"]
        mode = self.root / "data/source_mode.json"
        self.assertFalse(mode.exists())

        second = self.execute("--resume-waiting", first, results={"fetch_wms.py": 45}, expected=45)
        self.assert_waiting(45, "stiahnut", "fetch_wms.py")
        self.assertEqual(self.calls, ["fetch2.py", "fetch_wms.py"])
        self.assertEqual(self.partial, self.calls)
        self.assertEqual(self.state["resumed_from"], first)
        self.assertFalse(mode.exists())

        self.execute("--resume-waiting", second)
        self.assertEqual(self.calls[:3], ["fetch_wms.py", "getimg.py", "osm_protected.py"])
        self.assertEqual(self.calls[-1], "publish_project.py")
        self.assertEqual(self.partial, self.calls)
        self.assertEqual(self.state["status"], "passed")
        self.assertEqual(self.state["resumed_from"], second)
        self.assertEqual(self.state["mode"], "without-vupop")
        self.assertEqual(json.loads(mode.read_bytes())["mode"], "without-vupop")
        self.assertEqual(self.state["maps"]["expected"], 29)
        self.assertEqual(set(self.state["maps"]["complete"]), set(SUPPORTED))
        self.assertEqual(self.state["backup"], backup)
        self.assertEqual(len(list((self.root / "backups").rglob("*.gpkg"))), 1)
        self.assertNotIn("retry", self.state)

    def test_cadastre_retry_preserves_limited_scope(self):
        token = self.execute("--steps", "obvod_ku", "obvod", results={"ku_obvod.py": 43}, expected=43)
        self.assert_waiting(43, "obvod_ku", "ku_obvod.py")
        self.assertEqual(self.calls, ["ku_obvod.py"])
        self.execute("--resume-waiting", token)
        self.assertEqual(self.calls, ["ku_obvod.py", "step0_obvod.py"])
        self.assertEqual(self.partial, [])
        self.assertEqual(self.state["status"], "passed")
        self.assertEqual(self.state["mode"], "full")

    def test_other_acquisition_outages_are_retryable(self):
        for script, code in (("fetch2.py", 43), ("getimg.py", 45), ("osm_protected.py", 46),
                             ("fetch.py", 47), ("fetch_wms.py", 48)):
            with self.subTest(script=script, code=code):
                token = self.execute("--steps", "stiahnut", results={script: code}, expected=code)
                self.assert_waiting(code, "stiahnut", script)
                self.execute("--resume-waiting", token)
                self.assertEqual(self.calls[0], script)
                self.assertEqual(self.calls[-1], "osm_protected.py")
                self.assertEqual(self.state["status"], "passed")

    def test_hard_errors_and_unrelated_exit_codes_never_trigger_retry(self):
        for step, script, code in (("stiahnut", "fetch.py", 1), ("stiahnut", "fetch2.py", 42),
                                   ("stiahnut", "fetch2.py", 45), ("obvod", "step0_obvod.py", 43),
                                   ("priprava", "prep1.py", 44), ("projekt", "publish_project.py", 48)):
            with self.subTest(script=script, code=code):
                token = self.execute("--steps", step, results={script: code}, expected=1)
                self.assertEqual(self.state["status"], "failed")
                self.assertEqual(self.state["errors"], [script])
                self.assertNotIn("retry", self.state)
                self.assert_refused(token)

    def wait_for_dmr(self):
        return self.execute("--steps", "stiahnut", results={"fetch2.py": 44}, expected=44)

    def test_config_edited_in_place(self):
        token = self.wait_for_dmr()
        with self.config.open("a", encoding="utf-8") as file:
            file.write("\n# configuration changed\n")
        self.assert_refused(token)

    def test_newer_run_invalidates_previous_wait(self):
        token = self.wait_for_dmr()
        self.wait_for_dmr()
        self.assert_refused(token)

    def test_inconsistent_resume_records_are_refused(self):
        for change in ({"status": "passed"}, {"status": "failed"}, {"site": "other"},
                       {"mode": "unknown"}, {"retry": None}, {"steps": ["priprava"]},
                       {"scripts": []}, {"errors": ["fetch.py"]},
                       {"scripts": [{"step": "stiahnut", "name": "fetch2.py", "exit": 0}]}):
            with self.subTest(change=change):
                token = self.wait_for_dmr()
                run_checks.write_json(self.report, {**self.state, **change})
                self.assert_refused(token)

    def test_forged_script_and_step_are_checked_even_if_log_entries_agree(self):
        for step, script, code in (("stiahnut", "../other.py", 44), ("priprava", "fetch2.py", 44),
                                   ("stiahnut", "fetch2.py", 45), ("invalid", "fetch2.py", 44)):
            with self.subTest(step=step, script=script, code=code):
                token = self.wait_for_dmr()
                self.state.update(steps=[step], errors=[script], retry=dict(step=step, script=script, code=code),
                                  scripts=[dict(step=step, name=script, exit=code)])
                run_checks.write_json(self.report, self.state)
                self.assert_refused(token)
