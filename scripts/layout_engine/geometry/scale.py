# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Map scale selection and scale-related presentation values."""

from __future__ import annotations

import math
from typing import Callable, Optional, Sequence, Tuple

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
SCALE_BAR_MIN_SEGMENTS = 2
# Minimum free space (mm) between neighbouring scale bar tick labels.
SCALE_BAR_LABEL_GAP_MM = 1.5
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


def _nice_segment(limit_m: float) -> float:
    """Longest 1/2/2.5/5 x 10^n metres not above ``limit_m``."""
    magnitude = 10.0 ** math.floor(math.log10(limit_m))
    return max(
        (step * magnitude for step in NICE_STEPS if step * magnitude <= limit_m),
        default=magnitude,
    )


def _next_nice_segment(segment: float) -> float:
    """The next longer 1/2/2.5/5 x 10^n metres after ``segment``."""
    magnitude = 10.0 ** math.floor(math.log10(segment) + 1e-9)
    for step in NICE_STEPS + (10.0,):
        if step * magnitude > segment * (1 + 1e-9):
            return step * magnitude
    return 10.0 * magnitude


def distance_label(metres: float) -> str:
    """Scale bar tick label as QGIS prints it (no thousands separator)."""
    return "%d" % metres if float(metres).is_integer() else "%g" % metres


def scale_bar_labels_fit(
    segment: float,
    segments: int,
    scale: int,
    label_width: Callable[[str], float],
    gap_mm: float = SCALE_BAR_LABEL_GAP_MM,
) -> bool:
    """True if neighbouring tick labels (centred on their ticks) do not touch.

    The last label carries the unit (``2000 m``) and extends to the right,
    so only the numbers between ticks are compared.
    """
    segment_mm = segment * 1000.0 / scale
    widths = [
        label_width(distance_label(segment * index)) for index in range(segments + 1)
    ]
    return all(
        (widths[index] + widths[index + 1]) / 2.0 + gap_mm <= segment_mm
        for index in range(segments)
    )


def scale_bar_spec(
    scale: int,
    frame_width_mm: float,
    label_width: Optional[Callable[[str], float]] = None,
) -> Tuple[float, int]:
    """(segment length in metres, segment count) for a bar sized to the frame.

    The bar is at most 80 mm and 30 % of the frame width; the segment is the
    longest 1/2/2.5/5 x 10^n metres that keeps four segments within that.
    With ``label_width`` (rendered width in mm of a tick label) the tick
    labels must not touch: fewer segments (3, then 2) are tried first, then
    longer segments, even if the bar exceeds its soft maximum.
    """
    max_length = min(SCALE_BAR_MAX_MM, frame_width_mm * SCALE_BAR_MAX_FRAME_SHARE)
    if label_width is None:
        limit_m = max_length / SCALE_BAR_SEGMENT_COUNT * scale / 1000.0
        return _nice_segment(limit_m), SCALE_BAR_SEGMENT_COUNT
    for segments in range(SCALE_BAR_SEGMENT_COUNT, SCALE_BAR_MIN_SEGMENTS - 1, -1):
        segment = _nice_segment(max_length / segments * scale / 1000.0)
        if scale_bar_labels_fit(segment, segments, scale, label_width):
            return segment, segments
    segments = SCALE_BAR_MIN_SEGMENTS
    segment = _nice_segment(max_length / segments * scale / 1000.0)
    while not scale_bar_labels_fit(segment, segments, scale, label_width):
        segment = _next_nice_segment(segment)
    return segment, segments


def format_scale(scale: int) -> str:
    """``25000`` -> ``"25 000"`` (Slovak thousands separator)."""
    return format(scale, ",").replace(",", " ")


def scale_matches(rendered: float, expected: int) -> bool:
    """True if QGIS kept the selected scale (absolute 1 or relative 1e-4 tolerance)."""
    return abs(rendered - expected) <= max(1.0, expected * 0.0001)
