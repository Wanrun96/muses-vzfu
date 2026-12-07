# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Page occupancy metrics of a planned layout."""

from __future__ import annotations

from typing import Iterable

from ..models import Rect


def area_ratio(rect: Rect, page_width: float, page_height: float) -> float:
    return rect.area / (page_width * page_height)


def unused_area_ratio(
    regions: Iterable[Rect], page_width: float, page_height: float
) -> float:
    """Page share not covered by the given (non-overlapping) regions, >= 0."""
    # Plain left-to-right addition on purpose: since Python 3.12 ``sum()`` uses
    # compensated summation, which would change scores in the last bits.
    total = 0.0
    for region in regions:
        total = total + region.area
    return max(0.0, 1.0 - total / (page_width * page_height))


def displayed_territory_mm2(
    territory_area_m2: float, bbox_area_m2: float, scale: int
) -> float:
    """Paper area (mm²) of the territory; the bbox caps implausible inputs."""
    return min(territory_area_m2, bbox_area_m2) * (1000.0 / scale) ** 2
