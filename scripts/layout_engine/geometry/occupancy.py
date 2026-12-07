# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Page occupancy metrics of a planned layout."""

from __future__ import annotations

from typing import Iterable, List, Sequence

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


class OccupancyGrid:
    """Which cells of the map frame show thematic content.

    ``cells`` holds one byte per cell, row by row from the frame's top-left
    corner (1 = occupied). Shares of any rectangle are answered in constant
    time from a summed-area table.
    """

    def __init__(
        self, frame: Rect, columns: int, rows: int, cells: Sequence[int]
    ) -> None:
        if columns <= 0 or rows <= 0 or len(cells) != columns * rows:
            raise ValueError("occupancy grid size does not match its cells")
        self.frame = frame
        self.columns = columns
        self.rows = rows
        self.cells = bytes(1 if value else 0 for value in cells)
        self._integral = self._summed_area()

    def _summed_area(self) -> List[int]:
        width = self.columns + 1
        table = [0] * (width * (self.rows + 1))
        for row in range(self.rows):
            running = 0
            base = row * self.columns
            for column in range(self.columns):
                running += self.cells[base + column]
                table[(row + 1) * width + column + 1] = (
                    table[row * width + column + 1] + running
                )
        return table

    @property
    def cell_width(self) -> float:
        return self.frame.width / self.columns

    @property
    def cell_height(self) -> float:
        return self.frame.height / self.rows

    def _span(self, start: float, length: float, cell: float, count: int):
        first = int(max(0.0, (start / cell) + 1e-9))
        last = int(min(float(count), -(-((start + length) / cell - 1e-9) // 1)))
        return min(first, count), max(min(first, count), last)

    def occupied_share(self, rect: Rect) -> float:
        """Share (0..1) of the cells under ``rect`` that hold content."""
        c0, c1 = self._span(
            rect.x - self.frame.x, rect.width, self.cell_width, self.columns
        )
        r0, r1 = self._span(
            rect.y - self.frame.y, rect.height, self.cell_height, self.rows
        )
        total = (c1 - c0) * (r1 - r0)
        if total <= 0:
            return 0.0
        width, table = self.columns + 1, self._integral
        occupied = (
            table[r1 * width + c1]
            - table[r0 * width + c1]
            - table[r1 * width + c0]
            + table[r0 * width + c0]
        )
        return occupied / total

    @property
    def occupied_ratio(self) -> float:
        """Share of the whole frame holding content."""
        return sum(self.cells) / len(self.cells)

    def dilated(self, radius_mm: float) -> "OccupancyGrid":
        """Grid with content grown by ``radius_mm`` (a protective margin)."""
        reach_x = int(-(-radius_mm // self.cell_width))
        reach_y = int(-(-radius_mm // self.cell_height))
        if reach_x <= 0 and reach_y <= 0:
            return self
        cells = bytearray(len(self.cells))
        for row in range(self.rows):
            for column in range(self.columns):
                if self.cells[row * self.columns + column]:
                    for r in range(
                        max(0, row - reach_y), min(self.rows, row + reach_y + 1)
                    ):
                        start = r * self.columns
                        lo = max(0, column - reach_x)
                        hi = min(self.columns, column + reach_x + 1)
                        cells[start + lo : start + hi] = b"\x01" * (hi - lo)
        return OccupancyGrid(self.frame, self.columns, self.rows, cells)
