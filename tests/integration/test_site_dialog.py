# SPDX-License-Identifier: GPL-3.0-only
"""Verify the mapping from the new-area form to Slovak cadastral metadata."""
import tempfile
import unittest
from pathlib import Path

from tests.integration.qgis_support import require_qgis_site


class SiteDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_qgis_site()

    def setUp(self):
        from qgis.PyQt.QtCore import QDate

        from plugin.muses_vzfu.site_dialog import SiteDialog

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "Výstupy Žilina"
        self.folder.mkdir()
        self.dialog = SiteDialog()
        self.addCleanup(self.dialog.deleteLater)
        self.area = {
            "nazov": "Krasňany", "kod": "828459", "obec": "Krasňany", "okres": "Žilina", "kraj": "Žilinský",
        }
        for key, value in self.area.items():
            self.dialog.fields[key].setText(value)
        self.dialog.fields["autor"].setText("  Test  ")
        self.dialog.datum.setDate(QDate(2026, 12, 1))
        self.dialog.fields["output_dir"].setText(str(self.folder))

    def test_metadata_and_output_without_files(self):
        self.dialog.accept()
        self.assertTrue(self.dialog.result())
        self.assertEqual(self.dialog.output_dir, self.folder)
        self.assertIsNone(self.dialog.boundary)
        self.assertEqual(self.dialog.config, {
            "ku": self.area, "autor": "Test", "datum": "12/2026",
            "datum_text": "december 2026", "rok": "2026",
        })
        self.assertFalse(list(self.folder.iterdir()))

    def test_missing_or_invalid_fields_keep_dialog_open(self):
        for key, value in (("nazov", "  "), ("kod", "12345"), ("kod", "12345x"), ("rok", "0000"),
                           ("boundary", str(self.folder / "none.shp")), ("output_dir", "relative/path")):
            with self.subTest(key=key, value=value):
                edit = self.dialog.fields[key]
                previous = edit.text()
                edit.setText(value)
                self.dialog.accept()
                self.assertFalse(self.dialog.result())
                self.assertTrue(self.dialog.error.text())
                self.assertFalse(self.dialog.config)
                edit.setText(previous)

    def test_custom_values_and_optional_boundary(self):
        boundary = self.folder / "obvod PPÚ.GPKG"
        boundary.touch()  # The panel checks geometry and CRS after accepting the form.
        self.dialog.fields["boundary"].setText(str(boundary))
        self.dialog.fields["kod"].setText("012345")
        self.dialog.fields["datum_text"].setText("dec. 2026")
        self.dialog.fields["rok"].setText("2027")
        self.dialog.accept()
        self.assertTrue(self.dialog.result())
        self.assertEqual(self.dialog.boundary, boundary)
        self.assertEqual(self.dialog.config["ku"]["kod"], "012345")
        self.assertEqual(self.dialog.config["datum_text"], "dec. 2026")
        self.assertEqual(self.dialog.config["rok"], "2027")
