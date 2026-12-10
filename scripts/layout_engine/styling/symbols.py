# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Symbol and renderer helpers used by the thematic map scripts."""

from __future__ import annotations

from typing import Any, Iterable, Optional, Tuple

from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsFillSymbol,
    QgsLineSymbol,
    QgsMarkerSymbol,
    QgsRendererCategory,
    QgsSingleSymbolRenderer,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor

from ..text import wrap_legend_label

BRUSH_STYLES = {
    "b_diagonal": Qt.BrushStyle.BDiagPattern,
    "f_diagonal": Qt.BrushStyle.FDiagPattern,
    "cross": Qt.BrushStyle.CrossPattern,
    "dense6": Qt.BrushStyle.Dense6Pattern,
    "dense7": Qt.BrushStyle.Dense7Pattern,
    "horizontal": Qt.BrushStyle.HorPattern,
    "diagonal_x": Qt.BrushStyle.DiagCrossPattern,
}
PEN_STYLES = {
    "dash": Qt.PenStyle.DashLine,
    "dot": Qt.PenStyle.DotLine,
    "dashdot": Qt.PenStyle.DashDotLine,
}


def col(color: Any, alpha: int = 255) -> QColor:
    """QColor from any Qt colour spec with the given alpha (0–255)."""
    result = QColor(color)
    result.setAlpha(alpha)
    return result


def fill_sym(
    fill: Any,
    outline: str = "#00000000",
    width: float = 0.1,
    alpha: int = 255,
    style: str = "solid",
) -> QgsFillSymbol:
    """Simple fill; ``style`` is ``solid`` or a key of ``BRUSH_STYLES``."""
    symbol = QgsFillSymbol.createSimple(
        {
            "color": "0,0,0,0",
            "outline_color": "0,0,0,0",
            "outline_width": str(width),
            "style": style,
        }
    )
    symbol.symbolLayer(0).setFillColor(col(fill, alpha))
    symbol.symbolLayer(0).setStrokeColor(QColor(outline))
    if style != "solid":
        symbol.symbolLayer(0).setBrushStyle(BRUSH_STYLES[style])
    return symbol


def line_sym(
    color: Any, width: float = 0.4, dash: Optional[str] = None, alpha: int = 255
) -> QgsLineSymbol:
    """Simple line; ``dash`` is None or a key of ``PEN_STYLES``."""
    symbol = QgsLineSymbol.createSimple(
        {"line_color": "0,0,0", "line_width": str(width)}
    )
    symbol.symbolLayer(0).setColor(col(color, alpha))
    if dash:
        symbol.symbolLayer(0).setPenStyle(PEN_STYLES[dash])
    return symbol


def marker_sym(
    color: Any, size: float = 2, shape: str = "circle", outline: str = "#000000"
) -> QgsMarkerSymbol:
    return QgsMarkerSymbol.createSimple(
        {
            "name": shape,
            "color": QColor(color).name(),
            "outline_color": outline,
            "size": str(size),
        }
    )


def single(layer: Any, symbol: Any) -> Any:
    """Apply a single-symbol renderer; returns the layer for chaining."""
    layer.setRenderer(QgsSingleSymbolRenderer(symbol))
    return layer


def categorized(layer: Any, field: str, cats: Iterable[Tuple[Any, str, Any]]) -> Any:
    """Categorised renderer; ``cats`` is a list of (value, label, symbol)."""
    categories = [
        QgsRendererCategory(value, symbol, wrap_legend_label(name))
        for value, name, symbol in cats
    ]
    layer.setRenderer(QgsCategorizedSymbolRenderer(field, categories))
    return layer
