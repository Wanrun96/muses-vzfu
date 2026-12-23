# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""QGIS PNG preview writer."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Tuple

from qgis.core import QgsLayoutExporter
from qgis.PyQt.QtCore import QSize


def write_png(layout: Any, path: Path, dpi: int) -> Tuple[bool, Any]:
    # Each sheet has one preview. Write it once, without GDAL reopening the
    # completed PNG for an unsupported metadata/georeferencing update.
    image = QgsLayoutExporter(layout).renderPageToImage(0, QSize(), dpi)
    if image.isNull():
        return False, "empty page"
    if not image.save(str(path), "PNG"):
        return False, "PNG write failed"
    return True, QgsLayoutExporter.Success
