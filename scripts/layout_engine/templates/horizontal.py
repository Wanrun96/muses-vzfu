# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Horizontal template: full-width map above a bottom band (header|legend|info)."""

from __future__ import annotations

from typing import List

from ..models import LayoutConfig, Rect
from .blocks import Align, HeaderText, TemplateGeometry, TextBlock
from .side_panel import PAGE_A3

PANEL_HEIGHT = 78.0


def horizontal_geometry(config: LayoutConfig, legend_width: float) -> TemplateGeometry:
    margin, gap = config.margin_mm, config.gap_mm
    page_width, page_height = PAGE_A3
    panel = Rect(
        margin,
        page_height - margin - PANEL_HEIGHT,
        page_width - 2 * margin,
        PANEL_HEIGHT,
    )
    map_rect = Rect(margin, margin, page_width - 2 * margin, panel.y - gap - margin)
    header = Rect(panel.x + 2, panel.y + 3, 96, panel.height - 6)
    info = Rect(panel.right - 91, panel.y + 3, 89, panel.height - 6)
    legend = Rect(
        header.right + 3,
        panel.y + 3,
        info.x - header.right - 6,
        panel.height - 6,
    )
    return TemplateGeometry(
        page_width, page_height, map_rect, panel, header, legend, info
    )


def header_blocks(header: Rect, content: HeaderText) -> List[TextBlock]:
    """Title block text for the horizontal template's left band cell."""
    x, width = header.x + 2, header.width - 4
    blocks = [
        TextBlock(
            content.project_title,
            Rect(x, header.y + 2, width, 14),
            8.5,
            True,
            align=Align.CENTER,
        ),
    ]
    header_y = header.y + 17
    blocks.append(
        TextBlock(content.head, Rect(x, header_y, width, 12), 7, align=Align.CENTER)
    )
    if content.part:
        blocks.append(
            TextBlock(
                content.part,
                Rect(x, header_y + 12, width, 8),
                7,
                italic=True,
                align=Align.CENTER,
            )
        )
        header_y += 20
    blocks.append(
        TextBlock(
            content.designation,
            Rect(x, header_y, width, 10),
            8.5,
            True,
            align=Align.CENTER,
        )
    )
    blocks.append(
        TextBlock(
            content.title,
            Rect(x, header_y + 10, width, max(8, header.bottom - header_y - 12)),
            8.5 if len(content.title) < 70 else 7,
            True,
            align=Align.CENTER,
        )
    )
    return blocks


def metadata_blocks(info: Rect, info_text: str, source: str) -> List[TextBlock]:
    """Information block and optional data-source note for the bottom band."""
    blocks = [
        TextBlock(
            info_text,
            Rect(
                info.x + 2,
                info.y + 2,
                info.width - 4,
                info.height - (15 if source else 4),
            ),
            7,
        )
    ]
    if source:
        blocks.append(
            TextBlock(
                "Zdroj údajov: " + source,
                Rect(info.x + 2, info.bottom - 14, info.width - 4, 13),
                7,
                italic=True,
            )
        )
    return blocks
