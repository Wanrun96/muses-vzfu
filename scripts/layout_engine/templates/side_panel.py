# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Side-panel templates: classic (landscape), vertical (portrait), legacy (A3).

The three templates share one panel subdivision (header, legend, information
block stacked vertically) and one text arrangement, so they live together.
``legacy`` is the fixed pre-adaptive A3 geometry, used only as the explicit
``layout.templates.fallback`` when no adaptive candidate fits.

Header and information boxes are as tall as their measured text when the
panel text is known (``PanelInput``); without it the historical fixed
heights are used.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from ..geometry.page import DEFAULT_FORMAT, PAGE_FORMATS, landscape_size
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

PAGE_A3 = PAGE_FORMATS["A3"]
LEGACY_MAP = Rect(10.0, 10.0, 285.0, 277.0)
LEGACY_PANEL = Rect(300.0, 10.0, 110.0, 277.0)
HEADER_HEIGHT = 52
INFO_HEIGHT = 65
BOX_PADDING_MM = 3.0
HEADER_TEXT_INSET_MM = 2.0
INFO_TEXT_INSET_MM = 3.0
# Panel subdivision (mm): boxes are inset from the panel edge, and gaps
# separate header | legend | information block, stacked top to bottom.
PANEL_INSET_MM = 2.0
HEADER_LEGEND_GAP_MM = 3.0
LEGEND_INFO_GAP_MM = 2.0
# Vertical space of the panel not available to the three boxes: 9 mm.
PANEL_VERTICAL_SPACING_MM = (
    2 * PANEL_INSET_MM + HEADER_LEGEND_GAP_MM + LEGEND_INFO_GAP_MM
)
# Panel width (min, max) in mm; within it the panel follows the legend width.
CLASSIC_PANEL_WIDTH_MM = (86.0, 130.0)
VERTICAL_PANEL_WIDTH_MM = (82.0, 104.0)
# Upper limit of a widened panel (concession WIDE_PANEL): room for a legend
# of two or three columns while the map frame keeps its height.
WIDE_PANEL_MAX_MM = 200.0


def header_specs(content: HeaderText) -> List[TextSpec]:
    """Title block text and typography of side-panel templates."""
    center = Align.CENTER
    specs = [TextSpec(content.project_title, 9, True, align=center)]
    if content.part:
        specs.append(TextSpec(content.head, 7.5, align=center, gap_before=4))
        specs.append(TextSpec(content.part, 7, italic=True, align=center, gap_before=2))
    else:
        specs.append(TextSpec(content.head, 8, align=center, gap_before=4))
    specs.append(TextSpec(content.designation, 10, True, align=center, gap_before=4))
    title_size = 9.5 if len(content.title) < 90 else 8
    specs.append(TextSpec(content.title, title_size, True, align=center, gap_before=3))
    return specs


def info_specs(info_text: str, source: str) -> List[TextSpec]:
    specs = [TextSpec(info_text, 7.5)]
    if source:
        specs.append(TextSpec("Zdroj údajov: " + source, 7, italic=True, gap_before=3))
    return specs


def header_blocks(
    header: Rect, content: HeaderText, metrics: Optional[TextMetrics] = None
) -> List[TextBlock]:
    """Title block text stacked from the top of the header box."""
    blocks, _ = stack_blocks(
        header.x + HEADER_TEXT_INSET_MM,
        header.y + BOX_PADDING_MM,
        header.width - 2 * HEADER_TEXT_INSET_MM,
        header_specs(content),
        metrics or EstimatedTextMetrics(),
    )
    return blocks


def metadata_blocks(
    info: Rect, info_text: str, source: str, metrics: Optional[TextMetrics] = None
) -> List[TextBlock]:
    """Information block; the data-source note is kept at the box bottom."""
    return bottom_anchored_source(
        stack_blocks(
            info.x + INFO_TEXT_INSET_MM,
            info.y + BOX_PADDING_MM,
            info.width - 2 * INFO_TEXT_INSET_MM,
            info_specs(info_text, source),
            metrics or EstimatedTextMetrics(),
        )[0],
        info,
        bool(source),
    )


def bottom_anchored_source(
    blocks: List[TextBlock], box: Rect, has_source: bool
) -> List[TextBlock]:
    """Move the source note to the bottom of a box taller than its content."""
    if not has_source:
        return blocks
    last = blocks[-1]
    bottom_y = box.bottom - BOX_PADDING_MM - last.rect.height
    if bottom_y <= last.rect.y:
        return blocks
    moved = Rect(last.rect.x, bottom_y, last.rect.width, last.rect.height)
    return blocks[:-1] + [
        TextBlock(last.text, moved, last.size, last.bold, last.italic, last.align)
    ]


def header_height(width: float, content: HeaderText, metrics: TextMetrics) -> float:
    """Measured height of a header box ``width`` mm wide."""
    _, bottom = stack_blocks(
        0.0,
        BOX_PADDING_MM,
        width - 2 * HEADER_TEXT_INSET_MM,
        header_specs(content),
        metrics,
    )
    return bottom + BOX_PADDING_MM


def info_height(
    width: float, info_text: str, source: str, metrics: TextMetrics
) -> float:
    """Measured height of an information box ``width`` mm wide."""
    _, bottom = stack_blocks(
        0.0,
        BOX_PADDING_MM,
        width - 2 * INFO_TEXT_INSET_MM,
        info_specs(info_text, source),
        metrics,
    )
    return bottom + BOX_PADDING_MM


def _box_heights(panel: Optional[PanelInput], box_width: float) -> Tuple[float, float]:
    if panel is None:
        return HEADER_HEIGHT, INFO_HEIGHT
    text = panel.text
    return (
        header_height(box_width, text.header, panel.metrics),
        info_height(box_width, text.info, text.source, panel.metrics),
    )


def _stack_panel(
    page_width: float,
    page_height: float,
    map_rect: Rect,
    panel: Rect,
    boxes: Optional[PanelInput] = None,
) -> TemplateGeometry:
    """Header on top, information block at the bottom, legend in between."""
    box_x = panel.x + PANEL_INSET_MM
    box_width = panel.width - 2 * PANEL_INSET_MM
    header_h, info_h = _box_heights(boxes, box_width)
    header = Rect(box_x, panel.y + PANEL_INSET_MM, box_width, header_h)
    legend = Rect(
        box_x,
        header.bottom + HEADER_LEGEND_GAP_MM,
        box_width,
        panel.height - header_h - info_h - PANEL_VERTICAL_SPACING_MM,
    )
    info = Rect(box_x, panel.bottom - info_h - PANEL_INSET_MM, box_width, info_h)
    return TemplateGeometry(
        page_width, page_height, map_rect, panel, header, legend, info
    )


def _right_panel(
    page_width: float,
    page_height: float,
    panel_width: float,
    config: LayoutConfig,
    boxes: Optional[PanelInput],
) -> TemplateGeometry:
    margin, gap = config.margin_mm, config.gap_mm
    map_rect = Rect(
        margin,
        margin,
        page_width - 2 * margin - gap - panel_width,
        page_height - 2 * margin,
    )
    panel = Rect(
        page_width - margin - panel_width, margin, panel_width, page_height - 2 * margin
    )
    return _stack_panel(page_width, page_height, map_rect, panel, boxes)


def _panel_width(legend_width: float, limits: Tuple[float, float]) -> float:
    """Panel just wide enough for the legend plus box insets, within limits."""
    narrowest, widest = limits
    return min(widest, max(narrowest, legend_width + 2 * PANEL_INSET_MM))


# The template builders share one signature (see ``template_geometry``);
# side-panel templates do not use ``legend_height``: the legend gets all
# panel height left between the header and the information block.


def _limits(limits: Tuple[float, float], wide_panel: bool) -> Tuple[float, float]:
    return (limits[0], WIDE_PANEL_MAX_MM) if wide_panel else limits


def classic_geometry(
    config: LayoutConfig,
    legend_width: float,
    legend_height: Optional[float] = None,
    panel: Optional[PanelInput] = None,
    page_format: str = DEFAULT_FORMAT,
    wide_panel: bool = False,
) -> TemplateGeometry:
    """Landscape page, map on the left, panel on the right."""
    panel_width = _panel_width(
        legend_width, _limits(CLASSIC_PANEL_WIDTH_MM, wide_panel)
    )
    width, height = landscape_size(page_format)
    return _right_panel(width, height, panel_width, config, panel)


def vertical_geometry(
    config: LayoutConfig,
    legend_width: float,
    legend_height: Optional[float] = None,
    panel: Optional[PanelInput] = None,
    page_format: str = DEFAULT_FORMAT,
    wide_panel: bool = False,
) -> TemplateGeometry:
    """Portrait page, map on the left, narrower panel on the right."""
    panel_width = _panel_width(
        legend_width, _limits(VERTICAL_PANEL_WIDTH_MM, wide_panel)
    )
    width, height = landscape_size(page_format)
    return _right_panel(height, width, panel_width, config, panel)


def legacy_geometry(
    config: LayoutConfig,
    legend_width: float,
    legend_height: Optional[float] = None,
    panel: Optional[PanelInput] = None,
    page_format: str = DEFAULT_FORMAT,
    wide_panel: bool = False,
) -> TemplateGeometry:
    """Fixed pre-adaptive A3 geometry (fallback only; always A3)."""
    return _stack_panel(PAGE_A3[0], PAGE_A3[1], LEGACY_MAP, LEGACY_PANEL, panel)
