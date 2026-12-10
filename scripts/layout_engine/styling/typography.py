# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Single construction point for QGIS text formats and alignments."""

from __future__ import annotations

from typing import Optional

from qgis.core import QgsTextFormat
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor, QFont

from ..templates.blocks import Align

_ALIGNMENT = {
    Align.LEFT: Qt.AlignmentFlag.AlignLeft,
    Align.CENTER: Qt.AlignmentFlag.AlignHCenter,
}


def text_format(
    family: str,
    size: float,
    bold: bool = False,
    italic: bool = False,
    color: Optional[str] = None,
) -> QgsTextFormat:
    """QgsTextFormat with the given font; colour only when requested."""
    result = QgsTextFormat()
    font = QFont(family)
    font.setBold(bold)
    font.setItalic(italic)
    result.setFont(font)
    result.setSize(size)
    if color is not None:
        result.setColor(QColor(color))
    return result


def qt_alignment(align: Align) -> Qt.AlignmentFlag:
    return _ALIGNMENT[align]
