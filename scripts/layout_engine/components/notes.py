# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Explanatory notes placed directly under the legend."""

from __future__ import annotations

from typing import Sequence

from ..models import Rect
from ..rendering.session import RenderSession
from ..templates.blocks import TextBlock
from ..text import estimate_notes_height, notes_text
from ..validation.readability import NOTES_GAP_MM

NOTES_FONT_SIZE = 7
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
        session.factory.label(
            TextBlock(
                notes_text(notes),
                Rect(
                    legend_rect.x,
                    top,
                    legend_rect.width,
                    max(MIN_NOTES_HEIGHT_MM, legend_rect.bottom - top),
                ),
                NOTES_FONT_SIZE,
                italic=True,
            )
        )
        session.built.record(self.name)
