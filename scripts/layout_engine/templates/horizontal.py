# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Horizontal template: full-width map above a bottom band (header|legend|info).

With measured panel text the band is only as tall as its tallest cell
(header, legend with notes, information), at most the historical 78 mm; the
map frame grows by the height saved.
"""

from __future__ import annotations

from typing import List, Optional

from ..models import LayoutConfig, Rect
from ..text_fit import EstimatedTextMetrics, TextMetrics
from .blocks import (
    Align,
    HeaderText,
    PanelInput,
    TemplateGeometry,
    TextBlock,
    TextSpec,
    stack_blocks,
)
from ..geometry.page import DEFAULT_FORMAT, landscape_size
from .side_panel import BOX_PADDING_MM, bottom_anchored_source

PANEL_HEIGHT = 78.0
HEADER_WIDTH = 96.0
INFO_WIDTH = 89.0
CELL_INSET_MM = 3.0
TEXT_INSET_MM = 2.0


def header_specs(content: HeaderText) -> List[TextSpec]:
    """Title block text and typography of the bottom band."""
    center = Align.CENTER
    specs = [
        TextSpec(content.project_title, 8.5, True, align=center),
        TextSpec(content.head, 7, align=center, gap_before=3),
    ]
    if content.part:
        specs.append(
            TextSpec(content.part, 7, italic=True, align=center, gap_before=1.5)
        )
    specs.append(TextSpec(content.designation, 8.5, True, align=center, gap_before=3))
    title_size = 8.5 if len(content.title) < 70 else 7
    specs.append(TextSpec(content.title, title_size, True, align=center, gap_before=2))
    return specs


def info_specs(info_text: str, source: str) -> List[TextSpec]:
    specs = [TextSpec(info_text, 7)]
    if source:
        specs.append(TextSpec("Zdroj údajov: " + source, 7, italic=True, gap_before=3))
    return specs


def _stack(cell: Rect, specs: List[TextSpec], metrics: Optional[TextMetrics]):
    return stack_blocks(
        cell.x + TEXT_INSET_MM,
        cell.y + BOX_PADDING_MM,
        cell.width - 2 * TEXT_INSET_MM,
        specs,
        metrics or EstimatedTextMetrics(),
    )


def _cell_height(width: float, specs: List[TextSpec], metrics: TextMetrics) -> float:
    _, bottom = _stack(Rect(0.0, 0.0, width, 0.0), specs, metrics)
    return bottom + BOX_PADDING_MM


def band_height(legend_height: Optional[float], panel: Optional[PanelInput]) -> float:
    """Band height for the measured cells; the historical height without them."""
    if panel is None or legend_height is None:
        return PANEL_HEIGHT
    text, metrics = panel.text, panel.metrics
    cells = (
        _cell_height(HEADER_WIDTH, header_specs(text.header), metrics),
        _cell_height(INFO_WIDTH, info_specs(text.info, text.source), metrics),
        legend_height,
    )
    return min(PANEL_HEIGHT, max(cells) + 2 * CELL_INSET_MM)


def horizontal_geometry(
    config: LayoutConfig,
    legend_width: float,
    legend_height: Optional[float] = None,
    panel: Optional[PanelInput] = None,
    page_format: str = DEFAULT_FORMAT,
    wide_panel: bool = False,
) -> TemplateGeometry:
    """Landscape page; the band is full width, so ``wide_panel`` changes nothing."""
    margin, gap = config.margin_mm, config.gap_mm
    page_width, page_height = landscape_size(page_format)
    height = band_height(legend_height, panel)
    band = Rect(margin, page_height - margin - height, page_width - 2 * margin, height)
    map_rect = Rect(margin, margin, page_width - 2 * margin, band.y - gap - margin)
    inner = band.height - 2 * CELL_INSET_MM
    header = Rect(band.x + 2, band.y + CELL_INSET_MM, HEADER_WIDTH, inner)
    info = Rect(band.right - INFO_WIDTH - 2, band.y + CELL_INSET_MM, INFO_WIDTH, inner)
    legend = Rect(
        header.right + 3,
        band.y + CELL_INSET_MM,
        info.x - header.right - 6,
        inner,
    )
    return TemplateGeometry(
        page_width, page_height, map_rect, band, header, legend, info
    )


def header_blocks(
    header: Rect, content: HeaderText, metrics: Optional[TextMetrics] = None
) -> List[TextBlock]:
    """Title block text for the horizontal template's left band cell."""
    return _stack(header, header_specs(content), metrics)[0]


def metadata_blocks(
    info: Rect, info_text: str, source: str, metrics: Optional[TextMetrics] = None
) -> List[TextBlock]:
    """Information block and optional data-source note for the bottom band."""
    blocks, _ = _stack(info, info_specs(info_text, source), metrics)
    return bottom_anchored_source(blocks, info, bool(source))
