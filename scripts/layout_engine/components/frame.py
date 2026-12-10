# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Page frame and the boxes of the information panel."""

from __future__ import annotations

from ..models import LayoutCandidate, Rect
from ..rendering.factory import PAGE_FRAME, PANEL_BOX
from ..rendering.session import RenderSession

PAGE_FRAME_INSET = 5.0


def page_frame_rect(page_width: float, page_height: float) -> Rect:
    return Rect(
        PAGE_FRAME_INSET,
        PAGE_FRAME_INSET,
        page_width - 2 * PAGE_FRAME_INSET,
        page_height - 2 * PAGE_FRAME_INSET,
    )


class FrameComponent:
    """Outer page frame, panel outline, header box and information box."""

    name = "frame"

    def build(self, session: RenderSession, candidate: LayoutCandidate) -> None:
        factory = session.factory
        factory.rectangle(
            page_frame_rect(candidate.page_width_mm, candidate.page_height_mm),
            PAGE_FRAME,
        )
        for box in (candidate.panel_rect, candidate.header_rect, candidate.info_rect):
            factory.rectangle(box, PANEL_BOX)
        session.built.place("panel", candidate.panel_rect, "page")
        session.built.record(self.name)
