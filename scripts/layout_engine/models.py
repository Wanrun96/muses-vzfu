"""Typed, QGIS-independent models for adaptive layout planning."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Tuple


class Orientation(str, Enum):
    AUTO = "auto"
    LANDSCAPE = "landscape"
    PORTRAIT = "portrait"


class Template(str, Enum):
    CLASSIC = "classic"
    HORIZONTAL = "horizontal"
    VERTICAL = "vertical"
    LEGACY = "legacy"


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    width: float
    height: float

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    @property
    def area(self) -> float:
        return self.width * self.height

    def contains(self, other: "Rect", tolerance: float = 1e-6) -> bool:
        return (
            other.x >= self.x - tolerance
            and other.y >= self.y - tolerance
            and other.right <= self.right + tolerance
            and other.bottom <= self.bottom + tolerance
        )

    def overlaps(self, other: "Rect", tolerance: float = 1e-6) -> bool:
        return (
            self.x < other.right - tolerance
            and self.right > other.x + tolerance
            and self.y < other.bottom - tolerance
            and self.bottom > other.y + tolerance
        )


@dataclass(frozen=True)
class LayoutConfig:
    page_format: str = "A3"
    orientation: Orientation = Orientation.AUTO
    allowed_templates: Tuple[Template, ...] = (
        Template.CLASSIC,
        Template.HORIZONTAL,
        Template.VERTICAL,
    )
    fallback_template: Template = Template.LEGACY
    margin_mm: float = 8.0
    gap_mm: float = 4.0
    extent_padding: float = 0.04
    preferred_scale_is_minimum: bool = False
    target_area_ratio: float = 0.65
    allowed_scales: Tuple[int, ...] = (
        1000,
        2000,
        5000,
        10000,
        15000,
        20000,
        25000,
        50000,
        75000,
        100000,
        150000,
        200000,
    )
    min_legend_font_size: float = 7.0
    legend_font_size: float = 8.0
    max_legend_columns: int = 3
    pdf_dpi: int = 300
    png_dpi: int = 110
    territory_weight: float = 0.30
    space_weight: float = 0.25
    readability_weight: float = 0.15
    map_area_weight: float = 0.15
    series_weight: float = 0.10
    balance_weight: float = 0.05


@dataclass(frozen=True)
class LayoutCandidate:
    template: Template
    orientation: Orientation
    page_width_mm: float
    page_height_mm: float
    map_rect: Rect
    panel_rect: Rect
    header_rect: Rect
    legend_rect: Rect
    info_rect: Rect
    scale: int
    extent: Tuple[float, float, float, float]
    extent_fill_ratio: float
    territory_size_mm2: float
    map_area_ratio: float
    unused_page_area_ratio: float
    score: float
    legend_columns: int = 1
    rejection_reasons: Tuple[str, ...] = ()

    @property
    def page_rect(self) -> Rect:
        return Rect(0.0, 0.0, self.page_width_mm, self.page_height_mm)
