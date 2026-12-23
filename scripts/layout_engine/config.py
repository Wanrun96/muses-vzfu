# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Parsing and validation for the optional ``layout`` site YAML section.

Sections are validated in a fixed order so the first reported error for a
given input stays stable.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Mapping, Optional, Tuple

from .exceptions import LayoutConfigurationError
from .geometry.page import DEFAULT_FORMAT, FORMAT_ORDER
from .models import LayoutConfig, Orientation, Template

SECTIONS = ("page", "templates", "map", "scale", "legend", "scoring", "export")
DEFAULT_TEMPLATES = ["classic", "horizontal", "vertical"]
DEFAULT_SCALES = list(LayoutConfig().allowed_scales)
SCORING_DEFAULTS = (
    ("territory_size", 0.30),
    ("space_efficiency", 0.25),
    ("readability", 0.15),
    ("map_area", 0.15),
    ("series_consistency", 0.10),
    ("visual_balance", 0.05),
)
MINIMUM_LEGEND_FONT_PT = 7

Section = Mapping[str, Any]


def _number(section: Section, key: str, default: float) -> float:
    value = section.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LayoutConfigurationError("layout.%s must be a number" % key)
    result = float(value)
    if not math.isfinite(result):
        raise LayoutConfigurationError("layout.%s must be finite" % key)
    return result


def _template(value: Any, field: str) -> Template:
    try:
        return Template(value)
    except (ValueError, TypeError):
        raise LayoutConfigurationError(
            "layout.%s must be one of %s"
            % (field, ", ".join(item.value for item in Template))
        )


def _sections(value: Any) -> Dict[str, Section]:
    if value is None:
        value = {}
    if not isinstance(value, Mapping):
        raise LayoutConfigurationError("layout must be a YAML mapping")
    sections = {key: value.get(key, {}) for key in SECTIONS}
    for key in SECTIONS:
        if not isinstance(sections[key], Mapping):
            raise LayoutConfigurationError("layout.%s must be a YAML mapping" % key)
    return sections


def _page(page: Section) -> Dict[str, Any]:
    try:
        orientation = Orientation(page.get("orientation", "auto"))
    except (TypeError, ValueError):
        raise LayoutConfigurationError(
            "layout.page.orientation must be auto, landscape, or portrait"
        )
    formats = _page_formats(page.get("format", DEFAULT_FORMAT))
    atlas = page.get("atlas", False)
    if not isinstance(atlas, bool):
        raise LayoutConfigurationError("layout.page.atlas must be a boolean")
    overlap = _number(page, "atlas_overlap", 0.05)
    if not 0 <= overlap < 0.5:
        raise LayoutConfigurationError("layout.page.atlas_overlap must be in [0, 0.5)")
    return {
        "orientation": orientation,
        "page_format": formats[0],
        "page_formats": formats,
        "atlas": atlas,
        "atlas_overlap": overlap,
    }


def _page_formats(value: Any) -> Tuple[str, ...]:
    """One format or a list of them, ordered smallest first (A3 before A2)."""
    items = [value] if isinstance(value, str) else value
    if not isinstance(items, (list, tuple)) or not items:
        raise LayoutConfigurationError(
            "layout.page.format must be a format or a non-empty list of formats"
        )
    if any(item not in FORMAT_ORDER for item in items):
        raise LayoutConfigurationError(
            "layout.page.format must be one of %s" % ", ".join(FORMAT_ORDER)
        )
    return tuple(item for item in FORMAT_ORDER if item in items)


def _templates(templates: Section) -> Dict[str, Any]:
    allowed = templates.get("allowed", DEFAULT_TEMPLATES)
    if not isinstance(allowed, (list, tuple)) or not allowed:
        raise LayoutConfigurationError(
            "layout.templates.allowed must be a non-empty list"
        )
    allowed_templates = tuple(
        dict.fromkeys(_template(item, "templates.allowed") for item in allowed)
    )
    if Template.LEGACY in allowed_templates:
        raise LayoutConfigurationError(
            "layout.templates.allowed cannot include legacy; use templates.fallback"
        )
    fallback = _template(templates.get("fallback", "legacy"), "templates.fallback")
    return {"allowed_templates": allowed_templates, "fallback_template": fallback}


def _dimensions(page: Section, map_options: Section, legend: Section) -> Dict[str, Any]:
    margin = _number(page, "margin_mm", 8.0)
    gap = _number(page, "gap_mm", 4.0)
    padding = _number(map_options, "extent_padding", 0.04)
    font_size = _number(legend, "minimum_font_size", 7.0)
    preferred_font_size = _number(legend, "font_size", 8.0)
    target_area_ratio = _number(map_options, "target_area_ratio", 0.65)
    if margin < 0 or gap < 0:
        raise LayoutConfigurationError(
            "layout page margins and gaps cannot be negative"
        )
    if padding < 0 or padding >= 1:
        raise LayoutConfigurationError("layout.map.extent_padding must be in [0, 1)")
    if font_size < MINIMUM_LEGEND_FONT_PT:
        raise LayoutConfigurationError(
            "layout.legend.minimum_font_size cannot be below 7 pt"
        )
    if preferred_font_size < font_size:
        raise LayoutConfigurationError(
            "layout.legend.font_size cannot be below minimum_font_size"
        )
    if target_area_ratio <= 0 or target_area_ratio > 1:
        raise LayoutConfigurationError("layout.map.target_area_ratio must be in (0, 1]")
    return {
        "margin_mm": margin,
        "gap_mm": gap,
        "extent_padding": padding,
        "min_legend_font_size": font_size,
        "legend_font_size": preferred_font_size,
        "target_area_ratio": target_area_ratio,
    }


def _scales(scale: Section) -> Tuple[int, ...]:
    scales = scale.get("allowed", DEFAULT_SCALES)
    if not isinstance(scales, (list, tuple)) or not scales:
        raise LayoutConfigurationError("layout.scale.allowed must be a non-empty list")
    if any(
        isinstance(item, bool) or not isinstance(item, int) or item <= 0
        for item in scales
    ):
        raise LayoutConfigurationError(
            "layout.scale.allowed must contain positive integer denominators"
        )
    return tuple(sorted(set(scales)))


def _max_columns(legend: Section) -> int:
    max_columns = legend.get("max_columns", 3)
    if isinstance(max_columns, bool) or not isinstance(max_columns, int):
        raise LayoutConfigurationError("layout.legend.max_columns must be an integer")
    if not 1 <= max_columns <= 3:
        raise LayoutConfigurationError(
            "layout.legend.max_columns must be between 1 and 3"
        )
    return max_columns


def _dpi(export: Section) -> Dict[str, int]:
    pdf_dpi = export.get("pdf_dpi", 300)
    png_dpi = export.get("png_dpi", 110)
    if any(
        isinstance(dpi, bool) or not isinstance(dpi, int) or dpi <= 0
        for dpi in (pdf_dpi, png_dpi)
    ):
        raise LayoutConfigurationError(
            "layout.export.pdf_dpi and png_dpi must be positive integers"
        )
    return {"pdf_dpi": pdf_dpi, "png_dpi": png_dpi}


def _weights(scoring: Section) -> Dict[str, float]:
    weights = [_number(scoring, name, default) for name, default in SCORING_DEFAULTS]
    if any(weight < 0 for weight in weights) or sum(weights) <= 0:
        raise LayoutConfigurationError(
            "layout.scoring weights must be non-negative with a positive sum"
        )
    total = sum(weights)
    normalized = [weight / total for weight in weights]
    names = (
        "territory_weight",
        "space_weight",
        "readability_weight",
        "map_area_weight",
        "series_weight",
        "balance_weight",
    )
    return dict(zip(names, normalized))


def _preferred_is_minimum(scale: Section) -> bool:
    preferred_minimum = scale.get("preferred_is_minimum", False)
    if not isinstance(preferred_minimum, bool):
        raise LayoutConfigurationError(
            "layout.scale.preferred_is_minimum must be a boolean"
        )
    return preferred_minimum


def _series_scale(scale: Section) -> Optional[int]:
    series = scale.get("series")
    if series is None:
        return None
    if isinstance(series, bool) or not isinstance(series, int) or series <= 0:
        raise LayoutConfigurationError(
            "layout.scale.series must be a positive integer denominator"
        )
    return series


def parse_layout_config(value: Any = None) -> LayoutConfig:
    """Validate a site's ``layout`` mapping and return typed engine options."""
    sections = _sections(value)
    options: Dict[str, Any] = {}
    options.update(_page(sections["page"]))
    options.update(_templates(sections["templates"]))
    options.update(_dimensions(sections["page"], sections["map"], sections["legend"]))
    options["allowed_scales"] = _scales(sections["scale"])
    options["max_legend_columns"] = _max_columns(sections["legend"])
    options.update(_dpi(sections["export"]))
    options.update(_weights(sections["scoring"]))
    options["preferred_scale_is_minimum"] = _preferred_is_minimum(sections["scale"])
    options["series_scale"] = _series_scale(sections["scale"])
    return LayoutConfig(**options)
