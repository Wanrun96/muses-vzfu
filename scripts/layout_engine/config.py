"""Parsing and validation for the optional ``layout`` site YAML section."""

from __future__ import annotations

import math
from typing import Any, Mapping

from .exceptions import LayoutConfigurationError
from .models import LayoutConfig, Orientation, Template


def _number(section: Mapping[str, Any], key: str, default: float) -> float:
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


def parse_layout_config(value: Any = None) -> LayoutConfig:
    """Validate a site's ``layout`` mapping and return typed engine options."""
    if value is None:
        value = {}
    if not isinstance(value, Mapping):
        raise LayoutConfigurationError("layout must be a YAML mapping")

    page = value.get("page", {})
    templates = value.get("templates", {})
    map_options = value.get("map", {})
    scale = value.get("scale", {})
    legend = value.get("legend", {})
    scoring = value.get("scoring", {})
    export = value.get("export", {})
    for key, section in (
        ("page", page),
        ("templates", templates),
        ("map", map_options),
        ("scale", scale),
        ("legend", legend),
        ("scoring", scoring),
        ("export", export),
    ):
        if not isinstance(section, Mapping):
            raise LayoutConfigurationError("layout.%s must be a YAML mapping" % key)

    try:
        orientation = Orientation(page.get("orientation", "auto"))
    except (TypeError, ValueError):
        raise LayoutConfigurationError(
            "layout.page.orientation must be auto, landscape, or portrait"
        )
    page_format = page.get("format", "A3")
    if page_format != "A3":
        raise LayoutConfigurationError("layout.page.format must be A3")

    allowed = templates.get(
        "allowed", ["classic", "horizontal", "vertical"]
    )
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
    if font_size < 7:
        raise LayoutConfigurationError(
            "layout.legend.minimum_font_size cannot be below 7 pt"
        )
    if preferred_font_size < font_size:
        raise LayoutConfigurationError(
            "layout.legend.font_size cannot be below minimum_font_size"
        )
    if target_area_ratio <= 0 or target_area_ratio > 1:
        raise LayoutConfigurationError(
            "layout.map.target_area_ratio must be in (0, 1]"
        )

    scales = scale.get(
        "allowed",
        [1000, 2000, 5000, 10000, 15000, 20000, 25000, 50000, 75000,
         100000, 150000, 200000],
    )
    if not isinstance(scales, (list, tuple)) or not scales:
        raise LayoutConfigurationError("layout.scale.allowed must be a non-empty list")
    if any(
        isinstance(item, bool) or not isinstance(item, int) or item <= 0
        for item in scales
    ):
        raise LayoutConfigurationError(
            "layout.scale.allowed must contain positive integer denominators"
        )
    allowed_scales = tuple(sorted(set(scales)))

    max_columns = legend.get("max_columns", 3)
    if isinstance(max_columns, bool) or not isinstance(max_columns, int):
        raise LayoutConfigurationError("layout.legend.max_columns must be an integer")
    if not 1 <= max_columns <= 3:
        raise LayoutConfigurationError(
            "layout.legend.max_columns must be between 1 and 3"
        )

    pdf_dpi = export.get("pdf_dpi", 300)
    png_dpi = export.get("png_dpi", 110)
    if any(
        isinstance(dpi, bool) or not isinstance(dpi, int) or dpi <= 0
        for dpi in (pdf_dpi, png_dpi)
    ):
        raise LayoutConfigurationError(
            "layout.export.pdf_dpi and png_dpi must be positive integers"
        )

    weights = [
        _number(scoring, name, default)
        for name, default in (
            ("territory_size", 0.30),
            ("space_efficiency", 0.25),
            ("readability", 0.15),
            ("map_area", 0.15),
            ("series_consistency", 0.10),
            ("visual_balance", 0.05),
        )
    ]
    if any(weight < 0 for weight in weights) or sum(weights) <= 0:
        raise LayoutConfigurationError(
            "layout.scoring weights must be non-negative with a positive sum"
        )
    total = sum(weights)
    normalized = [weight / total for weight in weights]

    preferred_minimum = scale.get("preferred_is_minimum", False)
    if not isinstance(preferred_minimum, bool):
        raise LayoutConfigurationError(
            "layout.scale.preferred_is_minimum must be a boolean"
        )

    return LayoutConfig(
        page_format=page_format,
        orientation=orientation,
        allowed_templates=allowed_templates,
        fallback_template=fallback,
        margin_mm=margin,
        gap_mm=gap,
        extent_padding=padding,
        preferred_scale_is_minimum=preferred_minimum,
        target_area_ratio=target_area_ratio,
        allowed_scales=allowed_scales,
        min_legend_font_size=font_size,
        legend_font_size=preferred_font_size,
        max_legend_columns=max_columns,
        pdf_dpi=pdf_dpi,
        png_dpi=png_dpi,
        territory_weight=normalized[0],
        space_weight=normalized[1],
        readability_weight=normalized[2],
        map_area_weight=normalized[3],
        series_weight=normalized[4],
        balance_weight=normalized[5],
    )
