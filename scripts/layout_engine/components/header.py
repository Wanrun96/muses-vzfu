# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Title block: project, series, part, sheet designation and title."""

from __future__ import annotations

from ..context import LayoutContext
from ..models import LayoutCandidate
from ..rendering.session import RenderSession
from ..templates import header_blocks
from ..text import header_text


class HeaderComponent:
    name = "header"

    def build(
        self, session: RenderSession, context: LayoutContext, candidate: LayoutCandidate
    ) -> None:
        content = header_text(context.site, context.content.identity)
        blocks = header_blocks(
            candidate.template,
            candidate.header_rect,
            content,
            session.factory.metrics,
        )
        for block in blocks:
            session.factory.label(block)
        session.built.place(self.name, candidate.header_rect, "panel")
        session.built.record(self.name)
