# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Value objects shared by all sheet templates."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Tuple

from ..models import Rect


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
