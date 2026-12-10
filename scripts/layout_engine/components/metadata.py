# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Information block (cadastre, CRS, scale, date, author) and data sources."""

from __future__ import annotations

from ..context import LayoutContext
from ..models import LayoutCandidate
from ..rendering.session import RenderSession
from ..templates import metadata_blocks
from ..text import metadata_text


class MetadataComponent:
    name = "metadata"

    def build(
        self, session: RenderSession, context: LayoutContext, candidate: LayoutCandidate
    ) -> None:
        blocks = metadata_blocks(
            candidate.template,
            candidate.info_rect,
            metadata_text(context.site, candidate.scale, candidate.page_format),
            context.content.source,
            session.factory.metrics,
        )
        for block in blocks:
            session.factory.label(block)
        session.built.place("information", candidate.info_rect, "panel")
        session.built.record(self.name)
