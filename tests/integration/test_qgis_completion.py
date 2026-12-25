# SPDX-License-Identifier: GPL-3.0-only
"""Drive the installed completion controls with Qt signals but no calculation or download."""
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

from tests.integration.qgis_support import require_qgis_site


class CompletionDockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_qgis_site()
        from partial_catalog import SKIPPED
        from run_checks import CATALOG

        from tools.package_plugin import build

        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        with ZipFile(build(folder / "plugin.zip")) as package:
            package.extractall(folder)
        # A separate module name avoids reusing the ZIP imported by other plugin tests.
        (folder / "muses_vzfu").rename(folder / "completion_dock")
        with patch.object(sys, "path", [str(folder), *sys.path]):
            from completion_dock import auto_retry, panel

        cls.panel = panel
        cls.auto_retry = auto_retry
        cls.skipped = SKIPPED
        cls.catalog = CATALOG

    def setUp(self):
        from qgis.PyQt.QtCore import QProcess
        from qgis.PyQt.QtWidgets import QMainWindow

        class RecordedProcess(QProcess):
            output = b""

            def start(self, program, args):
                self.args = args

            def readAllStandardOutput(self):
                output, self.output = self.output, b""
                return output

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        profile = patch.dict(os.environ, {"MUSES_RETRY_PROFILE": tmp.name})
        profile.start()
        self.addCleanup(profile.stop)
        self.site = self.panel.create_site({
            "ku": {"nazov": "Herľany", "kod": "816060", "obec": "Herľany",
                   "okres": "Košice-okolie", "kraj": "Košický"},
            "autor": "Test", "datum": "12/2026", "datum_text": "december 2026", "rok": "2026",
        }, Path(tmp.name))
        self.root = self.site.parents[1]
        self.project_path = self.root / (self.site.stem + ".qgz")
        self.project_path.touch()
        (self.root / "data").mkdir()
        (self.root / "tabulky").mkdir()
        self.project = Mock()
        self.project.fileName.return_value = ""
        self.project.mapLayers.return_value = {}
        self.project.isDirty.return_value = False
        project_api = Mock()
        project_api.instance.return_value = self.project
        overrides = patch.multiple(self.panel, QgsProject=project_api, QProcess=RecordedProcess)
        overrides.start()
        self.addCleanup(overrides.stop)
        automatic = patch.object(self.auto_retry, "QProcess", RecordedProcess)
        automatic.start()
        self.addCleanup(automatic.stop)
        self.iface = Mock()
        self.iface.mainWindow.return_value = QMainWindow()
        self.dock = self.panel.Plugin(self.iface)
        self.dock.initGui()
        self.dock.show()
        self.addCleanup(lambda: self.dock.unload())
        self.write_report("without-vupop", self.skipped)
        self.dock.load_site(self.site)
        self.dock.job.setCurrentText(self.panel.BOUNDARY_JOB)

    def write_report(self, mode, skipped):
        report = {"project": self.project_path.name, "mode": mode, "skipped": skipped, "notes": [], "issues": []}
        report["outputs"] = {}
        for sheet in self.catalog:
            if sheet in skipped:
                continue
            name = f"mapy/{sheet}.pdf"
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"%PDF-1.6\n%%EOF\n")
            report["outputs"][name] = "fixture"
        (self.root / "tabulky/project_qa.json").write_text(json.dumps(report), encoding="utf-8")
        (self.root / "data/source_mode.json").write_text(json.dumps({"mode": mode}), encoding="utf-8")

    def start_completion(self):
        self.assertFalse(self.dock.complete_button.isHidden())
        self.assertTrue(self.dock.complete_button.isEnabled())
        self.dock.complete_button.click()
        child = self.dock.process
        self.assertIsNotNone(child, self.dock.log.toPlainText())
        self.assertEqual(child.args[1:], ["--site", str(self.site), "--complete-vupop"])
        self.assertFalse(self.dock.run_button.isEnabled())
        self.assertFalse(self.dock.complete_button.isEnabled())
        return child

    def finish(self, child, code):
        child.finished.emit(code, child.ExitStatus.NormalExit)
        self.assertIsNone(self.dock.process)
        self.assertTrue(self.dock.run_button.isEnabled())

    def poll(self, service=42):
        auto = self.dock.auto
        job = auto.store.get(self.site)
        self.assertEqual(job["code"], service)
        auto.store.put(self.site, dict(job, due=0))
        auto.timer.timeout.emit()
        probe = auto.probe
        self.assertIsNotNone(probe)
        script = self.panel.RUNTIME / "scripts/probe_services.py"
        self.assertTrue(script.is_file())
        self.assertEqual(probe.args, ["-s", str(script), str(service)])
        self.assertIsNone(auto.worker)
        return probe

    def signal_probe(self, result=0, service=42):
        probe = self.poll(service)
        probe.finished.emit(result, probe.ExitStatus.NormalExit)
        self.assertIsNone(self.dock.auto.probe)
        return self.dock.auto.worker

    def finish_automatic(self, worker, mode="completed-vupop"):
        auto = self.dock.auto
        self.assertEqual(worker.processEnvironment().value("MUSES_RUN_ID"), auto.token)
        if mode == "completed-vupop":
            self.write_report(mode, {})
        path = self.root / "log" / (auto.token + ".json")
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"site": str(self.site), "mode": mode, "status": "passed"}), encoding="utf-8")
        worker.finished.emit(0, worker.ExitStatus.NormalExit)
        self.assertIsNone(auto.worker)
        self.assertIsNone(auto.lock)
        self.assertIsNone(auto.store.get(self.site))

    def test_automatic_outage_then_completion(self):
        auto = self.dock.auto
        self.assertTrue(self.dock.auto_check.isChecked())
        self.assertIsNone(self.signal_probe(1))
        self.assertIn("note", auto.store.get(self.site))
        auto.timer.timeout.emit()
        self.assertIsNone(auto.probe)  # Not yet due again.
        worker = self.signal_probe()
        self.assertEqual(worker.args[1:], ["--site", str(self.site), "--complete-vupop"])
        self.assertFalse(self.dock.auto_check.isEnabled())
        self.assertFalse(self.dock.run_button.isEnabled())
        worker.output = b"VUPop ok\n"
        worker.readyReadStandardOutput.emit()
        self.assertIn("VUPop ok", self.dock.log.toPlainText())
        self.finish_automatic(worker)
        self.assertTrue(self.dock.complete_button.isHidden())
        self.assertTrue(self.dock.run_button.isEnabled())
        self.assertIn("39", self.dock.status.text())
        self.iface.addProject.assert_not_called()

    def test_auto_queue_survives_restart_without_opening_dock(self):
        self.assertIsNone(self.signal_probe(1))
        self.dock.unload()
        self.dock = self.panel.Plugin(self.iface)
        self.dock.initGui()
        self.assertIsNone(self.dock.dock)
        worker = self.signal_probe()
        self.assertEqual(worker.args[1:], ["--site", str(self.site), "--complete-vupop"])
        self.finish_automatic(worker)
        self.assertIsNone(self.dock.dock)
        self.iface.addProject.assert_not_called()

    def test_opt_out_during_probe_stops_even_a_positive_response(self):
        probe = self.poll()
        self.dock.auto_check.click()
        probe.finished.emit(0, probe.ExitStatus.NormalExit)
        auto = self.dock.auto
        self.assertIsNone(auto.worker)
        self.assertIsNone(auto.lock)
        self.assertFalse(auto.store.get(self.site)["enabled"])
        self.dock.load_site(self.site)
        self.assertFalse(self.dock.auto_check.isChecked())
        auto.timer.timeout.emit()
        self.assertIsNone(auto.probe)
        self.iface.newProject.assert_not_called()

    def test_automatic_waits_for_unsaved_work_and_editable_layers(self):
        self.project.fileName.return_value = str(self.project_path)
        layer = Mock()
        self.project.mapLayers.return_value = {"edit": layer}
        for dirty, editable in ((True, False), (False, True)):
            with self.subTest(dirty=dirty, editable=editable):
                self.project.isDirty.return_value = dirty
                layer.isEditable.return_value = editable
                self.assertIsNone(self.signal_probe())
                self.assertIn("note", self.dock.auto.store.get(self.site))
                self.assertIsNone(self.dock.auto.lock)
                self.iface.newProject.assert_not_called()
                self.iface.addProject.assert_not_called()

    def test_declined_close_and_new_canvas_are_respected(self):
        self.project.fileName.return_value = str(self.project_path)
        self.iface.newProject.return_value = False
        self.assertIsNone(self.signal_probe())
        self.iface.newProject.assert_called_once_with(False)
        self.assertIsNone(self.dock.auto.lock)

        def close(_prompt):
            self.project.fileName.return_value = ""
            return True

        self.iface.newProject.side_effect = close
        worker = self.signal_probe()
        self.assertEqual(self.dock.auto.restore, str(self.project_path))
        self.project.fileName.return_value = str(self.root / "unrelated.qgz")
        self.finish_automatic(worker)
        self.iface.addProject.assert_not_called()

    def test_hard_failure_pauses_the_queue(self):
        worker = self.signal_probe()
        worker.finished.emit(1, worker.ExitStatus.NormalExit)
        auto = self.dock.auto
        job = auto.store.get(self.site)
        self.assertTrue(job["paused"])
        self.assertIsNone(auto.lock)
        auto.store.put(self.site, dict(job, due=0))
        auto.timer.timeout.emit()
        self.assertIsNone(auto.probe)
        self.assertIsNone(auto.worker)
        self.assertTrue(self.dock.run_button.isEnabled())

    def test_missing_new_report_blocks_previous_vupop_job(self):
        self.dock.run_button.click()
        self.finish(self.dock.process, 43)
        job = self.dock.auto.store.get(self.site)
        self.assertTrue(job["paused"])
        self.dock.auto.timer.timeout.emit()
        self.assertIsNone(self.dock.auto.probe)

    def manual_cadastre_outage(self):
        self.dock.run_button.click()
        child = self.dock.process
        self.assertIn("--steps", child.args)
        token = child.processEnvironment().value("MUSES_RUN_ID")
        path = self.root / "log" / (token + ".json")
        path.parent.mkdir(exist_ok=True)
        state = {"site": str(self.site), "mode": "full", "status": "waiting-service",
                 "configuration": {"path": str(self.site), "sha256": hashlib.sha256(self.site.read_bytes()).hexdigest(),
                                   "derived_boundary": True},
                 "steps": ["obvod_ku", "obvod"], "errors": ["ku_obvod.py"],
                 "scripts": [{"step": "obvod_ku", "name": "ku_obvod.py", "exit": 43}],
                 "retry": {"step": "obvod_ku", "script": "ku_obvod.py", "code": 43}}
        path.write_text(json.dumps(state), encoding="utf-8")
        self.finish(child, 43)
        self.assertEqual(self.dock.auto.store.get(self.site)["run"], token)
        return path

    def test_automatic_retry_of_manual_download_uses_only_saved_scope(self):
        path = self.manual_cadastre_outage()
        worker = self.signal_probe(service=43)
        self.assertEqual(worker.args[1:], ["--site", str(self.site), "--resume-waiting", path.stem])
        self.finish_automatic(worker, "full")

    def test_automatic_retry_blocks_a_changed_run_report(self):
        path = self.manual_cadastre_outage()
        path.write_text('{"status":"passed"}', encoding="utf-8")
        self.assertIsNone(self.signal_probe(service=43))
        self.assertIn("paused", self.dock.auto.store.get(self.site))
        self.assertIsNone(self.dock.auto.lock)

    def test_open_project_is_detected_on_show(self):
        self.project.fileName.return_value = str(self.project_path)
        dock = self.panel.Plugin(self.iface)
        dock.initGui()
        dock.show()
        self.addCleanup(dock.unload)
        self.assertEqual(dock.site, self.site)
        self.assertFalse(dock.complete_button.isHidden())

    def test_follow_project_changes_but_keep_explicit_choice_on_same_canvas(self):
        config, _ = self.panel.read_site(self.site)
        other = self.panel.create_site(config, self.root.parent)
        preview = other.parents[1] / "podklady.qgz"
        preview.touch()
        project_read = self.iface.projectRead.connect.call_args.args[0]
        self.project.fileName.return_value = str(preview)
        project_read()
        self.assertEqual(self.dock.site, other)
        self.assertTrue(self.dock.complete_button.isHidden())
        self.dock.load_site(self.site)
        self.dock.show()
        self.assertEqual(self.dock.site, self.site)
        self.finish(self.start_completion(), 42)
        self.assertEqual(self.dock.site, self.site)
        final = preview.with_name(other.stem + ".qgz")
        final.touch()
        self.project.fileName.return_value = str(final)
        project_read()
        self.assertEqual(self.dock.site, other)
        self.project.fileName.return_value = ""
        self.iface.newProjectCreated.connect.call_args.args[0]()
        self.assertEqual(self.dock.site, other)

    def test_switch_during_calculation_follows_new_project_only_after_exit(self):
        config, _ = self.panel.read_site(self.site)
        other = self.panel.create_site(config, self.root.parent)
        preview = other.parents[1] / "podklady.qgz"
        preview.touch()
        child = self.start_with_open_project()
        self.project.fileName.return_value = str(preview)
        self.iface.projectRead.connect.call_args.args[0]()
        self.assertEqual(self.dock.site, self.site)
        self.finish(child, 0)
        self.iface.addProject.assert_not_called()
        self.assertEqual(self.dock.site, other)

    def test_automatic_boundary_source_is_visible_in_dock_and_both_failures_explained(self):
        self.assertFalse(self.dock.logo.pixmap().isNull())
        self.dock.run_button.click()
        self.finish(self.dock.process, 43)
        self.assertIn("WFS", self.dock.status.text())
        self.assertIn("ZBGIS", self.dock.status.text())
        self.dock.run_button.click()
        self.assertNotIn("--zbgis-boundary", self.dock.process.args)
        record = {"kod": "874132", "label": "ZBGIS · GKÚ Bratislava · 2026-06-30"}
        (self.root / "data/hranica_zdroj.json").write_text(json.dumps(record), encoding="utf-8")
        self.dock.refresh()
        self.assertNotIn(record["label"], self.dock.info.text())
        record["kod"] = "816060"
        (self.root / "data/hranica_zdroj.json").write_text(json.dumps(record), encoding="utf-8")
        self.finish(self.dock.process, 0)
        self.assertIn(record["label"], self.dock.info.text())

    def test_completion_requires_a_matching_partial_report(self):
        self.assertFalse(self.dock.complete_button.isHidden())
        missing_one = dict(self.skipped)
        missing_one.popitem()
        for mode, skipped in (("without-vupop", missing_one), ("full", self.skipped), ("completed-vupop", {})):
            with self.subTest(mode=mode):
                self.write_report(mode, skipped)
                self.dock.refresh()
                self.assertTrue(self.dock.complete_button.isHidden())
        self.write_report("without-vupop", self.skipped)
        marker = self.root / "data/source_mode.json"
        marker.write_text('{"mode":"full"}', encoding="utf-8")
        self.dock.refresh()
        self.assertTrue(self.dock.complete_button.isHidden())
        marker.unlink()  # Legacy projects have only the published QA report.
        self.dock.refresh()
        self.assertFalse(self.dock.complete_button.isHidden())
        (self.root / "tabulky/project_qa.json").unlink()
        self.dock.refresh()
        self.assertTrue(self.dock.complete_button.isHidden())

    def test_outage_allows_retry_and_success_hides_completion(self):
        self.finish(self.start_completion(), 42)
        self.assertFalse(self.dock.coverage.isHidden())
        self.assertIn("29", self.dock.status.text())
        child = self.start_completion()
        self.write_report("completed-vupop", {})
        self.finish(child, 0)
        self.assertTrue(self.dock.complete_button.isHidden())
        self.assertEqual(self.dock.coverage.text(), self.panel.COMPLETED_NOTICE)
        self.assertIn("39", self.dock.status.text())
        self.iface.newProject.assert_not_called()
        self.iface.addProject.assert_not_called()

    def test_only_published_pdfs_count_towards_completion(self):
        self.assertIn("29 z 39", self.dock.coverage.text())
        path = self.root / "mapy/B_UM_1_sirsie_vztahy.pdf"
        path.write_bytes(b"damaged")
        self.dock.complete_button.click()
        self.assertIsNone(self.dock.process)
        self.assertTrue(self.dock.complete_button.isHidden())
        self.assertNotIn("29", self.dock.coverage.text())
        self.write_report("without-vupop", self.skipped)
        self.dock.refresh()
        child = self.start_completion()
        self.write_report("completed-vupop", {})
        path.unlink()
        self.finish(child, 0)
        self.assertNotIn("39", self.dock.coverage.text())
        self.assertNotIn("39", self.dock.status.text())

    def test_incomplete_or_unrelated_report_cannot_enable_completion(self):
        path = self.root / "tabulky/project_qa.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        for change in ({"project": "other.qgz"}, {"outputs": {}}, {"issues": None}):
            with self.subTest(change=change):
                path.write_text(json.dumps({**report, **change}), encoding="utf-8")
                self.dock.refresh()
                self.assertTrue(self.dock.complete_button.isHidden())
                self.assertNotIn("29", self.dock.coverage.text())

    def test_fallback_without_report_does_not_claim_finished_maps(self):
        (self.root / "tabulky/project_qa.json").unlink()
        self.dock.job.setCurrentText("Celý výpočet")
        self.dock.run_button.click()
        child = self.dock.process
        child.output = "[VÚPOP] 29 z 39 máp\n".encode()
        child.readyReadStandardOutput.emit()
        self.assertNotIn("29", self.dock.status.text())
        self.assertNotIn("29", self.dock.coverage.text())
        self.finish(child, 1)
        self.assertTrue(self.dock.complete_button.isHidden())
        self.assertNotIn("29", self.dock.coverage.text())

    def test_failure_refreshes_changed_sources_and_retry_button(self):
        self.dock.job.setCurrentText("Celý výpočet")
        self.dock.run_button.click()
        (self.root / "data/source_mode.json").write_text('{"mode":"full"}', encoding="utf-8")
        self.finish(self.dock.process, 1)
        self.assertTrue(self.dock.complete_button.isHidden())
        self.assertNotIn("29", self.dock.coverage.text())
        self.assertIn("kód 1", self.dock.status.text())

    def test_completion_disables_only_unsupported_steps_until_new_download(self):
        job = self.dock.job
        job.setCurrentText("Od návrhu MÚSES")
        child = self.start_completion()
        self.write_report("completed-vupop", {})
        self.finish(child, 0)
        self.assertEqual(job.currentText(), "Projekt a správa")
        disabled = {job.itemText(i) for i in range(job.count()) if not job.model().item(i).isEnabled()}
        self.assertEqual(disabled, {"Od prípravy údajov", "Od návrhu MÚSES", "Od návrhu VZFU",
                                    "Mapy, projekt a správa"})
        self.write_report("full", {})
        self.dock.refresh()
        self.assertTrue(all(job.model().item(i).isEnabled() for i in range(job.count())))

    def test_preview_offers_download_before_import_or_design(self):
        db = sqlite3.connect(self.dock.gpkg)
        db.execute("CREATE TABLE gpkg_contents (table_name TEXT)")
        db.execute("INSERT INTO gpkg_contents VALUES ('obvod')")
        db.commit()
        db.close()
        self.dock.job.setCurrentText("Od prípravy údajov")
        self.assertIn("Načítať a overiť podklady", self.dock.status.text())
        self.dock.run_button.click()
        self.assertIsNone(self.dock.process)
        self.dock.job.setCurrentText("Načítať a overiť podklady")
        self.dock.run_button.click()
        self.assertEqual(self.dock.process.args[-2:], ["stiahnut", "priprava"])
        self.finish(self.dock.process, 0)

    def test_editable_layers_and_cancelled_project_close_block_launch(self):
        self.project.fileName.return_value = str(self.project_path)
        layer = Mock()
        layer.isEditable.return_value = True
        self.project.mapLayers.return_value = {"edit": layer}
        self.dock.complete_button.click()
        self.assertIsNone(self.dock.process)
        self.iface.newProject.assert_not_called()
        layer.isEditable.return_value = False
        self.iface.newProject.return_value = False
        self.dock.complete_button.click()
        self.assertIsNone(self.dock.process)
        self.iface.newProject.assert_called_once_with(True)
        self.assertTrue(self.dock.complete_button.isEnabled())

    def start_with_open_project(self):
        self.project.fileName.return_value = str(self.project_path)

        def new_project(_prompt_to_save):
            self.project.fileName.return_value = ""
            return True

        self.iface.newProject.side_effect = new_project
        child = self.start_completion()
        self.iface.newProject.assert_called_once_with(True)
        self.write_report("completed-vupop", {})
        return child

    def test_closed_project_reopens_on_blank_canvas(self):
        self.finish(self.start_with_open_project(), 0)
        self.iface.addProject.assert_called_once_with(str(self.project_path))

    def test_another_project_opened_while_running_is_preserved(self):
        child = self.start_with_open_project()
        self.project.fileName.return_value = str(self.root / "other.qgz")
        self.finish(child, 0)
        self.iface.addProject.assert_not_called()

    def test_unsaved_canvas_with_layers_is_preserved(self):
        child = self.start_with_open_project()
        self.project.mapLayers.return_value = {"temporary": Mock()}
        self.finish(child, 0)
        self.iface.addProject.assert_not_called()

    def test_blank_but_modified_project_is_preserved(self):
        child = self.start_with_open_project()
        self.project.isDirty.return_value = True
        self.finish(child, 0)
        self.iface.addProject.assert_not_called()
