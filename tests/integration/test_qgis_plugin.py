# SPDX-License-Identifier: GPL-3.0-only
"""Smoke test of the installable QGIS dock without a live GUI session."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from tests.integration.qgis_support import require_qgis_site


class DockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_qgis_site()

    def test_assignment_uses_new_files_and_rejects_wrong_crs(self):
        from tools.package_plugin import ROOT, build

        # QGIS caches open GPKG handles on Windows until the process exits.
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            archive = build(target / "muses_vzfu.zip")
            runner = (
                "import sys; sys.path.insert(0,sys.argv[1]);"
                "from tests.integration.test_qgis_plugin import DockTests;"
                "DockTests.setUpClass();DockTests().check_boundary(sys.argv[2])"
            )
            subprocess.run(
                [sys.executable, "-c", runner, str(archive), tmp], cwd=ROOT, check=True
            )

    def check_boundary(self, tmp):
        import yaml
        from osgeo import ogr, osr
        from muses_vzfu.panel import boundary_site

        sites = Path(tmp) / "sites"
        sites.mkdir()
        template = sites / "test.yaml"
        text = "ku: {nazov: Test}\nrozsah: {obvod: [0, 0, 1, 1]}\ngpkg: old.gpkg\n"
        template.write_text(text, encoding="utf-8")
        for code in (4326, 5514):
            source = Path(tmp) / f"boundary_{code}.gpkg"
            ds = ogr.GetDriverByName("GPKG").CreateDataSource(str(source))
            crs = osr.SpatialReference()
            crs.ImportFromEPSG(code)
            layer = ds.CreateLayer("boundary", crs, ogr.wkbPolygon)
            f = ogr.Feature(layer.GetLayerDefn())
            f.SetGeometry(ogr.CreateGeometryFromWkt("POLYGON((0 0,1 0,1 1,0 1,0 0))"))
            layer.CreateFeature(f)
            f = layer = ds = None
            if code == 4326:
                with self.assertRaises(ValueError):
                    boundary_site(template, source)
        first = boundary_site(template, source)
        second = boundary_site(template, source)
        self.assertNotEqual(first, second)
        self.assertEqual(template.read_text(encoding="utf-8"), text)
        data = yaml.safe_load(first.read_text(encoding="utf-8"))
        self.assertEqual(data["gpkg"], first.stem + ".gpkg")
        self.assertEqual(data["pracovny_priecinok"], "../work/" + first.stem)
        self.assertEqual(data["obvod_shp"], str(source.resolve()))
        self.assertNotIn("rozsah", data)

    def test_installed_zip_opens_and_selects_area(self):
        from qgis.PyQt.QtWidgets import QMainWindow
        from tools.package_plugin import ROOT, build

        app = QMainWindow()
        iface = Mock()
        iface.mainWindow.return_value = app
        with tempfile.TemporaryDirectory() as tmp:
            archive = build(Path(tmp) / "muses_vzfu.zip")
            with patch.object(sys, "path", [str(archive), *sys.path]):
                import muses_vzfu
                from muses_vzfu.panel import interpreter

                plugin = muses_vzfu.classFactory(iface)
                plugin.initGui()
                plugin.show()
                plugin.load_site(ROOT / "sites/t_mojs.yaml")
                self.assertIn("838187", plugin.info.text())
                self.assertEqual(plugin.root, ROOT / "work/t_mojs")
                self.assertTrue(plugin.run_button.isEnabled())
                self.assertTrue(plugin.boundary.isEnabled())
                self.assertTrue(Path(interpreter()).is_file())
                plugin.unload()
                iface.removeDockWidget.assert_called_once()
