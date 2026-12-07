# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Value objects shared by all sheet templates."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import List, Sequence, Tuple

from ..models import Rect
from ..text_fit import TextMetrics, text_height


class Align(str, Enum):
    LEFT = "left"
    CENTER = "center"


@dataclass(frozen=True)
class TextBlock:
    """One text item: content, box and typography, independent of QGIS."""

    text: str
    rect: Rect
    size: float = 9.0
    bold: bool = False
    italic: bool = False
    align: Align = Align.LEFT


@dataclass(frozen=True)
class TemplateGeometry:
    """Page size and the fixed regions of one template."""

    page_width: float
    page_height: float
    map_rect: Rect
    panel_rect: Rect
    header_rect: Rect
    legend_rect: Rect
    info_rect: Rect

    @property
    def content_regions(self) -> Tuple[Rect, Rect, Rect, Rect]:
        """Regions counted as occupied page area."""
        return self.map_rect, self.header_rect, self.legend_rect, self.info_rect


@dataclass(frozen=True)
class HeaderText:
    """Text content of the sheet header (title block)."""

    project_title: str
    head: str
    part: str | None
    designation: str
    title: str


@dataclass(frozen=True)
class TextSpec:
    """A text block before placement: content, typography, space above it."""

    text: str
    size: float
    bold: bool = False
    italic: bool = False
    align: Align = Align.LEFT
    gap_before: float = 0.0


def stack_blocks(
    x: float, y: float, width: float, specs: Sequence[TextSpec], metrics: TextMetrics
) -> Tuple[List[TextBlock], float]:
    """Stack blocks top-down, each exactly as tall as its measured, wrapped text.

    Returns the blocks and the bottom of the last one.
    """
    blocks: List[TextBlock] = []
    cursor = y
    for spec in specs:
        cursor += spec.gap_before
        height = text_height(
            spec.text, width, spec.size, metrics, spec.bold, spec.italic
        )
        blocks.append(
            TextBlock(
                spec.text,
                Rect(x, cursor, width, height),
                spec.size,
                spec.bold,
                spec.italic,
                spec.align,
            )
        )
        cursor += height
    return blocks, cursor


@dataclass(frozen=True)
class PanelText:
    """Text of the information panel, measured while planning candidates.

    ``info`` is the information block rendered with the widest scale label, so
    its measured height holds for every candidate scale.
    """

    header: HeaderText
    info: str
    source: str
    notes: Tuple[str, ...] = ()


@dataclass(frozen=True)
class PanelInput:
    """Panel text plus the metrics that measure it."""

    text: PanelText
    metrics: TextMetrics
