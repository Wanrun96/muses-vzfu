# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Placement of map decorations relative to the selected map frame."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

from ..models import Rect

NORTH_ARROW_SIZE = (14.0, 18.0)
INSET_MAX_SIZE = (60.0, 45.0)
INSET_MAX_SHARE = 0.3


@dataclass(frozen=True)
class ScaleBarPlacement:
    background: Rect
    bar_origin: Tuple[float, float]
    label: Rect


@dataclass(frozen=True)
class MapDecorations:
    north_arrow: Rect
    scale_bar: ScaleBarPlacement
    inset: Rect


def north_arrow_rect(map_rect: Rect) -> Rect:
    return Rect(map_rect.x + 4, map_rect.y + 4, *NORTH_ARROW_SIZE)


def scale_bar_placement(map_rect: Rect) -> ScaleBarPlacement:
    """White background, bar and ``M 1 : n`` label in the lower-left map corner."""
    scale_y = map_rect.bottom - 20
    return ScaleBarPlacement(
        background=Rect(map_rect.x + 3, scale_y - 1, 80, 18),
        bar_origin=(map_rect.x + 5, scale_y + 4),
        label=Rect(map_rect.x + 5, scale_y - 1, 60, 5),
    )


def inset_rect(map_rect: Rect) -> Rect:
    """Locator inset in the upper-right map corner, at most 30 % of the frame."""
    width = min(INSET_MAX_SIZE[0], map_rect.width * INSET_MAX_SHARE)
    height = min(INSET_MAX_SIZE[1], map_rect.height * INSET_MAX_SHARE)
    return Rect(map_rect.right - width - 3, map_rect.y + 3, width, height)


def map_decorations(map_rect: Rect) -> MapDecorations:
    return MapDecorations(
        north_arrow=north_arrow_rect(map_rect),
        scale_bar=scale_bar_placement(map_rect),
        inset=inset_rect(map_rect),
    )
