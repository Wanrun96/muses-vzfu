# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Feature labelling of thematic layers."""

from __future__ import annotations

from typing import Any, Optional

from qgis.core import (
    QgsPalLayerSettings,
    QgsTextBufferSettings,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtGui import QColor

from .typography import text_format

BUFFER_SIZE = 0.8


def label(
    layer: Any,
    expr: str,
    size: float = 7,
    color: str = "#000000",
    buffer: bool = True,
    placement: Optional[Any] = None,
    bold: bool = False,
    italic: bool = False,
    font: str = "Arial",
) -> Any:
    """Enable expression-based labels with an optional white halo."""
    settings = QgsPalLayerSettings()
    settings.fieldName = expr
    settings.isExpression = True
    label_format = text_format(font, size, bold, italic, color)
    if buffer:
        buffer_settings = QgsTextBufferSettings()
        buffer_settings.setEnabled(True)
        buffer_settings.setSize(BUFFER_SIZE)
        buffer_settings.setColor(QColor("white"))
        label_format.setBuffer(buffer_settings)
    settings.setFormat(label_format)
    if placement is not None:
        settings.placement = placement
    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    layer.setLabelsEnabled(True)
    return layer
