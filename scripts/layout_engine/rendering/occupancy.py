# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Spatial occupancy of the main map: where thematic content is drawn."""

from __future__ import annotations

from typing import Any, Sequence

from qgis.core import QgsMapRendererCustomPainterJob, QgsMapSettings, QgsRectangle
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor, QImage, QPainter

from ..geometry.occupancy import OccupancyGrid
from ..models import Bounds, Rect

CELL_MM = 1.0
# Alpha above which an anti-aliased pixel counts as drawn content.
ALPHA_THRESHOLD = 24


def render_occupancy(
    layers: Sequence[Any], crs: Any, extent: Bounds, frame: Rect
) -> OccupancyGrid:
    """Render ``layers`` (with labels) at 1 cell per mm on a transparent image.

    Every pixel drawn by any layer counts as content, so raster backgrounds
    and labels are protected like vector features.
    """
    columns = max(1, round(frame.width / CELL_MM))
    rows = max(1, round(frame.height / CELL_MM))
    settings = QgsMapSettings()
    settings.setLayers(list(layers))
    settings.setDestinationCrs(crs)
    settings.setExtent(QgsRectangle(*extent))
    settings.setOutputSize(QSize(columns, rows))
    settings.setOutputDpi(25.4 / CELL_MM)
    settings.setBackgroundColor(QColor(0, 0, 0, 0))
    image = QImage(QSize(columns, rows), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    job = QgsMapRendererCustomPainterJob(settings, painter)
    job.start()
    job.waitForFinished()
    painter.end()
    bits = image.constBits()
    bits.setsize(image.sizeInBytes())
    stride = image.bytesPerLine()
    data = bytes(bits)
    cells = bytearray(columns * rows)
    for row in range(rows):
        alpha = data[row * stride + 3 : row * stride + 4 * columns : 4]
        offset = row * columns
        for column, value in enumerate(alpha):
            if value > ALPHA_THRESHOLD:
                cells[offset + column] = 1
    return OccupancyGrid(frame, columns, rows, cells)
