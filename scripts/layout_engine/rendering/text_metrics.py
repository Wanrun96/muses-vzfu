# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Text measurement with a QGIS layout label (the item that later draws it)."""

from __future__ import annotations

from typing import Any, Dict, Tuple

from qgis.core import QgsLayoutItemLabel

from ..styling.typography import text_format

_Key = Tuple[str, float, bool, bool]


class LabelTextMetrics:
    """``TextMetrics`` backed by ``QgsLayoutItemLabel.sizeForText``.

    The probe label is never added to the layout; it only borrows the
    layout's render settings, so the sizes match the label items the
    factory creates (same font, same margins).
    """

    def __init__(self, layout: Any, font_family: str) -> None:
        self._probe = QgsLayoutItemLabel(layout)
        self._family = font_family
        self._cache: Dict[_Key, Tuple[float, float]] = {}

    def _size(self, text: str, size: float, bold: bool, italic: bool):
        key = (text, size, bold, italic)
        cached = self._cache.get(key)
        if cached is None:
            self._probe.setTextFormat(text_format(self._family, size, bold, italic))
            self._probe.setText(text)
            measured = self._probe.sizeForText()
            cached = (measured.width(), measured.height())
            self._cache[key] = cached
        return cached

    def width(self, line: str, size: float, bold: bool, italic: bool) -> float:
        return self._size(line, size, bold, italic)[0]

    def height(self, text: str, size: float, bold: bool, italic: bool) -> float:
        return self._size(text, size, bold, italic)[1]
