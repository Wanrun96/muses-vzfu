# SPDX-License-Identifier: GPL-3.0-only
"""Exercise a fresh plugin installation offline, without a checkout or sample YAML."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile


class PortableDockTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("qgis"), "Run with python-qgis")
    def test_isolated_installation(self):
        from tools.package_plugin import build

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Žilina test"
            root.mkdir()
            with ZipFile(build(root / "muses_vzfu.zip")) as package:
                package.extractall(root)
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONUTF8="1")
            env.pop("KP_SITE", None)
            env.pop("QGIS_ROOT", None)
            subprocess.run([sys.executable, str(Path(__file__).resolve()), str(root)],
                           cwd=root, env=env, check=True, timeout=150)

    def check_run(self, root):
        import muses_vzfu
        from muses_vzfu import panel
        from muses_vzfu.site_storage import create_site, saved_site
        from osgeo import ogr, osr
        from qgis.core import QgsProject
        from qgis.PyQt.QtCore import QEventLoop, QTimer
        from qgis.PyQt.QtWidgets import QMainWindow

        self.assertEqual(panel.RUNTIME, root / "muses_vzfu/runtime")
        shape = root / "vstup.shp"
        ds = ogr.GetDriverByName("ESRI Shapefile").CreateDataSource(str(shape))
        crs = osr.SpatialReference()
        crs.ImportFromEPSG(5514)
        layer = ds.CreateLayer("vstup", crs, ogr.wkbPolygon)
        feature = ogr.Feature(layer.GetLayerDefn())
        feature.SetGeometry(ogr.CreateGeometryFromWkt(
            "POLYGON((-430000 -1174000,-429900 -1174000,-429900 -1173900,"
            "-430000 -1173900,-430000 -1174000))"))
        layer.CreateFeature(feature)
        feature = layer = ds = None

        win = QMainWindow()
        iface = Mock()
        iface.mainWindow.return_value = win
        dock = muses_vzfu.classFactory(iface)
        dock.initGui()
        dock.show()
        dialog = panel.SiteDialog()
        values = {"nazov": "Krasňany", "kod": "828459", "obec": "Krasňany", "okres": "Žilina",
                  "kraj": "Žilinský", "autor": "Test", "output_dir": str(root), "boundary": str(shape)}
        for key, value in values.items():
            dialog.fields[key].setText(value)
        with patch.object(panel, "SiteDialog", return_value=dialog):
            QTimer.singleShot(0, dialog.accept)
            dock.choose.click()
        self.assertEqual(dock.root, root / "ku_828459")
        self.assertEqual(dock.job.currentText(), panel.BOUNDARY_JOB)
        self.assertNotIn(str(root), dock.site.read_text(encoding="utf-8"))
        self.assertTrue((dock.site.parent / "obvod.gpkg").is_file())
        second = create_site(dialog.config, root)
        self.assertEqual(second.stem, "ku_828459_2")

        project = QgsProject.instance()
        project.setFileName(str(dock.root / "podklady.qgz"))
        dock.run_button.click()
        self.assertIsNone(dock.process)
        self.assertIn("Ctrl+N", dock.status.text())
        project.setFileName("")
        dock.job.setCurrentText("Od návrhu MÚSES")
        dock.run_button.click()
        self.assertIn("vm1_raw", dock.status.text())

        dock.job.setCurrentText(panel.BOUNDARY_JOB)
        if os.name == "nt":
            # QGIS Desktop's default child environment contains GRASS, but not PyQGIS.
            os.environ["PYTHONPATH"] = str(Path(os.environ.get("GISBASE", root)) / "etc/python")
        dock.run_button.click()
        self.assertIsNotNone(dock.process, dock.log.toPlainText())
        loop = QEventLoop()
        dock.process.finished.connect(loop.quit)
        QTimer.singleShot(100000, loop.quit)
        loop.exec()
        self.assertIsNone(dock.process, dock.log.toPlainText())
        log = dock.log.toPlainText()
        report = json.loads(next((dock.root / "log").glob("run_*.json")).read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "passed", log + Path(report["log"]).read_text(encoding="utf-8"))
        self.assertTrue(dock.project_button.isEnabled())
        self.assertIn("netto (ha);1.00", (dock.root / "tabulky/obvod_vymery.csv").read_text(encoding="utf-8"))
        moved = root / "Prenesený výpočet"
        dock.root.rename(moved)
        dock.load_site(saved_site(moved))
        self.assertEqual(dock.root, moved)
        self.assertTrue(dock.coverage.isHidden())
        mode = moved / "data/source_mode.json"
        mode.write_text('{"mode":"without-vupop"}', encoding="utf-8")
        dock.load_site(saved_site(moved))
        self.assertFalse(dock.coverage.isHidden())
        self.assertIn("VÚPOP", dock.coverage.text())
        self.assertNotIn("29", dock.coverage.text())
        self.assertTrue(dock.complete_button.isHidden())
        mode.write_text('{"mode":"full"}', encoding="utf-8")
        dock.refresh()
        self.assertTrue(dock.coverage.isHidden())
        self.assertTrue(project.read(str(moved / "podklady.qgz")))
        self.assertEqual(len(project.mapLayers()), 3)
        self.assertTrue(all(layer.isValid() for layer in project.mapLayers().values()))
        project.clear()
        dock.unload()


if __name__ == "__main__":
    from qgis.core import QgsApplication

    folder = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(folder))
    app = QgsApplication([], False)
    app.initQgis()
    try:
        PortableDockTests().check_run(folder)
    finally:
        app.exitQgis()
