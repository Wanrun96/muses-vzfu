# SPDX-License-Identifier: GPL-3.0-only
"""Smoke test of the installable QGIS dock without a live GUI session."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from tests.integration.qgis_support import require_qgis_site


class DockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_qgis_site()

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
                self.assertTrue(Path(interpreter()).is_file())
                plugin.unload()
                iface.removeDockWidget.assert_called_once()
