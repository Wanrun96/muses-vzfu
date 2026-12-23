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

from dataclasses import dataclass, replace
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
# Distance (mm) between a decoration and the map frame edge.
NORTH_ARROW_MARGIN_MM = 4.0
SCALE_BAR_MARGIN_MM = 3.0
INSET_MARGIN_MM = 3.0
# A decoration covering at most this share of content cells counts as free;
# up to LIGHT_SHARE it is lightly covering. Anchors are compared by these
# classes only, so a decoration never leaves its conventional position to
# gain a few percent on a map that is covered everywhere.
FREE_SHARE = 0.02
LIGHT_SHARE = 0.15
COVERAGE_FREE, COVERAGE_LIGHT, COVERAGE_HEAVY = 0, 1, 2

TOP_LEFT, TOP_RIGHT = "top_left", "top_right"
BOTTOM_LEFT, BOTTOM_RIGHT = "bottom_left", "bottom_right"
TOP_CENTER, BOTTOM_CENTER = "top_center", "bottom_center"
MIDDLE_LEFT, MIDDLE_RIGHT = "middle_left", "middle_right"


def coverage_class(share: float) -> int:
    """Coverage class of map content: 0 free, 1 light, 2 heavy."""
    if share <= FREE_SHARE:
        return COVERAGE_FREE
    if share <= LIGHT_SHARE:
        return COVERAGE_LIGHT
    return COVERAGE_HEAVY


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
    container: str = "map"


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


@dataclass(frozen=True)
class _AnchorOption:
    """A collision-free anchor of one decoration and the content it covers."""

    coverage: int
    preference: int
    anchor: str
    rect: Rect
    share: float

    def rank(self) -> Tuple[int, int]:
        """Lower is better: coverage class first, cartographic preference second."""
        return (self.coverage, self.preference)


def _collides(rect: Rect, frame: Rect, placed: Dict[str, PlacedDecoration]) -> bool:
    """Outside the frame or closer than the gap to an already placed decoration."""
    if not frame.contains(rect):
        return True
    return any(
        _grown(other.rect, DECORATION_GAP_MM).overlaps(rect)
        for other in placed.values()
    )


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
        options: list[_AnchorOption] = []
        default_share = None
        for preference, anchor in enumerate(request.anchors):
            rect = anchored_rect(
                frame, request.width, request.height, request.margin, anchor
            )
            share = occupancy.occupied_share(rect) if occupancy else 0.0
            if default_share is None:
                default_share = share
            if _collides(rect, frame, placed):
                continue
            options.append(
                _AnchorOption(coverage_class(share), preference, anchor, rect, share)
            )
        if not options:
            raise ValueError("%s does not fit the map frame" % request.name)
        best = min(options, key=_AnchorOption.rank)
        placed[request.name] = PlacedDecoration(
            name=request.name,
            rect=best.rect,
            anchor=best.anchor,
            occupied_share=best.share,
            default_share=default_share or 0.0,
            free_position_available=any(
                option.coverage == COVERAGE_FREE for option in options
            ),
        )
    return placed


def overview_panel(
    placed: Dict[str, PlacedDecoration], space: Rect, inset_ratio: float
) -> Dict[str, PlacedDecoration]:
    """Keep the overview clear if the entire locator group fits below the notes.

    The locator and arrow form one centred row, the scale bar another.
    Preserve the original placement if all anchors were free or the panel
    cannot take the group at its measured size.
    """
    group = ("inset_map", "north_arrow", "scale_bar")
    if inset_ratio <= 0 or not all(name in placed for name in group):
        return placed
    if all(placed[name].occupied_share <= FREE_SHARE for name in group):
        return placed
    inset, north, bar = (placed[name].rect for name in group)
    gap = 2 * DECORATION_GAP_MM
    width = min(inset.width, inset.height * inset_ratio)
    height = width / inset_ratio
    row_width = width + gap + north.width
    row_height = max(height, north.height)
    block_height = row_height + gap + bar.height
    if max(row_width, bar.width) > space.width or block_height + 2 * gap > space.height:
        return placed
    left = space.x + (space.width - row_width) / 2
    top = space.y + (space.height - block_height) / 2
    boxes = (
        Rect(left, top + (row_height - height) / 2, width, height),
        Rect(
            left + width + gap,
            top + (row_height - north.height) / 2,
            north.width,
            north.height,
        ),
        Rect(
            space.x + (space.width - bar.width) / 2,
            top + row_height + gap,
            bar.width,
            bar.height,
        ),
    )
    result = placed.copy()
    for name, box in zip(group, boxes):
        result[name] = replace(
            placed[name], rect=box, anchor="panel", occupied_share=0.0,
            free_position_available=True, container="panel",
        )
    return result


def north_arrow_request() -> DecorationRequest:
    return DecorationRequest(
        "north_arrow",
        *NORTH_ARROW_SIZE,
        NORTH_ARROW_MARGIN_MM,
        (TOP_LEFT, TOP_RIGHT, MIDDLE_LEFT, MIDDLE_RIGHT, BOTTOM_RIGHT, BOTTOM_LEFT),
    )


def scale_bar_request(width: float, height: float) -> DecorationRequest:
    return DecorationRequest(
        "scale_bar",
        width,
        height,
        SCALE_BAR_MARGIN_MM,
        (BOTTOM_LEFT, BOTTOM_RIGHT, BOTTOM_CENTER, TOP_LEFT, TOP_RIGHT, TOP_CENTER),
    )


def notes_request(width: float, height: float) -> DecorationRequest:
    """Notes moved into the map frame: corners away from the scale bar first."""
    return DecorationRequest(
        "notes",
        width,
        height,
        SCALE_BAR_MARGIN_MM,
        (BOTTOM_RIGHT, TOP_RIGHT, BOTTOM_LEFT, TOP_LEFT, MIDDLE_RIGHT, MIDDLE_LEFT),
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
        INSET_MARGIN_MM,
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
        bar_origin=(
            background.x + SCALE_BAR_PADDING,
            background.y + SCALE_BAR_LABEL_HEIGHT,
        ),
        label=Rect(
            background.x + SCALE_BAR_PADDING,
            background.y,
            background.width - 2 * SCALE_BAR_PADDING,
            SCALE_BAR_LABEL_HEIGHT,
        ),
    )


def north_arrow_rect(map_rect: Rect) -> Rect:
    return anchored_rect(map_rect, *NORTH_ARROW_SIZE, NORTH_ARROW_MARGIN_MM, TOP_LEFT)


def scale_bar_placement(map_rect: Rect) -> ScaleBarPlacement:
    """Historical fixed scale bar block in the lower-left map corner."""
    return scale_bar_layout(
        anchored_rect(
            map_rect, *SCALE_BAR_DEFAULT_SIZE, SCALE_BAR_MARGIN_MM, BOTTOM_LEFT
        )
    )


def inset_rect(map_rect: Rect) -> Rect:
    """Locator inset in the upper-right map corner, at most 30 % of the frame."""
    return anchored_rect(map_rect, *inset_size(map_rect), INSET_MARGIN_MM, TOP_RIGHT)


def map_decorations(map_rect: Rect) -> MapDecorations:
    """Historical fixed positions (used when no occupancy analysis is run)."""
    return MapDecorations(
        north_arrow=north_arrow_rect(map_rect),
        scale_bar=scale_bar_placement(map_rect),
        inset=inset_rect(map_rect),
    )
