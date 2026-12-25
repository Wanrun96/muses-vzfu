# SPDX-License-Identifier: GPL-3.0-only
"""The automatic fallback renders its own maps without campaign preview files."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


class FreshPartialTests(unittest.TestCase):
    def test_fresh_export_includes_all_four_independent_maps(self):
        import partial_catalog as catalog

        muses = catalog.FRESH_MUSES_KEYS
        vzfu = catalog.FRESH_VZFU_KEYS
        self.assertEqual(set(muses) - set(catalog.MUSES_KEYS), {"1"})
        self.assertEqual(set(vzfu) - set(catalog.VZFU_KEYS), {"A1", "A3a", "A3b"})
        self.assertEqual((len(muses), len(vzfu)), (10, 19))
        self.assertEqual(len(set(muses + vzfu)), len(catalog.SUPPORTED))

    def test_automatic_mode_never_overrides_an_explicit_campaign(self):
        import partial_catalog as catalog

        with patch.dict(os.environ, {"KP_AUTO_WITHOUT_VUPOP": "1"}, clear=True):
            self.assertTrue(catalog.automatic_partial(True))
            self.assertFalse(catalog.automatic_partial(False))
            os.environ["KP_TERRAIN_MODE"] = "without-vupop"
            self.assertFalse(catalog.automatic_partial(True))
            del os.environ["KP_AUTO_WITHOUT_VUPOP"]
            self.assertFalse(catalog.automatic_partial(True))
