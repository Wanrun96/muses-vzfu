# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Ground-extent calculations in map units (S-JTSK metres)."""

from __future__ import annotations

import math
from typing import Optional, Sequence, Tuple

from ..models import Bounds, Rect


def normalize_bounds(bounds: Sequence[float]) -> Bounds:
    """Return ``(xmin, ymin, xmax, ymax)`` as floats; reject degenerate input."""
    if len(bounds) != 4:
        raise ValueError("bounds must be (xmin, ymin, xmax, ymax)")
    xmin, ymin, xmax, ymax = (float(value) for value in bounds)
    if not all(math.isfinite(value) for value in (xmin, ymin, xmax, ymax)):
        raise ValueError("bounds must be finite")
    if xmax - xmin <= 0 or ymax - ymin <= 0:
        raise ValueError("bounds must have positive width and height")
    return xmin, ymin, xmax, ymax


def union_bounds(requested: Optional[Bounds], boundary: Bounds) -> Bounds:
    """Bounds that show the requested extent and always the whole study area."""
    if requested is None:
        return tuple(boundary)  # type: ignore[return-value]
    return (
        min(requested[0], boundary[0]),
        min(requested[1], boundary[1]),
        max(requested[2], boundary[2]),
        max(requested[3], boundary[3]),
    )


def centered_extent(bounds: Bounds, map_rect: Rect, scale: int) -> Bounds:
    """Ground extent of ``map_rect`` at ``scale`` centred on ``bounds``."""
    xmin, ymin, xmax, ymax = bounds
    extent_width = map_rect.width * scale / 1000.0
    extent_height = map_rect.height * scale / 1000.0
    center_x = (xmin + xmax) / 2.0
    center_y = (ymin + ymax) / 2.0
    return (
        center_x - extent_width / 2.0,
        center_y - extent_height / 2.0,
        center_x + extent_width / 2.0,
        center_y + extent_height / 2.0,
    )


def extent_fill_ratio(bounds: Bounds, map_rect: Rect, scale: int) -> float:
    """Share of the map frame's ground extent covered by the bounds' bbox."""
    width, height = bounds[2] - bounds[0], bounds[3] - bounds[1]
    extent_area = (map_rect.width * scale / 1000.0) * (map_rect.height * scale / 1000.0)
    return min(1.0, width * height / extent_area)


def extent_covers(
    rendered: Bounds, required: Bounds, relative_tolerance: float = 1e-7
) -> bool:
    """True if ``rendered`` contains ``required`` within a size-relative tolerance."""
    tolerance = (
        max(rendered[2] - rendered[0], rendered[3] - rendered[1]) * relative_tolerance
    )
    return not (
        rendered[0] > required[0] + tolerance
        or rendered[1] > required[1] + tolerance
        or rendered[2] < required[2] - tolerance
        or rendered[3] < required[3] - tolerance
    )


def bounds_size(bounds: Bounds) -> Tuple[float, float]:
    return bounds[2] - bounds[0], bounds[3] - bounds[1]
