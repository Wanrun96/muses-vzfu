# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Deterministic, QGIS-independent generation and selection of layout candidates."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, List, Mapping, Optional, Sequence, Tuple, Union

from .exceptions import LayoutValidationError
from .geometry.extent import centered_extent, extent_fill_ratio, normalize_bounds
from .geometry.occupancy import area_ratio, displayed_territory_mm2, unused_area_ratio
from .geometry.orientation import orientation_allowed, page_orientation
from .geometry.scale import format_scale, required_scale, select_standard_scale
from .models import Bounds, LayoutCandidate, LayoutConfig, Template
from .scoring import score_candidates
from .templates import PanelInput, template_geometry
from .text import NOTES_FONT_SIZE, notes_text
from .text_fit import text_height
from .validation.geometry import validate_candidate
from .validation.readability import NOTES_GAP_MM

DEFAULT_LEGEND_SIZES = {1: (50.0, 80.0), 2: (70.0, 45.0), 3: (90.0, 32.0)}
FALLBACK_REASON = "adaptive candidates failed validation"
LegendSizes = Mapping[int, Tuple[float, float]]


@dataclass(frozen=True)
class RejectedCandidate:
    """A template/column combination that could not be used, and why."""

    template: Template
    legend_columns: int
    reason: str

    def describe(self) -> str:
        return "%s, %d legend column(s): %s" % (
            self.template.value,
            self.legend_columns,
            self.reason,
        )


@dataclass(frozen=True)
class CandidatePlan:
    """Scored usable candidates plus the diagnosed rejections."""

    candidates: Tuple[LayoutCandidate, ...]
    rejected: Tuple[RejectedCandidate, ...]


def notes_height(panel: Optional[PanelInput], width: float) -> float:
    """Measured height of the notes block wrapped to ``width`` (0 without notes)."""
    if panel is None or not panel.text.notes:
        return 0.0
    return text_height(
        notes_text(panel.text.notes),
        width,
        NOTES_FONT_SIZE,
        panel.metrics,
        italic=True,
    )


def _build_candidate(
    template: Template,
    columns: int,
    legend_size: Tuple[float, float],
    bounds: Bounds,
    territory_area_m2: float,
    preferred_scale: int,
    config: LayoutConfig,
    fallback: bool,
    panel: Optional[PanelInput] = None,
) -> Union[LayoutCandidate, str]:
    """One candidate for template/column count, or the reason it cannot fit."""
    legend_width, legend_height = legend_size
    if legend_width <= 0 or legend_height <= 0:
        return "legend has no measurable size"
    geometry = template_geometry(template, config, legend_width, None, panel)
    reserved_notes: Optional[float] = None
    if panel is not None:
        reserved_notes = notes_height(panel, geometry.legend_rect.width)
        if reserved_notes:
            legend_height += NOTES_GAP_MM + reserved_notes
        geometry = template_geometry(
            template, config, legend_width, legend_height, panel
        )
    map_rect, legend_rect = geometry.map_rect, geometry.legend_rect
    if min(map_rect.width, map_rect.height) <= 0:
        return "the panel leaves no room for the map frame"
    if legend_width > legend_rect.width:
        return "legend %.1f mm wide exceeds the %.1f mm legend region" % (
            legend_width,
            legend_rect.width,
        )
    if legend_height > legend_rect.height:
        return "legend%s %.1f mm tall exceeds the %.1f mm legend region" % (
            " with notes" if reserved_notes else "",
            legend_height,
            max(0.0, legend_rect.height),
        )
    width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
    scale_floor = required_scale(width, height, map_rect, config.extent_padding)
    if config.preferred_scale_is_minimum:
        scale_floor = max(scale_floor, preferred_scale)
    scale = select_standard_scale(config.allowed_scales, scale_floor)
    if scale is None:
        return "the %.0f x %.0f mm map frame needs 1:%s or smaller; not allowed" % (
            map_rect.width,
            map_rect.height,
            format_scale(int(math.ceil(scale_floor))),
        )
    page_w, page_h = geometry.page_width, geometry.page_height
    return LayoutCandidate(
        template=template,
        orientation=page_orientation(page_w, page_h),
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
        notes_height_mm=reserved_notes,
    )


def _template_candidates(
    template: Template,
    sizes: LegendSizes,
    bounds: Bounds,
    territory_area_m2: float,
    preferred_scale: int,
    config: LayoutConfig,
    fallback: bool = False,
    panel: Optional[PanelInput] = None,
) -> Tuple[List[LayoutCandidate], List[RejectedCandidate]]:
    result: List[LayoutCandidate] = []
    rejected: List[RejectedCandidate] = []
    if not orientation_allowed(template, config):
        rejected.append(
            RejectedCandidate(
                template, 0, "orientation %s excluded" % config.orientation.value
            )
        )
        return result, rejected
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
            panel,
        )
        if isinstance(candidate, str):
            rejected.append(RejectedCandidate(template, columns, candidate))
            continue
        issues = validate_candidate(candidate, bounds)
        if issues:
            rejected.append(RejectedCandidate(template, columns, "; ".join(issues)))
        else:
            result.append(candidate)
    return result, rejected


def plan_candidates(
    bounds: Sequence[float],
    territory_area_m2: float,
    preferred_scale: int,
    config: LayoutConfig,
    legend_sizes: Optional[LegendSizes] = None,
    panel: Optional[PanelInput] = None,
) -> CandidatePlan:
    """Scored usable candidates and the reason for every rejected combination.

    ``legend_sizes`` maps a column count to the rendered legend's minimum
    (width, height) in millimetres; if omitted, conservative estimates are
    used. Without ``panel`` the sizes include the notes and the panel boxes
    have their fixed heights; with it, notes and boxes are measured per
    candidate. The fallback template is tried only when nothing else fits.
    """
    normalized = normalize_bounds(bounds)
    if isinstance(preferred_scale, bool) or preferred_scale <= 0:
        raise ValueError("preferred_scale must be a positive denominator")
    if not math.isfinite(territory_area_m2) or territory_area_m2 <= 0:
        raise ValueError("territory_area_m2 must be positive and finite")
    sizes = dict(legend_sizes or DEFAULT_LEGEND_SIZES)
    result: List[LayoutCandidate] = []
    rejected: List[RejectedCandidate] = []
    for template in config.allowed_templates:
        accepted, failed = _template_candidates(
            template,
            sizes,
            normalized,
            territory_area_m2,
            preferred_scale,
            config,
            panel=panel,
        )
        result.extend(accepted)
        rejected.extend(failed)
    if not result and config.fallback_template not in config.allowed_templates:
        result, failed = _template_candidates(
            config.fallback_template,
            sizes,
            normalized,
            territory_area_m2,
            preferred_scale,
            config,
            fallback=True,
            panel=panel,
        )
        rejected.extend(failed)
    width, height = normalized[2] - normalized[0], normalized[3] - normalized[1]
    return CandidatePlan(
        tuple(score_candidates(result, width / height, config)), tuple(rejected)
    )


def create_candidates(
    bounds: Sequence[float],
    territory_area_m2: float,
    preferred_scale: int,
    config: LayoutConfig,
    legend_sizes: Optional[LegendSizes] = None,
    panel: Optional[PanelInput] = None,
) -> List[LayoutCandidate]:
    """Usable, scored candidates (see ``plan_candidates`` for the rejections)."""
    return list(
        plan_candidates(
            bounds, territory_area_m2, preferred_scale, config, legend_sizes, panel
        ).candidates
    )


def _rank_key(item: LayoutCandidate):
    return (
        round(item.score, 12),
        -item.scale,
        item.territory_size_mm2,
        item.map_rect.area,
        item.template.value,
        -item.legend_columns,
    )


def rank_candidates(candidates: Iterable[LayoutCandidate]) -> List[LayoutCandidate]:
    """Candidates best first: score, scale, territory, map area, template, columns."""
    return sorted(candidates, key=_rank_key, reverse=True)


def select_candidate(candidates: Iterable[LayoutCandidate]) -> LayoutCandidate:
    """Select a valid candidate deterministically by score, scale, then template."""
    valid = list(candidates)
    if not valid:
        raise LayoutValidationError(
            "no valid layout candidate can display the full extent"
        )
    return max(valid, key=_rank_key)
