"""QGIS integration: real PDF/PNG export through ExportManager."""

import tempfile
import unittest
from pathlib import Path

from tests.integration.qgis_support import require_qgis_site

A3 = (420.0, 297.0)


class QgisExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_qgis_site()

    def layout(self):
        from qgis.core import (
            QgsLayoutItemLabel,
            QgsLayoutSize,
            QgsPrintLayout,
            QgsProject,
            QgsUnitTypes,
        )

        layout = QgsPrintLayout(QgsProject.instance())
        layout.initializeDefaults()
        layout.pageCollection().page(0).setPageSize(
            QgsLayoutSize(*A3, QgsUnitTypes.LayoutMillimeters)
        )
        label = QgsLayoutItemLabel(layout)
        label.setText("export test")
        layout.addLayoutItem(label)
        return layout

    def manager(self):
        from layout_engine.export.manager import ExportManager
        from layout_engine.export.pdf import write_pdf
        from layout_engine.export.png import write_png

        return ExportManager(write_pdf, write_png)

    def test_pdf_and_png_are_verified(self):
        from layout_engine.export.paths import resolve_output_paths
        from layout_engine.export.verify import expected_pixels

        with tempfile.TemporaryDirectory() as directory:
            paths = resolve_output_paths(directory, "VZFU/export_test")
            result = self.manager().export(self.layout(), paths, A3, 150, 60)
            self.assertTrue(paths.pdf.read_bytes().startswith(b"%PDF-"))
            # QGIS may truncate instead of round; production allows 2 %.
            for actual, expected in zip(result.png_size_px, expected_pixels(A3, 60)):
                self.assertLessEqual(abs(actual - expected), 1)
            self.assertEqual(
                sorted(p.name for p in Path(directory).rglob("*.*")),
                ["export_test.pdf", "export_test.png"],
            )

    def test_wrong_page_size_is_rejected_and_cleaned_up(self):
        from layout_engine.exceptions import LayoutExportError
        from layout_engine.export.paths import resolve_output_paths

        with tempfile.TemporaryDirectory() as directory:
            paths = resolve_output_paths(directory, "export_test")
            with self.assertRaisesRegex(LayoutExportError, "PNG dimensions"):
                self.manager().export(self.layout(), paths, (297.0, 420.0), 150, 60)
            self.assertEqual(list(Path(directory).rglob("*.*")), [])


if __name__ == "__main__":
    unittest.main()
