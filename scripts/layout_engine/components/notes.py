# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Explanatory notes: under the legend, or in a free corner of the map frame."""

from __future__ import annotations

from typing import Sequence, Tuple

from ..models import Rect
from ..rendering.factory import SCALE_BACKGROUND
from ..rendering.session import RenderSession
from ..templates.blocks import TextBlock
from ..text_fit import TextMetrics, text_height
from ..text import NOTES_FONT_SIZE, estimate_notes_height, notes_text
from ..validation.readability import NOTES_GAP_MM

MIN_NOTES_HEIGHT_MM = 3.4


# Notes moved into the map frame (concession NOTES_ON_MAP): box width and
# the white background's inner padding, in mm.
MAP_NOTES_MAX_WIDTH_MM = 95.0
MAP_NOTES_MAX_FRAME_SHARE = 0.4
MAP_NOTES_PADDING_MM = 1.5


def map_notes_size(
    notes: Sequence[str], frame_width: float, metrics: TextMetrics
) -> Tuple[float, float]:
    """(width, height) of the notes box placed inside the map frame."""
    width = min(MAP_NOTES_MAX_WIDTH_MM, frame_width * MAP_NOTES_MAX_FRAME_SHARE)
    inner = width - 2 * MAP_NOTES_PADDING_MM
    height = text_height(
        notes_text(notes), inner, NOTES_FONT_SIZE, metrics, italic=True
    )
    return width, height + 2 * MAP_NOTES_PADDING_MM


class NotesComponent:
    name = "notes"

    def measure(self, notes: Sequence[str]) -> float:
        """Reserved height (mm); the legend measurement adds it to each column count."""
        return estimate_notes_height(notes)

    @staticmethod
    def reserved_gap(notes: Sequence[str]) -> float:
        return NOTES_GAP_MM if notes else 0

    def build(
        self,
        session: RenderSession,
        notes: Sequence[str],
        legend_rect: Rect,
        top: float,
    ) -> None:
        if not notes:
            return
        rect = Rect(
            legend_rect.x,
            top,
            legend_rect.width,
            max(MIN_NOTES_HEIGHT_MM, legend_rect.bottom - top),
        )
        text = notes_text(notes)
        session.factory.label(TextBlock(text, rect, NOTES_FONT_SIZE, italic=True))
        # The label box reaches the legend region's bottom; the recorded box
        # is the measured text, which is what the panel actually shows.
        drawn = text_height(
            text, rect.width, NOTES_FONT_SIZE, session.factory.metrics, italic=True
        )
        session.built.place(
            self.name,
            Rect(rect.x, rect.y, rect.width, min(rect.height, drawn)),
            "panel",
        )
        session.built.record(self.name)

    def build_on_map(
        self, session: RenderSession, notes: Sequence[str], box: Rect
    ) -> None:
        """Notes in a white box inside the map frame (placed by occupancy)."""
        session.factory.rectangle(box, SCALE_BACKGROUND)
        inner = Rect(
            box.x + MAP_NOTES_PADDING_MM,
            box.y + MAP_NOTES_PADDING_MM,
            box.width - 2 * MAP_NOTES_PADDING_MM,
            box.height - 2 * MAP_NOTES_PADDING_MM,
        )
        session.factory.label(
            TextBlock(notes_text(notes), inner, NOTES_FONT_SIZE, italic=True)
        )
        session.built.place(self.name, box, "map")
        session.built.record(self.name)
