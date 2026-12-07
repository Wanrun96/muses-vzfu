# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Placement of map decorations (north arrow, scale bar, inset) in the frame.

Each decoration has anchors in order of cartographic preference (the first
one is the historical fixed position). With an occupancy grid of the map
content, the anchor in the best coverage class (free, light, heavy) wins and
preference decides within a class, so decorations move only when that
uncovers thematic content.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Sequence, Tuple

from ..models import Rect
from .occupancy import OccupancyGrid

NORTH_ARROW_SIZE = (14.0, 18.0)
INSET_MAX_SIZE = (60.0, 45.0)
INSET_MAX_SHARE = 0.3
SCALE_BAR_DEFAULT_SIZE = (80.0, 18.0)
SCALE_BAR_LABEL_HEIGHT = 5.0
SCALE_BAR_PADDING = 2.0
DECORATION_GAP_MM = 2.0
# A decoration covering at most this share of content cells counts as free;
# up to LIGHT_SHARE it is lightly covering. Anchors are compared by these
# classes only, so a decoration never leaves its conventional position to
# gain a few percent on a map that is covered everywhere.
FREE_SHARE = 0.02
LIGHT_SHARE = 0.15


def coverage_class(share: float) -> int:
    """0 free, 1 light, 2 heavy coverage of map content."""
    return 0 if share <= FREE_SHARE else 1 if share <= LIGHT_SHARE else 2

TOP_LEFT, TOP_RIGHT = "top_left", "top_right"
BOTTOM_LEFT, BOTTOM_RIGHT = "bottom_left", "bottom_right"
TOP_CENTER, BOTTOM_CENTER = "top_center", "bottom_center"
MIDDLE_LEFT, MIDDLE_RIGHT = "middle_left", "middle_right"


@dataclass(frozen=True)
class DecorationRequest:
    """Size, frame margin and anchor preference of one decoration."""

    name: str
    width: float
    height: float
    margin: float
    anchors: Tuple[str, ...]


@dataclass(frozen=True)
class PlacedDecoration:
    """Chosen position; shares are measured on the protected occupancy grid.

    ``default_share`` is what the historical (first-preference) position would
    have covered; ``free_position_available`` tells whether any anchor was
    free of content.
    """

    name: str
    rect: Rect
    anchor: str
    occupied_share: float
    default_share: float
    free_position_available: bool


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


def anchored_rect(
    frame: Rect, width: float, height: float, margin: float, anchor: str
) -> Rect:
    """``width`` x ``height`` box at ``anchor`` of ``frame``, ``margin`` inside."""
    left, right = frame.x + margin, frame.right - margin - width
    top, bottom = frame.y + margin, frame.bottom - margin - height
    center_x = frame.x + (frame.width - width) / 2.0
    middle_y = frame.y + (frame.height - height) / 2.0
    positions = {
        TOP_LEFT: (left, top),
        TOP_RIGHT: (right, top),
        BOTTOM_LEFT: (left, bottom),
        BOTTOM_RIGHT: (right, bottom),
        TOP_CENTER: (center_x, top),
        BOTTOM_CENTER: (center_x, bottom),
        MIDDLE_LEFT: (left, middle_y),
        MIDDLE_RIGHT: (right, middle_y),
    }
    x, y = positions[anchor]
    return Rect(x, y, width, height)


def _grown(rect: Rect, by: float) -> Rect:
    return Rect(rect.x - by, rect.y - by, rect.width + 2 * by, rect.height + 2 * by)


def place_decorations(
    frame: Rect,
    requests: Sequence[DecorationRequest],
    occupancy: Optional[OccupancyGrid] = None,
) -> Dict[str, PlacedDecoration]:
    """Place decorations in request order, never overlapping one another.

    Without ``occupancy`` every decoration takes its first anchor that does
    not collide with an earlier one (the historical fixed layout).
    """
    placed: Dict[str, PlacedDecoration] = {}
    for request in requests:
        options = []
        default_share = None
        for index, anchor in enumerate(request.anchors):
            rect = anchored_rect(
                frame, request.width, request.height, request.margin, anchor
            )
            share = occupancy.occupied_share(rect) if occupancy else 0.0
            if default_share is None:
                default_share = share
            if not frame.contains(rect) or any(
                _grown(other.rect, DECORATION_GAP_MM).overlaps(rect)
                for other in placed.values()
            ):
                continue
            rank = coverage_class(share)
            options.append((rank, index, anchor, rect, share))
        if not options:
            raise ValueError("%s does not fit the map frame" % request.name)
        _, _, anchor, rect, share = min(options, key=lambda item: item[:2])
        placed[request.name] = PlacedDecoration(
            name=request.name,
            rect=rect,
            anchor=anchor,
            occupied_share=share,
            default_share=default_share or 0.0,
            free_position_available=any(item[0] == 0 for item in options),
        )
    return placed


def north_arrow_request() -> DecorationRequest:
    return DecorationRequest(
        "north_arrow",
        *NORTH_ARROW_SIZE,
        4.0,
        (TOP_LEFT, TOP_RIGHT, MIDDLE_LEFT, MIDDLE_RIGHT, BOTTOM_RIGHT, BOTTOM_LEFT),
    )


def scale_bar_request(width: float, height: float) -> DecorationRequest:
    return DecorationRequest(
        "scale_bar",
        width,
        height,
        3.0,
        (BOTTOM_LEFT, BOTTOM_RIGHT, BOTTOM_CENTER, TOP_LEFT, TOP_RIGHT, TOP_CENTER),
    )


def inset_size(frame: Rect) -> Tuple[float, float]:
    """Locator inset size: at most 60 x 45 mm and 30 % of the frame."""
    return (
        min(INSET_MAX_SIZE[0], frame.width * INSET_MAX_SHARE),
        min(INSET_MAX_SIZE[1], frame.height * INSET_MAX_SHARE),
    )


def inset_request(frame: Rect) -> DecorationRequest:
    return DecorationRequest(
        "inset_map",
        *inset_size(frame),
        3.0,
        (TOP_RIGHT, TOP_LEFT, BOTTOM_RIGHT, BOTTOM_LEFT),
    )


def scale_bar_background_size(
    bar_width: float, bar_height: float
) -> Tuple[float, float]:
    """White box behind the measured bar and the ``M 1 : n`` label above it."""
    return (
        bar_width + 2 * SCALE_BAR_PADDING,
        SCALE_BAR_LABEL_HEIGHT + bar_height + SCALE_BAR_PADDING / 4,
    )


def scale_bar_layout(background: Rect) -> ScaleBarPlacement:
    """Label on top, bar below it, both inset in the background."""
    return ScaleBarPlacement(
        background=background,
        bar_origin=(background.x + SCALE_BAR_PADDING, background.y + 5),
        label=Rect(
            background.x + SCALE_BAR_PADDING,
            background.y,
            background.width - 2 * SCALE_BAR_PADDING,
            SCALE_BAR_LABEL_HEIGHT,
        ),
    )


def north_arrow_rect(map_rect: Rect) -> Rect:
    return anchored_rect(map_rect, *NORTH_ARROW_SIZE, 4.0, TOP_LEFT)


def scale_bar_placement(map_rect: Rect) -> ScaleBarPlacement:
    """Historical fixed scale bar block in the lower-left map corner."""
    return scale_bar_layout(
        anchored_rect(map_rect, *SCALE_BAR_DEFAULT_SIZE, 3.0, BOTTOM_LEFT)
    )


def inset_rect(map_rect: Rect) -> Rect:
    """Locator inset in the upper-right map corner, at most 30 % of the frame."""
    return anchored_rect(map_rect, *inset_size(map_rect), 3.0, TOP_RIGHT)


def map_decorations(map_rect: Rect) -> MapDecorations:
    """Historical fixed positions (used when no occupancy analysis is run)."""
    return MapDecorations(
        north_arrow=north_arrow_rect(map_rect),
        scale_bar=scale_bar_placement(map_rect),
        inset=inset_rect(map_rect),
    )
