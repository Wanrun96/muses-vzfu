# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Map scale selection and scale-related presentation values."""

from __future__ import annotations

import math
from typing import Optional, Sequence, Tuple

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
SCALE_BAR_SEGMENT_COUNT = 4
SCALE_BAR_MAX_MM = 80.0
SCALE_BAR_MAX_FRAME_SHARE = 0.3
NICE_STEPS = (1.0, 2.0, 2.5, 5.0)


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


def scale_bar_spec(scale: int, frame_width_mm: float) -> Tuple[float, int]:
    """(segment length in metres, segment count) for a bar sized to the frame.

    The bar is at most 80 mm and 30 % of the frame width; the segment is the
    longest 1/2/2.5/5 x 10^n metres that keeps four segments within that.
    """
    max_length = min(SCALE_BAR_MAX_MM, frame_width_mm * SCALE_BAR_MAX_FRAME_SHARE)
    limit_m = max_length / SCALE_BAR_SEGMENT_COUNT * scale / 1000.0
    magnitude = 10.0 ** math.floor(math.log10(limit_m))
    segment = max(
        (step * magnitude for step in NICE_STEPS if step * magnitude <= limit_m),
        default=magnitude,
    )
    return segment, SCALE_BAR_SEGMENT_COUNT


def format_scale(scale: int) -> str:
    """``25000`` -> ``"25 000"`` (Slovak thousands separator)."""
    return format(scale, ",").replace(",", " ")


def scale_matches(rendered: float, expected: int) -> bool:
    """True if QGIS kept the selected scale (absolute 1 or relative 1e-4 tolerance)."""
    return abs(rendered - expected) <= max(1.0, expected * 0.0001)
