# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Reusable construction of QGIS layout items (shapes, labels, maps)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional, Sequence

from qgis.core import (
    QgsFillSymbol,
    QgsLayoutItemLabel,
    QgsLayoutItemMap,
    QgsLayoutItemShape,
    QgsLayoutPoint,
    QgsLayoutSize,
)
from qgis.PyQt.QtCore import Qt

from ..exceptions import LayoutValidationError
from ..models import Rect, TypographyConfig
from ..styling.typography import qt_alignment, text_format
from ..templates.blocks import TextBlock
from ..text_fit import fit_text
from ..validation.readability import text_fits
from .text_metrics import LabelTextMetrics


@dataclass(frozen=True)
class ShapeStyle:
    """Rectangle style; ``fill`` is any QGIS colour string, ``fill_style`` optional."""

    fill: str = "#ffffff"
    stroke: str = "#000000"
    stroke_width: float = 0.3
    fill_style: Optional[str] = None

    def symbol_properties(self) -> dict:
        properties = {
            "color": self.fill,
            "outline_color": self.stroke,
            "outline_width": str(self.stroke_width),
        }
        if self.fill_style is not None:
            properties["style"] = self.fill_style
        return properties


PANEL_BOX = ShapeStyle()
PAGE_FRAME = ShapeStyle(fill="0,0,0,0", stroke_width=0.6, fill_style="no")
SCALE_BACKGROUND = ShapeStyle(fill="#ffffff", stroke="#ffffff", stroke_width=0)


def place(item: Any, rect: Rect) -> None:
    item.attemptMove(QgsLayoutPoint(rect.x, rect.y))
    item.attemptResize(QgsLayoutSize(rect.width, rect.height))


class LayoutItemFactory:
    """Creates items for one layout; every created label is fit-checked."""

    def __init__(self, layout: Any, typography: TypographyConfig) -> None:
        self.layout = layout
        self.typography = typography
        self.metrics = LabelTextMetrics(layout, typography.font_family)
        self.text_boxes_checked = 0

    def add(self, item: Any) -> Any:
        self.layout.addLayoutItem(item)
        return item

    def rectangle(self, rect: Rect, style: ShapeStyle = PANEL_BOX) -> Any:
        item = QgsLayoutItemShape(self.layout)
        item.setShapeType(QgsLayoutItemShape.Rectangle)
        place(item, rect)
        item.setSymbol(QgsFillSymbol.createSimple(style.symbol_properties()))
        return self.add(item)

    def label(self, block: TextBlock) -> Any:
        """Add a top-aligned label wrapped by measured width; raise if the text
        still overflows its box by more than 1 mm."""
        item = QgsLayoutItemLabel(self.layout)
        item.setTextFormat(
            text_format(
                self.typography.font_family, block.size, block.bold, block.italic
            )
        )
        item.setHAlign(qt_alignment(block.align))
        item.setVAlign(Qt.AlignmentFlag.AlignTop)
        place(item, block.rect)
        item.setText(
            fit_text(
                block.text,
                block.rect.width,
                block.size,
                self.metrics,
                block.bold,
                block.italic,
            )
        )
        self.add(item)
        required = item.sizeForText()
        self.text_boxes_checked += 1
        if not text_fits(required.width(), required.height(), block.rect):
            raise LayoutValidationError(
                "text does not fit its allocated layout box: %s" % block.text[:80]
            )
        return item

    def map(self, layers: Sequence[Any], crs: Any, rect: Optional[Rect] = None) -> Any:
        """A map item showing ``layers`` (not yet added to the layout)."""
        item = QgsLayoutItemMap(self.layout)
        if rect is not None:
            place(item, rect)
        item.setLayers(list(layers))
        item.setCrs(crs)
        return item
