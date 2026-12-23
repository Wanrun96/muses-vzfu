# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""QGIS PNG preview writer."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Tuple

from qgis.core import QgsLayoutExporter


def write_png(layout: Any, path: Path, dpi: int) -> Tuple[bool, Any]:
    settings = QgsLayoutExporter.ImageExportSettings()
    settings.dpi = dpi
    status = QgsLayoutExporter(layout).exportToImage(str(path), settings)
    return status == QgsLayoutExporter.Success, status
