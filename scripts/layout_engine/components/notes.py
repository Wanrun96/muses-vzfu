# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Explanatory notes placed directly under the legend."""

from __future__ import annotations

from typing import Sequence

from ..models import Rect
from ..rendering.session import RenderSession
from ..templates.blocks import TextBlock
from ..text_fit import text_height
from ..text import NOTES_FONT_SIZE, estimate_notes_height, notes_text
from ..validation.readability import NOTES_GAP_MM

MIN_NOTES_HEIGHT_MM = 3.4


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
