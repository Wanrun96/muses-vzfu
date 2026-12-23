# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Atlas sheet grid: split a territory too large for one sheet (QGIS-free).

A territory that does not fit the target scale on any allowed page format is
covered by a regular grid of sheets, each showing the ground extent of one
map frame at the target scale. Neighbouring sheets overlap by a share of
their extent so that features on a sheet edge are fully visible on one of
them. Sheets are numbered in reading order: rows from north to south,
columns from west to east.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, List, Optional

from ..models import Bounds

# Tiles are a hair smaller than the frame so that rounding never pushes the
# required scale of a re-planned tile past the target to the next scale.
TILE_FIT_MARGIN = 0.999


@dataclass(frozen=True)
class AtlasTile:
    """One atlas sheet: its number (from 1), grid position and ground extent."""

    number: int
    row: int
    column: int
    bounds: Bounds


def tile_ground_size(
    frame_width_mm: float, frame_height_mm: float, scale: int, padding: float
) -> tuple:
    """Ground size (m) a sheet covers: the frame at ``scale`` minus the padding.

    The padding is the same extent padding the planner adds around the
    requested bounds, so a tile planned again by itself still fits its frame
    at ``scale``.
    """
    factor = scale / 1000.0 / (1.0 + padding) * TILE_FIT_MARGIN
    return frame_width_mm * factor, frame_height_mm * factor


def _axis_count(extent: float, tile: float, step: float) -> int:
    if extent <= tile:
        return 1
    return 1 + int(math.ceil((extent - tile) / step - 1e-9))


def atlas_tiles(
    bounds: Bounds,
    tile_width: float,
    tile_height: float,
    overlap: float,
    keep: Optional[Callable[[Bounds], bool]] = None,
) -> List[AtlasTile]:
    """Grid of tiles covering ``bounds``, centred on them; empty tiles dropped.

    ``tile_width`` / ``tile_height`` are ground metres, ``overlap`` the share
    of a tile repeated on its neighbour (0 <= overlap < 0.5). ``keep`` tells
    whether a tile shows any of the territory (e.g. intersects the study
    area polygon); without it every tile of the grid is kept.
    """
    if tile_width <= 0 or tile_height <= 0:
        raise ValueError("atlas tiles must have a positive size")
    if not 0 <= overlap < 0.5:
        raise ValueError("atlas overlap must be in [0, 0.5)")
    xmin, ymin, xmax, ymax = bounds
    step_x = tile_width * (1.0 - overlap)
    step_y = tile_height * (1.0 - overlap)
    columns = _axis_count(xmax - xmin, tile_width, step_x)
    rows = _axis_count(ymax - ymin, tile_height, step_y)
    grid_width = tile_width + (columns - 1) * step_x
    grid_height = tile_height + (rows - 1) * step_y
    left = (xmin + xmax) / 2.0 - grid_width / 2.0
    top = (ymin + ymax) / 2.0 + grid_height / 2.0
    tiles: List[AtlasTile] = []
    for row in range(rows):
        for column in range(columns):
            x0 = left + column * step_x
            y1 = top - row * step_y
            tile_bounds = (x0, y1 - tile_height, x0 + tile_width, y1)
            if keep is not None and not keep(tile_bounds):
                continue
            tiles.append(AtlasTile(len(tiles) + 1, row, column, tile_bounds))
    return tiles


def tile_filename(name: str, number: int) -> str:
    """Output name of atlas sheet ``number`` (``VZFU/C_UM_4`` → ``..._list_03``)."""
    return "%s_list_%02d" % (name, number)
