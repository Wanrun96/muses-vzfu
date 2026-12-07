# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""QGIS PDF writer (vector output, raster layers at ``dpi``)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Tuple

from qgis.core import QgsLayoutExporter


def write_pdf(layout: Any, path: Path, dpi: int) -> Tuple[bool, Any]:
    settings = QgsLayoutExporter.PdfExportSettings()
    settings.dpi = dpi
    settings.rasterizeWholeImage = False
    status = QgsLayoutExporter(layout).exportToPdf(str(path), settings)
    return status == QgsLayoutExporter.Success, status
