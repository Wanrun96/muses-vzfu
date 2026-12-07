# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Deterministic, QGIS-independent generation and selection of layout candidates."""

from __future__ import annotations

import math
from typing import Iterable, List, Mapping, Optional, Sequence, Tuple

from .exceptions import LayoutValidationError
from .geometry.extent import centered_extent, extent_fill_ratio, normalize_bounds
from .geometry.occupancy import area_ratio, displayed_territory_mm2, unused_area_ratio
from .geometry.orientation import orientation_allowed, page_orientation
from .geometry.scale import required_scale, select_standard_scale
from .models import Bounds, LayoutCandidate, LayoutConfig, Orientation, Template
from .scoring import score_candidates
from .templates import template_geometry
from .validation.geometry import validate_candidate

DEFAULT_LEGEND_SIZES = {1: (50.0, 80.0), 2: (70.0, 45.0), 3: (90.0, 32.0)}
FALLBACK_REASON = "adaptive candidates failed validation"
LegendSizes = Mapping[int, Tuple[float, float]]


def _build_candidate(
    template: Template,
    columns: int,
    legend_size: Tuple[float, float],
    bounds: Bounds,
    territory_area_m2: float,
    preferred_scale: int,
    config: LayoutConfig,
    fallback: bool,
) -> Optional[LayoutCandidate]:
    """One candidate for template/column count, or None if it cannot fit."""
    legend_width, legend_height = legend_size
    geometry = template_geometry(template, config, legend_width)
    map_rect, legend_rect = geometry.map_rect, geometry.legend_rect
    if min(map_rect.width, map_rect.height) <= 0:
        return None
    if (
        legend_width <= 0
        or legend_height <= 0
        or legend_width > legend_rect.width
        or legend_height > legend_rect.height
    ):
        return None
    width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
    scale_floor = required_scale(width, height, map_rect, config.extent_padding)
    if config.preferred_scale_is_minimum:
        scale_floor = max(scale_floor, preferred_scale)
    scale = select_standard_scale(config.allowed_scales, scale_floor)
    if scale is None:
        return None
    page_w, page_h = geometry.page_width, geometry.page_height
    return LayoutCandidate(
        template=template,
        # Kept from the pre-refactoring engine: fallback candidates were always
        # reported as landscape (true for the default legacy fallback).
        orientation=Orientation.LANDSCAPE
        if fallback
        else page_orientation(page_w, page_h),
        page_width_mm=page_w,
        page_height_mm=page_h,
        map_rect=map_rect,
        panel_rect=geometry.panel_rect,
        header_rect=geometry.header_rect,
        legend_rect=legend_rect,
        info_rect=geometry.info_rect,
        scale=scale,
        extent=centered_extent(bounds, map_rect, scale),
        extent_fill_ratio=extent_fill_ratio(bounds, map_rect, scale),
        territory_size_mm2=displayed_territory_mm2(
            territory_area_m2, width * height, scale
        ),
        map_area_ratio=area_ratio(map_rect, page_w, page_h),
        unused_page_area_ratio=unused_area_ratio(
            geometry.content_regions, page_w, page_h
        ),
        score=0.0,
        legend_columns=columns,
        rejection_reasons=(FALLBACK_REASON,) if fallback else (),
    )


def _template_candidates(
    template: Template,
    sizes: LegendSizes,
    bounds: Bounds,
    territory_area_m2: float,
    preferred_scale: int,
    config: LayoutConfig,
    fallback: bool = False,
) -> List[LayoutCandidate]:
    result = []
    if not orientation_allowed(template, config):
        return result
    for columns in range(1, min(config.max_legend_columns, 3) + 1):
        measured = sizes.get(columns)
        if measured is None:
            continue
        candidate = _build_candidate(
            template,
            columns,
            measured,
            bounds,
            territory_area_m2,
            preferred_scale,
            config,
            fallback,
        )
        if candidate is not None and not validate_candidate(candidate, bounds):
            result.append(candidate)
    return result


def create_candidates(
    bounds: Sequence[float],
    territory_area_m2: float,
    preferred_scale: int,
    config: LayoutConfig,
    legend_sizes: Optional[LegendSizes] = None,
) -> List[LayoutCandidate]:
    """Generate only geometrically complete candidates that fit measured legend sizes.

    ``legend_sizes`` maps a column count to the rendered legend's minimum
    (width, height) in millimetres. If omitted, conservative estimates are used.
    The fallback template is tried only when no allowed template fits.
    """
    normalized = normalize_bounds(bounds)
    if isinstance(preferred_scale, bool) or preferred_scale <= 0:
        raise ValueError("preferred_scale must be a positive denominator")
    if not math.isfinite(territory_area_m2) or territory_area_m2 <= 0:
        raise ValueError("territory_area_m2 must be positive and finite")
    sizes = dict(legend_sizes or DEFAULT_LEGEND_SIZES)
    result: List[LayoutCandidate] = []
    for template in config.allowed_templates:
        result.extend(
            _template_candidates(
                template, sizes, normalized, territory_area_m2, preferred_scale, config
            )
        )
    if not result and config.fallback_template not in config.allowed_templates:
        result = _template_candidates(
            config.fallback_template,
            sizes,
            normalized,
            territory_area_m2,
            preferred_scale,
            config,
            fallback=True,
        )
    width, height = normalized[2] - normalized[0], normalized[3] - normalized[1]
    return score_candidates(result, width / height, config)


def select_candidate(candidates: Iterable[LayoutCandidate]) -> LayoutCandidate:
    """Select a valid candidate deterministically by score, scale, then template."""
    valid = list(candidates)
    if not valid:
        raise LayoutValidationError(
            "no valid layout candidate can display the full extent"
        )
    return max(
        valid,
        key=lambda item: (
            round(item.score, 12),
            -item.scale,
            item.territory_size_mm2,
            item.map_rect.area,
            item.template.value,
            -item.legend_columns,
        ),
    )
