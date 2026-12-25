# SPDX-License-Identifier: GPL-3.0-only
"""Open the exported layouts offline with the QGZ alone."""
import json
import tempfile
import unittest
from pathlib import Path

from tests.integration.qgis_support import require_qgis_site


class ProjectSheetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_qgis_site()

    def test_move_all_layouts_and_render_both_orientations(self):
        from project_sheets import add_sheet_layouts, verify_sheet_layouts
        from qgis.core import Qgis, QgsLayoutExporter, QgsProject
        from qgis.PyQt.QtGui import QColor, QImage
        from run_checks import CATALOG, output_paths

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "before"
            for index, key in enumerate(CATALOG):
                pdf, png, report = output_paths(root / "mapy", key)
                for path in (pdf, png):
                    path.parent.mkdir(parents=True, exist_ok=True)
                pdf.touch()
                w, h = (297, 420) if index == 0 else (420, 297)
                image = QImage(w, h, QImage.Format.Format_RGB32)
                image.fill(QColor("#257149"))
                self.assertTrue(image.save(str(png)))
                if index == 0:
                    report.write_text(json.dumps({"map_code": "B_UM-1", "map_title": "Širšie vzťahy"}))
            project = QgsProject()
            project.setFilePathStorage(Qgis.FilePathType.Relative)
            links = add_sheet_layouts(project, root, CATALOG)
            self.assertEqual(len(links), 39)
            self.assertIn("MÚSES · B_UM-1 · Širšie vzťahy", links)
            self.assertTrue(project.write(str(root / "project.qgz")))
            project.clear()
            moved = Path(tmp) / "Nové miesto"
            moved.mkdir()
            (root / "project.qgz").rename(moved / "project.qgz")
            (root / "mapy").rename(root / "old-exports")
            self.assertTrue(project.read(str(moved / "project.qgz")))
            verify_sheet_layouts(project, links)
            self.assertEqual(len([s for s in project.attachedFiles() if s.endswith(".png")]), 39)
            self.assertEqual(len(project.layoutManager().layouts()), 39)
            for name, dims in zip(links, ((297, 420), (420, 297))):
                layout = project.layoutManager().layoutByName(name)
                size = layout.pageCollection().page(0).pageSize()
                self.assertEqual((size.width(), size.height()), dims)
                image = QgsLayoutExporter(layout).renderPageToImage(0, dpi=30)
                self.assertFalse(image.isNull())
                self.assertEqual(image.pixelColor(image.width() // 2, image.height() // 2).name(), "#257149")
            project.clear()
