"""Shared setup of the QGIS integration tests."""

import importlib.util
import os
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def require_qgis_site():
    """Import the ``layout`` facade (starting QGIS) or skip the calling test class."""
    if importlib.util.find_spec("qgis") is None:
        raise unittest.SkipTest("PyQGIS is not available; run with python-qgis")
    if not os.environ.get("KP_SITE"):
        raise unittest.SkipTest("KP_SITE is not set; a prepared site is required")
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import layout

    return layout
