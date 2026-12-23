# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Separate legend sheet: the last readability concession (QGIS-free).

When a legend does not fit any panel of any allowed format, the map sheet
keeps only a reference to it and the legend with its notes moves to a
sheet of its own: the title block on top, the legend below it in as few
columns as fit. The sheet has the format of the map sheet, landscape.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Mapping, Optional, Tuple

from ..geometry.page import landscape_size
from ..models import LayoutConfig, Rect
from ..text import NOTES_FONT_SIZE, notes_text
from ..text_fit import text_height
from .blocks import HeaderText, PanelInput
from .side_panel import HEADER_HEIGHT, PANEL_INSET_MM, header_height

LEGEND_SHEET_SUFFIX = "_legenda"
LEGEND_SHEET_TITLE = "%s – legenda"
# Gap (mm) between the title block and the legend, and the legend inset.
HEADER_GAP_MM = 6.0
LEGEND_INSET_MM = 4.0
NOTES_GAP_MM = 3.0
# Map sheet: size (mm) of the reference text that replaces the legend.
REFERENCE_SIZE = (60.0, 12.0)
REFERENCE_TEXT = "Legenda a poznámky: samostatný list\n„%s – legenda“"

LegendSizes = Mapping[int, Tuple[float, float]]


@dataclass(frozen=True)
class LegendSheetLayout:
    """Geometry and legend arrangement of one legend sheet."""

    page_format: str
    page_width: float
    page_height: float
    header_rect: Rect
    legend_rect: Rect
    font_size: Optional[float]
    columns: int
    legend_size: Tuple[float, float]
    notes_height: float


def legend_sheet_header(header: HeaderText) -> HeaderText:
    """Title block of the legend sheet: the map's, with “– legenda”."""
    return replace(header, title=LEGEND_SHEET_TITLE % header.title)


def legend_sheet_name(name: str) -> str:
    return name + LEGEND_SHEET_SUFFIX


def legend_sheet_geometry(
    config: LayoutConfig, page_format: str, header_h: float
) -> Tuple[float, float, Rect, Rect]:
    """(page width, page height, title block, legend region) of the sheet."""
    width, height = landscape_size(page_format)
    margin = config.margin_mm
    header = Rect(
        margin + PANEL_INSET_MM,
        margin + PANEL_INSET_MM,
        width - 2 * (margin + PANEL_INSET_MM),
        header_h,
    )
    top = header.bottom + HEADER_GAP_MM
    legend = Rect(
        margin + LEGEND_INSET_MM,
        top,
        width - 2 * (margin + LEGEND_INSET_MM),
        height - margin - LEGEND_INSET_MM - top,
    )
    return width, height, header, legend


def plan_legend_sheet(
    config: LayoutConfig,
    page_format: str,
    panel: Optional[PanelInput],
    sizes_by_font: Mapping[Optional[float], LegendSizes],
) -> Optional[LegendSheetLayout]:
    """The first arrangement (preferred font, fewest columns) that fits, or None."""
    header_h = HEADER_HEIGHT
    notes = ()
    if panel is not None:
        header = legend_sheet_header(panel.text.header)
        header_h = header_height(
            landscape_size(page_format)[0] - 2 * (config.margin_mm + PANEL_INSET_MM),
            header,
            panel.metrics,
        )
        notes = panel.text.notes
    width, height, header_rect, legend_rect = legend_sheet_geometry(
        config, page_format, header_h
    )
    notes_h = 0.0
    if notes and panel is not None:
        notes_h = NOTES_GAP_MM + text_height(
            notes_text(notes),
            legend_rect.width,
            NOTES_FONT_SIZE,
            panel.metrics,
            italic=True,
        )
    for font_size, sizes in sizes_by_font.items():
        for columns in sorted(sizes):
            legend_w, legend_h = sizes[columns]
            if (
                legend_w <= legend_rect.width
                and legend_h + notes_h <= legend_rect.height
            ):
                return LegendSheetLayout(
                    page_format=page_format,
                    page_width=width,
                    page_height=height,
                    header_rect=header_rect,
                    legend_rect=legend_rect,
                    font_size=font_size,
                    columns=columns,
                    legend_size=(legend_w, legend_h),
                    notes_height=notes_h,
                )
    return None
