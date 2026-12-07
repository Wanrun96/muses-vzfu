# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Side-panel templates: classic (A3 landscape), vertical (A3 portrait), legacy.

The three templates share one panel subdivision (header, legend, information
block stacked vertically) and one text arrangement, so they live together.
``legacy`` is the fixed pre-adaptive A3 geometry, used only as the explicit
``layout.templates.fallback`` when no adaptive candidate fits.
"""

from __future__ import annotations

from typing import List

from ..models import LayoutConfig, Rect
from .blocks import Align, HeaderText, TemplateGeometry, TextBlock

PAGE_A3 = (420.0, 297.0)
LEGACY_MAP = Rect(10.0, 10.0, 285.0, 277.0)
LEGACY_PANEL = Rect(300.0, 10.0, 110.0, 277.0)
HEADER_HEIGHT = 52
INFO_HEIGHT = 65


def _stack_panel(
    page_width: float, page_height: float, map_rect: Rect, panel: Rect
) -> TemplateGeometry:
    header = Rect(panel.x + 2, panel.y + 2, panel.width - 4, HEADER_HEIGHT)
    legend = Rect(
        panel.x + 2,
        header.bottom + 3,
        panel.width - 4,
        panel.height - HEADER_HEIGHT - INFO_HEIGHT - 9,
    )
    info = Rect(panel.x + 2, panel.bottom - 67, panel.width - 4, INFO_HEIGHT)
    return TemplateGeometry(
        page_width, page_height, map_rect, panel, header, legend, info
    )


def _right_panel(
    page_width: float, page_height: float, panel_width: float, config: LayoutConfig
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
    return _stack_panel(page_width, page_height, map_rect, panel)


def classic_geometry(config: LayoutConfig, legend_width: float) -> TemplateGeometry:
    panel_width = min(130.0, max(86.0, legend_width + 4.0))
    return _right_panel(PAGE_A3[0], PAGE_A3[1], panel_width, config)


def vertical_geometry(config: LayoutConfig, legend_width: float) -> TemplateGeometry:
    panel_width = min(104.0, max(82.0, legend_width + 4.0))
    return _right_panel(PAGE_A3[1], PAGE_A3[0], panel_width, config)


def legacy_geometry(config: LayoutConfig, legend_width: float) -> TemplateGeometry:
    return _stack_panel(PAGE_A3[0], PAGE_A3[1], LEGACY_MAP, LEGACY_PANEL)


def header_blocks(header: Rect, content: HeaderText) -> List[TextBlock]:
    """Title block text for side-panel templates."""
    x, width = header.x + 2, header.width - 4
    blocks = [
        TextBlock(
            content.project_title,
            Rect(x, header.y + 2, width, 12),
            9,
            True,
            align=Align.CENTER,
        ),
    ]
    if content.part:
        blocks.append(
            TextBlock(
                content.head, Rect(x, header.y + 14, width, 8), 7.5, align=Align.CENTER
            )
        )
        blocks.append(
            TextBlock(
                content.part,
                Rect(x, header.y + 22, width, 7),
                7,
                italic=True,
                align=Align.CENTER,
            )
        )
        code_y = header.y + 30
    else:
        blocks.append(
            TextBlock(
                content.head, Rect(x, header.y + 16, width, 8), 8, align=Align.CENTER
            )
        )
        code_y = header.y + 25
    blocks.append(
        TextBlock(
            content.designation, Rect(x, code_y, width, 9), 10, True, align=Align.CENTER
        )
    )
    blocks.append(
        TextBlock(
            content.title,
            Rect(x, code_y + 9, width, max(8, header.bottom - code_y - 11)),
            9.5 if len(content.title) < 90 else 8,
            True,
            align=Align.CENTER,
        )
    )
    return blocks


def metadata_blocks(info: Rect, info_text: str, source: str) -> List[TextBlock]:
    """Information block and optional data-source note for side-panel templates."""
    blocks = [
        TextBlock(info_text, Rect(info.x + 3, info.y + 3, info.width - 6, 44), 7.5)
    ]
    if source:
        blocks.append(
            TextBlock(
                "Zdroj údajov: " + source,
                Rect(info.x + 3, info.bottom - 18, info.width - 6, 15),
                7,
                italic=True,
            )
        )
    return blocks
