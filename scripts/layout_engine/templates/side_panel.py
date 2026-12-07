# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Side-panel templates: classic (A3 landscape), vertical (A3 portrait), legacy.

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

PAGE_A3 = (420.0, 297.0)
LEGACY_MAP = Rect(10.0, 10.0, 285.0, 277.0)
LEGACY_PANEL = Rect(300.0, 10.0, 110.0, 277.0)
HEADER_HEIGHT = 52
INFO_HEIGHT = 65
BOX_PADDING_MM = 3.0
HEADER_TEXT_INSET_MM = 2.0
INFO_TEXT_INSET_MM = 3.0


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
    header_h, info_h = _box_heights(boxes, panel.width - 4)
    header = Rect(panel.x + 2, panel.y + 2, panel.width - 4, header_h)
    legend = Rect(
        panel.x + 2,
        header.bottom + 3,
        panel.width - 4,
        panel.height - header_h - info_h - 9,
    )
    info = Rect(panel.x + 2, panel.bottom - info_h - 2, panel.width - 4, info_h)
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


def classic_geometry(
    config: LayoutConfig,
    legend_width: float,
    legend_height: Optional[float] = None,
    panel: Optional[PanelInput] = None,
) -> TemplateGeometry:
    panel_width = min(130.0, max(86.0, legend_width + 4.0))
    return _right_panel(PAGE_A3[0], PAGE_A3[1], panel_width, config, panel)


def vertical_geometry(
    config: LayoutConfig,
    legend_width: float,
    legend_height: Optional[float] = None,
    panel: Optional[PanelInput] = None,
) -> TemplateGeometry:
    panel_width = min(104.0, max(82.0, legend_width + 4.0))
    return _right_panel(PAGE_A3[1], PAGE_A3[0], panel_width, config, panel)


def legacy_geometry(
    config: LayoutConfig,
    legend_width: float,
    legend_height: Optional[float] = None,
    panel: Optional[PanelInput] = None,
) -> TemplateGeometry:
    return _stack_panel(PAGE_A3[0], PAGE_A3[1], LEGACY_MAP, LEGACY_PANEL, panel)
