# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Map scale selection and scale-related presentation values."""

from __future__ import annotations

from typing import Optional, Sequence

from ..models import Rect

# Scale bar segment length (metres) for each standard scale; 500 m otherwise.
SCALE_BAR_SEGMENTS = {
    1000: 25,
    2000: 50,
    5000: 100,
    10000: 250,
    15000: 250,
    20000: 500,
    25000: 500,
    50000: 1000,
    75000: 1000,
    100000: 2000,
    150000: 3000,
    200000: 5000,
}
DEFAULT_SCALE_BAR_SEGMENT = 500


def required_scale(
    ground_width: float, ground_height: float, map_rect: Rect, padding: float
) -> float:
    """Smallest scale denominator at which the ground area fits the frame."""
    return max(
        ground_width * 1000.0 / map_rect.width,
        ground_height * 1000.0 / map_rect.height,
    ) * (1.0 + padding)


def select_standard_scale(
    allowed_scales: Sequence[int], minimum_denominator: float
) -> Optional[int]:
    """First allowed (ascending) denominator not below the minimum, or None."""
    return next(
        (item for item in allowed_scales if item + 1e-9 >= minimum_denominator),
        None,
    )


def scale_bar_segment(scale: int) -> int:
    return SCALE_BAR_SEGMENTS.get(scale, DEFAULT_SCALE_BAR_SEGMENT)


def format_scale(scale: int) -> str:
    """``25000`` -> ``"25 000"`` (Slovak thousands separator)."""
    return format(scale, ",").replace(",", " ")


def scale_matches(rendered: float, expected: int) -> bool:
    """True if QGIS kept the selected scale (absolute 1 or relative 1e-4 tolerance)."""
    return abs(rendered - expected) <= max(1.0, expected * 0.0001)
