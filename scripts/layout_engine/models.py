# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Typed, QGIS-independent models for adaptive layout planning.

Everything in this module is plain Python so it can be imported and tested
without PyQGIS. QGIS objects (layers, rectangles) only travel through the
rendering context as opaque values.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Tuple

Bounds = Tuple[float, float, float, float]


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
    """Axis-aligned rectangle in layout millimetres (origin top-left)."""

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
    """Validated options of the site's ``layout`` YAML section."""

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
        30000,
        40000,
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

    @property
    def effective_legend_font_size(self) -> float:
        """Legend label size actually used: never below the configured minimum."""
        return max(self.legend_font_size, self.min_legend_font_size)


@dataclass(frozen=True)
class TypographyConfig:
    """Fixed typographic constants of the sheet template (not YAML-configurable)."""

    font_family: str = "Arial"
    legend_title: str = "Legenda"
    legend_title_size: float = 10.0
    legend_group_size: float = 8.0
    legend_subgroup_size: float = 8.0
    legend_symbol_width: float = 7.0
    legend_symbol_height: float = 3.6
    legend_max_symbol_size: float = 10.0
    legend_wrap_string: str = "~"
    legend_label_wrap: int = 58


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
    extent: Bounds
    extent_fill_ratio: float
    territory_size_mm2: float
    map_area_ratio: float
    unused_page_area_ratio: float
    score: float
    legend_columns: int = 1
    rejection_reasons: Tuple[str, ...] = ()
    # Height reserved for the notes under the legend, measured at this
    # candidate's legend width; None when legend sizes already include notes.
    notes_height_mm: Optional[float] = None

    @property
    def page_rect(self) -> Rect:
        return Rect(0.0, 0.0, self.page_width_mm, self.page_height_mm)


@dataclass(frozen=True)
class SheetConfig:
    """Resolved identity of one sheet: what the header and file name show."""

    code: str
    title: str
    kind: str
    head: str
    part: Optional[str]
    output_filename: Optional[str] = None


@dataclass(frozen=True)
class SiteMetadata:
    """Cadastral and authorship data printed in the information block."""

    cadastral_name: str
    cadastral_code: str
    municipality: str
    municipality_code: Optional[str]
    district: str
    region: str
    date: str = ""
    author: str = ""

    @classmethod
    def from_site(
        cls, ku: Mapping[str, object], date: object = "", author: object = ""
    ) -> "SiteMetadata":
        """Build from the ``ku`` section of the site YAML."""
        return cls(
            cadastral_name=str(ku["nazov"]),
            cadastral_code=str(ku["kod"]),
            municipality=str(ku["obec"]),
            municipality_code=(str(ku["kod_obce"]) if ku.get("kod_obce") else None),
            district=str(ku["okres"]),
            region=str(ku["kraj"]),
            date=str(date or ""),
            author=str(author or ""),
        )


@dataclass(frozen=True)
class ContentMeasurement:
    """Measured size of the variable-size sheet content.

    ``legend_sizes`` maps a legend column count to the minimum (width, height)
    in millimetres of legend plus notes block.
    """

    legend_sizes: Mapping[int, Tuple[float, float]]
    notes_height_mm: float
    legend_font_size: float
    # ``templates.PanelInput`` (typed loosely: models must not import
    # templates). When set, ``legend_sizes`` exclude the notes, which are
    # measured per candidate at the candidate's legend width.
    panel: Any = None


class CheckStatus(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    NOT_CHECKED = "not_checked"


@dataclass(frozen=True)
class CheckResult:
    """Outcome of one validation check. ``NOT_CHECKED`` is never a success."""

    name: str
    status: CheckStatus
    details: Tuple[str, ...] = ()

    @property
    def failed(self) -> bool:
        return self.status == CheckStatus.FAILED


@dataclass(frozen=True)
class ValidationResult:
    """All checks executed (or explicitly skipped) for one rendered sheet."""

    checks: Tuple[CheckResult, ...]
    missing_required_elements: Tuple[str, ...] = ()
    invalid_overlaps: Optional[int] = None
    # Measurements for the report (decoration placement, panel fill, the
    # candidates rejected while planning or rendering); never affects status.
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    @property
    def failures(self) -> Tuple[CheckResult, ...]:
        return tuple(check for check in self.checks if check.failed)

    @property
    def passed(self) -> bool:
        return not self.failures

    @property
    def status(self) -> str:
        return CheckStatus.PASSED.value if self.passed else CheckStatus.FAILED.value

    def check(self, name: str) -> Optional[CheckResult]:
        return next((item for item in self.checks if item.name == name), None)

    def as_dict(self) -> Dict[str, str]:
        return {item.name: item.status.value for item in self.checks}


@dataclass(frozen=True)
class OutputPaths:
    """Final and temporary locations of one sheet's outputs."""

    pdf: Path
    png: Path
    report: Path
    temporary_pdf: Path
    temporary_png: Path


@dataclass(frozen=True)
class ExportResult:
    """Verified outputs of one sheet; created only when every export succeeded."""

    paths: OutputPaths
    pdf_status: str
    png_status: str
    pdf_dpi: int
    png_dpi: int
    png_size_px: Tuple[int, int] = field(default=(0, 0))

    @property
    def pdf_path(self) -> Path:
        return self.paths.pdf

    @property
    def png_path(self) -> Path:
        return self.paths.png
