# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Weighted scoring of geometrically valid layout candidates."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import List, Optional, Sequence

from .models import LayoutCandidate, LayoutConfig


def visual_balance(bbox_aspect: float, map_aspect: float) -> float:
    """1.0 when territory and map frame aspects match; decays with their log ratio."""
    return 1.0 / (1.0 + abs(math.log(bbox_aspect / map_aspect)))


def legend_readability(
    config: LayoutConfig, legend_columns: int, font_size: Optional[float] = None
) -> float:
    """Readability proxy: legend font size, slightly penalising more columns.

    ``font_size`` is the candidate's label size; without it the configured
    minimum is used (the historical proxy).
    """
    size = config.min_legend_font_size if font_size is None else font_size
    return max(0.0, min(1.0, size / 8.0) - 0.04 * (legend_columns - 1))


def series_consistency(item: LayoutCandidate) -> float:
    """1.0 when the candidate keeps the series target scale, else 0.0."""
    return 1.0 if item.meets_target else 0.0


def score_candidates(
    candidates: Sequence[LayoutCandidate],
    bbox_aspect: float,
    config: LayoutConfig,
) -> List[LayoutCandidate]:
    """Return the candidates with ``score`` set; scores are relative to the set."""
    if not candidates:
        return []
    max_territory = max(item.territory_size_mm2 for item in candidates)
    max_space_use = max(1.0 - item.unused_page_area_ratio for item in candidates)
    scored = []
    for item in candidates:
        map_aspect = item.map_rect.width / item.map_rect.height
        score = (
            config.territory_weight * item.territory_size_mm2 / max_territory
            + config.space_weight * (1.0 - item.unused_page_area_ratio) / max_space_use
            + config.readability_weight
            * legend_readability(config, item.legend_columns, item.legend_font_size)
            + config.map_area_weight
            * min(1.0, item.map_area_ratio / config.target_area_ratio)
            + config.series_weight * series_consistency(item)
            + config.balance_weight * visual_balance(bbox_aspect, map_aspect)
        )
        scored.append(replace(item, score=score))
    return scored
