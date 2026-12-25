# SPDX-License-Identifier: GPL-3.0-only
"""Integration of staged VÚPOP updates, without the network or a QGIS installation."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import complete_vupop as job
import run_checks as qa
from partial_catalog import SKIPPED, SUPPORTED
from source_catalog import GROUPS, VUPOP_UNAVAILABLE

import run


class CompletionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "uložený výpočet"
        self.cfg = self.root / "nastavenia/ku_816060.yaml"
        self.gpkg = self.root / "data/ku_816060.gpkg"
        self.project = self.root / "ku_816060.qgz"
        self.calls = []
        self.failure = None
        self.skip = None
        for path in (self.cfg, self.gpkg, self.root / job.REPORT):
            path.parent.mkdir(parents=True)
        self.gpkg.write_bytes(b"partial")
        self.cfg.write_text("pracovny_priecinok: ..\n", encoding="utf-8")
        self.site = SimpleNamespace(
            ROOT=str(self.root), GPKG=str(self.gpkg), KU={"nazov": "Herľany", "kod": "816060"},
            SITE={"_path": str(self.cfg), "_slug": self.cfg.stem}, cfg=lambda _: None)
        qa.write_json(self.root / job.SOURCE_MODE, {"mode": "without-vupop"})
        self.export(self.root, SUPPORTED)
        self.report(self.root, True)
        self.before = self.originals()

    def originals(self):
        return {p.relative_to(self.root): (qa.stamp(p), qa.digest(p)) for p in self.root.rglob("*")
                if p.is_file() and p.relative_to(self.root).parts[0] not in ("log", "backups")}

    def export(self, root, catalog):
        for sheet in catalog:
            if sheet == self.skip:
                continue
            pdf, png, report = qa.output_paths(root / "mapy", sheet)
            for path in (pdf, png, report):
                path.parent.mkdir(parents=True, exist_ok=True)
            pdf.write_bytes(b"%PDF-1.6")
            png.write_bytes(b"\x89PNG\r\n\x1a\n")
            qa.write_json(report, {"validation": "passed"})

    def report(self, root, partial):
        mode = "without-vupop" if partial else "completed-vupop"
        outputs = [Path(self.project.name), Path("sprava.md")]
        for rel in outputs:
            (root / rel).write_bytes(mode.encode())
        outputs.extend(job.sheets(SUPPORTED if partial else qa.CATALOG))
        qa.write_json(root / job.REPORT, {
            "mode": mode, "skipped": SKIPPED if partial else {}, "project": self.project.name,
            "reused": [] if partial else SUPPORTED,
            "outputs": {rel.as_posix(): qa.digest(root / rel) for rel in outputs},
        })

    def script(self, name, env, log, language, arguments=()):
        self.calls.append((name, tuple(arguments)))
        self.assertEqual(env["KP_COMPLETE_VUPOP"], "1")
        self.assertNotIn("KP_AUTO_WITHOUT_VUPOP", env)
        if name == self.failure:
            return VUPOP_UNAVAILABLE if name == "fetch.py" else 1
        config = Path(env["KP_SITE"])
        if config == self.cfg:
            self.assertEqual(name, "publish_project.py")
            return 0
        stage = config.parent
        self.assertEqual(stage.parent, self.root.parent)
        self.assertNotEqual(stage, self.root)
        if name == "fetch.py":
            for key in GROUPS["vupop"]:
                raw = stage / f"data/raw/{key}.geojson"
                raw.write_bytes(b"{}")
                qa.write_json(raw.with_suffix(".geojson.source.json"), {"sha256": qa.digest(raw)})
        elif name == "complete_soil.py":
            gpkg = stage / self.gpkg.relative_to(self.root)
            self.assertEqual(gpkg.read_bytes(), b"partial")
            gpkg.write_bytes(b"updated")
            for rel in job.TABLES:
                (stage / rel).write_bytes(b"new")
            qa.write_json(stage / "data/source_qa.json", {})
        elif name == "maps_all.py":
            self.export(stage, [name for name in SKIPPED if not name.startswith("VZFU/")])
        elif name == "maps_vzfu.py":
            self.export(stage, [name for name in SKIPPED if name.startswith("VZFU/")])
        elif name == "publish_project.py":
            self.report(stage, False)
        else:
            self.fail(name)
        return 0

    def execute(self, *args, expected=0):
        self.calls = []
        output = io.StringIO()
        with (
            patch.dict(sys.modules, {"site_cfg": self.site}), patch.dict(os.environ),
            patch.object(run, "run_script", side_effect=self.script), redirect_stdout(output),
            self.assertRaises(SystemExit) as stopped,
        ):
            run.main(["--site", str(self.cfg), *(args or ["--complete-vupop"])])
        self.assertEqual(stopped.exception.code, expected, output.getvalue())
        self.assertFalse(list(self.root.parent.glob(".vupop-*")))
        return json.loads(max((self.root / "log").glob("run_*.json")).read_text(encoding="utf-8"))

    def test_outage_then_ten_only_and_idempotent_retry(self):
        self.failure = "fetch.py"
        self.assertEqual(self.execute(expected=42)["status"], "waiting-vupop")
        self.assertEqual(self.calls, [("fetch.py", tuple(GROUPS["vupop"]))])
        self.assertEqual(self.originals(), self.before)
        self.failure = None
        state = self.execute()
        self.assertEqual(self.calls, [
            ("fetch.py", ("bpej", "veterna_erozia", "lpis")), ("complete_soil.py", ()),
            ("maps_all.py", ("4a", "4b", "4c")),
            ("maps_vzfu.py", ("A2", "A5a", "A5b", "A8a", "A8b", "C2a", "VYS")),
            ("publish_project.py", ()),
        ])
        self.assertEqual(state["mode"], "completed-vupop")
        self.assertEqual(set(state["added_maps"]), set(SKIPPED))
        self.assertEqual(len(state["maps"]["complete"]), 39)
        self.assertEqual(self.gpkg.read_bytes(), b"updated")
        self.assertEqual((Path(state["backup"]) / self.gpkg.relative_to(self.root)).read_bytes(), b"partial")
        after = self.originals()
        for rel in job.sheets(SUPPORTED):
            self.assertEqual(after[rel], self.before[rel])
        for sheet in SKIPPED:
            pdf, png, report = qa.output_paths(Path("mapy"), sheet)
            export = job.read(self.root / report)["export"]
            self.assertEqual((export["pdf_path"], export["png_path"]), (pdf.as_posix(), png.as_posix()))
        self.assertFalse(self.execute()["added_maps"])
        self.assertEqual(self.calls, [])
        self.assertEqual(self.originals(), after)
        self.assertEqual(self.execute("--steps", "projekt")["mode"], "completed-vupop")
        self.assertEqual(self.calls, [("publish_project.py", ())])

    def test_incomplete_render_or_failed_publication_never_replaces_any_results(self):
        self.skip = next(iter(SKIPPED))
        self.assertEqual(self.execute(expected=1)["status"], "failed")
        self.assertNotIn(("publish_project.py", ()), self.calls)
        self.assertEqual(self.originals(), self.before)
        self.skip = None
        self.failure = "publish_project.py"
        self.execute(expected=1)
        self.assertEqual(self.originals(), self.before)

    def test_original_map_integrity_is_checked_before_network_request(self):
        changed = self.root / job.sheets(SUPPORTED)[0]
        changed.write_bytes(b"edited")
        self.execute(expected=1)
        self.assertFalse(self.calls)
        self.assertEqual(changed.read_bytes(), b"edited")

    def test_windows_lock_during_publication_rolls_back_replacements_and_new_files(self):
        replace = Path.replace

        def locked(path, dest):
            if dest == self.root / job.SOURCE_MODE and path.parent.parent.name.startswith(".vupop-"):
                raise PermissionError("locked")
            return replace(path, dest)

        with patch.object(Path, "replace", locked):
            self.assertIn("locked", self.execute(expected=1)["errors"][0])
        self.assertEqual(self.originals(), self.before)
