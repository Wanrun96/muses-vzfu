# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Deterministic, QGIS-independent generation and selection of layout candidates."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

from .exceptions import LayoutValidationError
from .geometry.extent import centered_extent, extent_fill_ratio, normalize_bounds
from .geometry.occupancy import area_ratio, displayed_territory_mm2, unused_area_ratio
from .geometry.orientation import orientation_allowed, page_orientation
from .geometry.page import FORMAT_ORDER
from .geometry.scale import format_scale, required_scale, select_standard_scale
from .models import (
    Bounds,
    Concession,
    LayoutCandidate,
    LayoutConfig,
    Orientation,
    Rect,
    Template,
)
from .scoring import score_candidates
from .templates import PanelInput, template_geometry
from .templates.side_panel import (
    CLASSIC_PANEL_WIDTH_MM,
    PANEL_INSET_MM,
    VERTICAL_PANEL_WIDTH_MM,
)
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
    variant: str = ""

    def describe(self) -> str:
        variant = " [%s]" % self.variant if self.variant else ""
        return "%s, %d legend column(s)%s: %s" % (
            self.template.value,
            self.legend_columns,
            variant,
            self.reason,
        )


@dataclass(frozen=True)
class Variant:
    """Page format and readability concessions tried for every template.

    ``font_size`` None means the configured legend size; ``concession`` is
    the bit set of ``models.Concession`` the variant uses.
    """

    page_format: str
    font_size: Optional[float] = None
    wide_panel: bool = False
    notes_on_map: bool = False
    concession: int = 0

    def describe(self) -> str:
        parts = [] if self.page_format == FORMAT_ORDER[0] else [self.page_format]
        if self.concession & Concession.SMALLER_FONT:
            parts.append("%g pt" % self.font_size)
        if self.wide_panel:
            parts.append("wide panel")
        if self.notes_on_map:
            parts.append("notes on map")
        return ", ".join(parts)


@dataclass(frozen=True)
class CandidatePlan:
    """Scored usable candidates plus the diagnosed rejections."""

    candidates: Tuple[LayoutCandidate, ...]
    rejected: Tuple[RejectedCandidate, ...]
    target_scale: Optional[int] = None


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


# Legend widths that give the reference panels (130 / 104 mm) used to derive
# the target scale independent of any particular legend.
REFERENCE_LEGEND_WIDTH = {
    Template.CLASSIC: CLASSIC_PANEL_WIDTH_MM[1] - 2 * PANEL_INSET_MM,
    Template.VERTICAL: VERTICAL_PANEL_WIDTH_MM[1] - 2 * PANEL_INSET_MM,
    Template.HORIZONTAL: 50.0,
}
STANDARD_PANEL_MAX_MM = {
    Template.CLASSIC: CLASSIC_PANEL_WIDTH_MM[1],
    Template.VERTICAL: VERTICAL_PANEL_WIDTH_MM[1],
}


def _scale_for_frame(
    bounds: Bounds,
    map_width: float,
    map_height: float,
    preferred_scale: int,
    config: LayoutConfig,
) -> Tuple[Optional[int], float]:
    """(standard scale, unrounded minimum denominator) for a map frame."""
    width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
    frame = Rect(0.0, 0.0, map_width, map_height)
    scale_floor = required_scale(width, height, frame, config.extent_padding)
    if config.preferred_scale_is_minimum:
        scale_floor = max(scale_floor, preferred_scale)
    return select_standard_scale(config.allowed_scales, scale_floor), scale_floor


def series_reference(
    bounds: Sequence[float], preferred_scale: int, config: LayoutConfig
) -> Tuple[Optional[int], Optional[Orientation]]:
    """Target scale and page orientation the series should keep for ``bounds``.

    The scale is ``layout.scale.series`` when configured; otherwise the most
    detailed standard scale at which the bounds fit the map frame of a
    reference geometry (each allowed template with its standard panel, on
    the first allowed format). The orientation is that of the reference
    template reaching the scale (the first allowed one on a tie). The
    reference ignores the legend, so every sheet with the same extent gets
    the same target whatever its legend length.
    """
    normalized = normalize_bounds(bounds)
    best: Optional[Tuple[int, Orientation]] = None
    for template in config.allowed_templates:
        if not orientation_allowed(template, config):
            continue
        geometry = template_geometry(
            template,
            config,
            REFERENCE_LEGEND_WIDTH.get(template, 50.0),
            page_format=config.page_formats[0],
        )
        scale, _ = _scale_for_frame(
            normalized,
            geometry.map_rect.width,
            geometry.map_rect.height,
            preferred_scale,
            config,
        )
        if scale is not None and (best is None or scale < best[0]):
            best = (scale, page_orientation(geometry.page_width, geometry.page_height))
    if config.series_scale is not None:
        return config.series_scale, best[1] if best else None
    return (best[0], best[1]) if best else (None, None)


def target_scale(
    bounds: Sequence[float], preferred_scale: int, config: LayoutConfig
) -> Optional[int]:
    """Scale the series should keep for ``bounds`` (see ``series_reference``)."""
    return series_reference(bounds, preferred_scale, config)[0]


def legend_variants(
    config: LayoutConfig, font_sizes: Sequence[float], has_notes: bool
) -> List[Variant]:
    """Format × concession combinations, cheapest concession first.

    ``font_sizes`` are the measured legend sizes (preferred first); a
    smaller one is a concession. Notes can leave the panel only when there
    are notes and the panel text is measured.
    """
    preferred = font_sizes[0] if font_sizes else None
    fonts: List[Tuple[Optional[float], int]] = [(preferred, 0)]
    fonts += [(size, Concession.SMALLER_FONT.value) for size in font_sizes[1:]]
    notes = [(False, 0)]
    if has_notes:
        notes.append((True, Concession.NOTES_ON_MAP.value))
    variants = []
    for page_format in config.page_formats:
        for notes_on_map, notes_bit in notes:
            options = ((False, 0), (True, Concession.WIDE_PANEL.value))
            for wide_panel, wide_bit in options:
                for font_size, font_bit in fonts:
                    variants.append(
                        Variant(
                            page_format=page_format,
                            font_size=font_size,
                            wide_panel=wide_panel,
                            notes_on_map=notes_on_map,
                            concession=font_bit | wide_bit | notes_bit,
                        )
                    )
    return sorted(
        variants,
        key=lambda item: (FORMAT_ORDER.index(item.page_format), item.concession),
    )


def _wide_panel_useless(template: Template, legend_width: float) -> bool:
    """A wide panel changes nothing when the standard one already fits the legend."""
    standard_max = STANDARD_PANEL_MAX_MM.get(template)
    if standard_max is None:  # horizontal band, legacy: fixed widths
        return True
    return legend_width + 2 * PANEL_INSET_MM <= standard_max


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
    variant: Optional[Variant] = None,
    target: Optional[int] = None,
) -> Union[LayoutCandidate, str, None]:
    """One candidate for template/column count, or the reason it cannot fit.

    Returns None for a variant that would duplicate a cheaper one (a wide
    panel the legend does not need).
    """
    variant = variant or Variant(config.page_formats[0])
    legend_width, legend_height = legend_size
    if legend_width <= 0 or legend_height <= 0:
        return "legend has no measurable size"
    if variant.wide_panel and _wide_panel_useless(template, legend_width):
        return None

    def geometry_for(height: Optional[float]):
        return template_geometry(
            template,
            config,
            legend_width,
            height,
            panel,
            page_format=variant.page_format,
            wide_panel=variant.wide_panel,
        )

    geometry = geometry_for(None)
    reserved_notes: Optional[float] = None
    if panel is not None:
        reserved_notes = 0.0
        if not variant.notes_on_map:
            reserved_notes = notes_height(panel, geometry.legend_rect.width)
        if reserved_notes:
            legend_height += NOTES_GAP_MM + reserved_notes
        geometry = geometry_for(legend_height)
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
    scale, scale_floor = _scale_for_frame(
        bounds, map_rect.width, map_rect.height, preferred_scale, config
    )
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
        page_format=variant.page_format,
        legend_font_size=variant.font_size,
        concession=variant.concession,
        notes_on_map=variant.notes_on_map,
        target_scale=target,
    )


def _template_candidates(
    template: Template,
    sizes_by_font: Mapping[Optional[float], LegendSizes],
    bounds: Bounds,
    territory_area_m2: float,
    preferred_scale: int,
    config: LayoutConfig,
    fallback: bool = False,
    panel: Optional[PanelInput] = None,
    variants: Sequence[Variant] = (),
    target: Optional[int] = None,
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
    for variant in variants or (Variant(config.page_formats[0]),):
        sizes = sizes_by_font.get(variant.font_size)
        if sizes is None:
            continue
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
                variant,
                target,
            )
            if candidate is None:
                continue
            if isinstance(candidate, str):
                rejected.append(
                    RejectedCandidate(template, columns, candidate, variant.describe())
                )
                continue
            issues = validate_candidate(candidate, bounds)
            if issues:
                rejected.append(
                    RejectedCandidate(
                        template, columns, "; ".join(issues), variant.describe()
                    )
                )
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
    legend_sizes_by_font: Optional[Mapping[float, LegendSizes]] = None,
) -> CandidatePlan:
    """Scored usable candidates and the reason for every rejected combination.

    ``legend_sizes`` maps a column count to the rendered legend's minimum
    (width, height) in millimetres; if omitted, conservative estimates are
    used. ``legend_sizes_by_font`` adds the sizes measured at other label
    sizes (the first key is the preferred size); smaller sizes become a
    readability concession. Without ``panel`` the sizes include the notes
    and the panel boxes have their fixed heights; with it, notes and boxes
    are measured per candidate. The fallback template is tried only when
    nothing else fits.
    """
    normalized = normalize_bounds(bounds)
    if isinstance(preferred_scale, bool) or preferred_scale <= 0:
        raise ValueError("preferred_scale must be a positive denominator")
    if not math.isfinite(territory_area_m2) or territory_area_m2 <= 0:
        raise ValueError("territory_area_m2 must be positive and finite")
    if legend_sizes_by_font:
        fonts = list(legend_sizes_by_font)
        sizes_by_font: Dict[Optional[float], LegendSizes] = dict(legend_sizes_by_font)
    else:
        fonts = [None]
        sizes_by_font = {None: dict(legend_sizes or DEFAULT_LEGEND_SIZES)}
    has_notes = panel is not None and bool(panel.text.notes)
    variants = legend_variants(config, fonts, has_notes)
    target, series_orientation = series_reference(normalized, preferred_scale, config)
    result: List[LayoutCandidate] = []
    rejected: List[RejectedCandidate] = []
    for template in config.allowed_templates:
        accepted, failed = _template_candidates(
            template,
            sizes_by_font,
            normalized,
            territory_area_m2,
            preferred_scale,
            config,
            panel=panel,
            variants=variants,
            target=target,
        )
        result.extend(accepted)
        rejected.extend(failed)
    if not result and config.fallback_template not in config.allowed_templates:
        result, failed = _template_candidates(
            config.fallback_template,
            sizes_by_font,
            normalized,
            territory_area_m2,
            preferred_scale,
            config,
            fallback=True,
            panel=panel,
            variants=[variants[0]],
            target=target,
        )
        rejected.extend(failed)
    width, height = normalized[2] - normalized[0], normalized[3] - normalized[1]
    result = [replace(item, series_orientation=series_orientation) for item in result]
    return CandidatePlan(
        tuple(score_candidates(result, width / height, config)),
        tuple(rejected),
        target,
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


def _format_rank(item: LayoutCandidate) -> int:
    return FORMAT_ORDER.index(item.page_format)


def _rank_key(item: LayoutCandidate):
    """Larger is better.

    Candidates reaching the target scale come first, and among them the
    smaller page, the series orientation and the cheaper concession; without
    one reaching it, the most detailed scale wins. The weighted score decides
    within that.
    """
    meets = item.meets_target
    return (
        meets,
        0 if meets else -item.scale,
        -_format_rank(item),
        item.series_orientation in (None, item.orientation),
        -item.concession,
        round(item.score, 12),
        -item.scale,
        item.territory_size_mm2,
        item.map_rect.area,
        item.template.value,
        -item.legend_columns,
    )


def rank_candidates(candidates: Iterable[LayoutCandidate]) -> List[LayoutCandidate]:
    """Candidates best first (see ``_rank_key``)."""
    return sorted(candidates, key=_rank_key, reverse=True)


def select_candidate(candidates: Iterable[LayoutCandidate]) -> LayoutCandidate:
    """Select a valid candidate deterministically by score, scale, then template."""
    valid = list(candidates)
    if not valid:
        raise LayoutValidationError(
            "no valid layout candidate can display the full extent"
        )
    return max(valid, key=_rank_key)
