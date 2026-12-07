"""Deterministic, QGIS-independent adaptive layout candidate generation."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Iterable, List, Mapping, Optional, Sequence, Tuple

from .exceptions import LayoutValidationError
from .models import LayoutCandidate, LayoutConfig, Orientation, Rect, Template
from .validation import validate_candidate


PAGE_A3 = (420.0, 297.0)
LEGACY_MAP = Rect(10.0, 10.0, 285.0, 277.0)
LEGACY_PANEL = Rect(300.0, 10.0, 110.0, 277.0)


def _dimensions(
    template: Template,
    config: LayoutConfig,
    measured_legend_width: float = 50.0,
):
    margin = config.margin_mm
    gap = config.gap_mm
    if template == Template.CLASSIC:
        page_width, page_height = PAGE_A3
        panel_width = min(130.0, max(86.0, measured_legend_width + 4.0))
        map_rect = Rect(
            margin,
            margin,
            page_width - 2 * margin - gap - panel_width,
            page_height - 2 * margin,
        )
        panel = Rect(
            page_width - margin - panel_width,
            margin,
            panel_width,
            page_height - 2 * margin,
        )
        header = Rect(panel.x + 2, panel.y + 2, panel.width - 4, 52)
        legend = Rect(
            panel.x + 2,
            header.bottom + 3,
            panel.width - 4,
            panel.height - 52 - 65 - 9,
        )
        info = Rect(panel.x + 2, panel.bottom - 67, panel.width - 4, 65)
    elif template == Template.HORIZONTAL:
        page_width, page_height = PAGE_A3
        panel_height = 78.0
        panel = Rect(
            margin,
            page_height - margin - panel_height,
            page_width - 2 * margin,
            panel_height,
        )
        map_rect = Rect(margin, margin, page_width - 2 * margin, panel.y - gap - margin)
        header = Rect(panel.x + 2, panel.y + 3, 96, panel.height - 6)
        info = Rect(panel.right - 91, panel.y + 3, 89, panel.height - 6)
        legend = Rect(
            header.right + 3,
            panel.y + 3,
            info.x - header.right - 6,
            panel.height - 6,
        )
    elif template == Template.VERTICAL:
        page_width, page_height = PAGE_A3[1], PAGE_A3[0]
        panel_width = min(104.0, max(82.0, measured_legend_width + 4.0))
        map_rect = Rect(
            margin,
            margin,
            page_width - 2 * margin - gap - panel_width,
            page_height - 2 * margin,
        )
        panel = Rect(
            page_width - margin - panel_width,
            margin,
            panel_width,
            page_height - 2 * margin,
        )
        header = Rect(panel.x + 2, panel.y + 2, panel.width - 4, 52)
        legend = Rect(
            panel.x + 2,
            header.bottom + 3,
            panel.width - 4,
            panel.height - 52 - 65 - 9,
        )
        info = Rect(panel.x + 2, panel.bottom - 67, panel.width - 4, 65)
    elif template == Template.LEGACY:
        page_width, page_height = PAGE_A3
        map_rect, panel = LEGACY_MAP, LEGACY_PANEL
        header = Rect(panel.x + 2, panel.y + 2, panel.width - 4, 52)
        legend = Rect(
            panel.x + 2,
            header.bottom + 3,
            panel.width - 4,
            panel.height - 52 - 65 - 9,
        )
        info = Rect(panel.x + 2, panel.bottom - 67, panel.width - 4, 65)
    else:
        raise ValueError("unsupported template %s" % template)
    return page_width, page_height, map_rect, panel, header, legend, info


def _orientation_allowed(template: Template, config: LayoutConfig) -> bool:
    if config.orientation == Orientation.AUTO:
        return True
    expected = (
        Orientation.PORTRAIT
        if template == Template.VERTICAL
        else Orientation.LANDSCAPE
    )
    return config.orientation == expected


def create_candidates(
    bounds: Sequence[float],
    territory_area_m2: float,
    preferred_scale: int,
    config: LayoutConfig,
    legend_sizes: Optional[Mapping[int, Tuple[float, float]]] = None,
) -> List[LayoutCandidate]:
    """Generate only geometrically complete candidates that fit measured legend sizes.

    ``legend_sizes`` maps a column count to the rendered legend's minimum
    (width, height) in millimetres. If omitted, conservative estimates are used.
    """
    if len(bounds) != 4:
        raise ValueError("bounds must be (xmin, ymin, xmax, ymax)")
    xmin, ymin, xmax, ymax = (float(value) for value in bounds)
    if not all(math.isfinite(value) for value in (xmin, ymin, xmax, ymax)):
        raise ValueError("bounds must be finite")
    width, height = xmax - xmin, ymax - ymin
    if width <= 0 or height <= 0:
        raise ValueError("bounds must have positive width and height")
    if isinstance(preferred_scale, bool) or preferred_scale <= 0:
        raise ValueError("preferred_scale must be a positive denominator")
    if not math.isfinite(territory_area_m2) or territory_area_m2 <= 0:
        raise ValueError("territory_area_m2 must be positive and finite")

    sizes = dict(legend_sizes or {1: (50.0, 80.0), 2: (70.0, 45.0), 3: (90.0, 32.0)})
    result = []
    for template in config.allowed_templates:
        if not _orientation_allowed(template, config):
            continue
        for columns in range(1, min(config.max_legend_columns, 3) + 1):
            measured = sizes.get(columns)
            if measured is None:
                continue
            legend_width, legend_height = measured
            (
                page_w,
                page_h,
                map_rect,
                panel_rect,
                header_rect,
                legend_rect,
                info_rect,
            ) = _dimensions(template, config, legend_width)
            if min(map_rect.width, map_rect.height) <= 0:
                continue
            if (
                legend_width <= 0
                or legend_height <= 0
                or legend_width > legend_rect.width
                or legend_height > legend_rect.height
            ):
                continue

            required_scale = max(
                width * 1000.0 / map_rect.width,
                height * 1000.0 / map_rect.height,
            ) * (1.0 + config.extent_padding)
            scale_floor = required_scale
            if config.preferred_scale_is_minimum:
                scale_floor = max(scale_floor, preferred_scale)
            scale = next(
                (item for item in config.allowed_scales if item + 1e-9 >= scale_floor),
                None,
            )
            if scale is None:
                continue

            extent_width = map_rect.width * scale / 1000.0
            extent_height = map_rect.height * scale / 1000.0
            center_x = (xmin + xmax) / 2.0
            center_y = (ymin + ymax) / 2.0
            extent = (
                center_x - extent_width / 2.0,
                center_y - extent_height / 2.0,
                center_x + extent_width / 2.0,
                center_y + extent_height / 2.0,
            )
            bbox_area = width * height
            extent_fill = min(1.0, bbox_area / (extent_width * extent_height))
            territory_area = min(territory_area_m2, bbox_area)
            display_area = territory_area * (1000.0 / scale) ** 2
            page_area = page_w * page_h
            map_ratio = map_rect.area / page_area
            occupied_ratio = (
                map_rect.area
                + header_rect.area
                + legend_rect.area
                + info_rect.area
            ) / page_area
            unused_ratio = max(0.0, 1.0 - occupied_ratio)
            orientation = (
                Orientation.PORTRAIT
                if page_h > page_w
                else Orientation.LANDSCAPE
            )
            candidate = LayoutCandidate(
                template=template,
                orientation=orientation,
                page_width_mm=page_w,
                page_height_mm=page_h,
                map_rect=map_rect,
                panel_rect=panel_rect,
                header_rect=header_rect,
                legend_rect=legend_rect,
                info_rect=info_rect,
                scale=scale,
                extent=extent,
                extent_fill_ratio=extent_fill,
                territory_size_mm2=display_area,
                map_area_ratio=map_ratio,
                unused_page_area_ratio=unused_ratio,
                score=0.0,
                legend_columns=columns,
            )
            failures = validate_candidate(candidate, bounds)
            if not failures:
                result.append(candidate)
    if not result and config.fallback_template not in config.allowed_templates:
        fallback = config.fallback_template
        if _orientation_allowed(fallback, config):
            for columns in range(1, min(config.max_legend_columns, 3) + 1):
                measured = sizes.get(columns)
                if measured is None:
                    continue
                legend_width, legend_height = measured
                (
                    page_w,
                    page_h,
                    map_rect,
                    panel_rect,
                    header_rect,
                    legend_rect,
                    info_rect,
                ) = _dimensions(fallback, config, legend_width)
                if (
                    legend_width <= 0
                    or legend_height <= 0
                    or legend_width > legend_rect.width
                    or legend_height > legend_rect.height
                ):
                    continue
                required_scale = max(
                    width * 1000.0 / map_rect.width,
                    height * 1000.0 / map_rect.height,
                ) * (1.0 + config.extent_padding)
                if config.preferred_scale_is_minimum:
                    required_scale = max(required_scale, preferred_scale)
                scale = next(
                    (
                        item
                        for item in config.allowed_scales
                        if item + 1e-9 >= required_scale
                    ),
                    None,
                )
                if scale is None:
                    continue
                extent_width = map_rect.width * scale / 1000.0
                extent_height = map_rect.height * scale / 1000.0
                center_x = (xmin + xmax) / 2.0
                center_y = (ymin + ymax) / 2.0
                extent = (
                    center_x - extent_width / 2.0,
                    center_y - extent_height / 2.0,
                    center_x + extent_width / 2.0,
                    center_y + extent_height / 2.0,
                )
                page_area = page_w * page_h
                map_ratio = map_rect.area / page_area
                unused_ratio = max(
                    0.0,
                    1.0
                    - (
                        map_rect.area
                        + header_rect.area
                        + legend_rect.area
                        + info_rect.area
                    )
                    / page_area,
                )
                territory_area = min(territory_area_m2, width * height)
                display_area = territory_area * (1000.0 / scale) ** 2
                fallback_candidate = LayoutCandidate(
                    template=fallback,
                    orientation=Orientation.LANDSCAPE,
                    page_width_mm=page_w,
                    page_height_mm=page_h,
                    map_rect=map_rect,
                    panel_rect=panel_rect,
                    header_rect=header_rect,
                    legend_rect=legend_rect,
                    info_rect=info_rect,
                    scale=scale,
                    extent=extent,
                    extent_fill_ratio=min(
                        1.0,
                        width * height
                        / (
                            (map_rect.width * scale / 1000.0)
                            * (map_rect.height * scale / 1000.0)
                        ),
                    ),
                    territory_size_mm2=display_area,
                    map_area_ratio=map_ratio,
                    unused_page_area_ratio=unused_ratio,
                    score=0.0,
                    legend_columns=columns,
                    rejection_reasons=("adaptive candidates failed validation",),
                )
                if not validate_candidate(fallback_candidate, bounds):
                    result.append(fallback_candidate)
    if result:
        max_territory = max(item.territory_size_mm2 for item in result)
        max_space_use = max(1.0 - item.unused_page_area_ratio for item in result)
        rescored = []
        for item in result:
            bbox_aspect = width / height
            map_aspect = item.map_rect.width / item.map_rect.height
            balance = 1.0 / (1.0 + abs(math.log(bbox_aspect / map_aspect)))
            readability = max(
                0.0,
                min(1.0, config.min_legend_font_size / 8.0)
                - 0.04 * (item.legend_columns - 1),
            )
            score = (
                config.territory_weight
                * item.territory_size_mm2
                / max_territory
                + config.space_weight
                * (1.0 - item.unused_page_area_ratio)
                / max_space_use
                + config.readability_weight * readability
                + config.map_area_weight
                * min(1.0, item.map_area_ratio / config.target_area_ratio)
                + config.series_weight
                + config.balance_weight * balance
            )
            rescored.append(replace(item, score=score))
        result = rescored
    return result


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
