# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Builds a QGIS print layout for a context and a selected candidate."""

from __future__ import annotations

from typing import Any

from qgis.core import QgsLayoutSize, QgsLayoutUtils, QgsPrintLayout, QgsUnitTypes

from ..components.frame import FrameComponent
from ..components.header import HeaderComponent
from ..components.inset_map import InsetMapComponent
from ..components.legend import LegendComponent
from ..components.map_frame import MapFrameComponent
from ..components.metadata import MetadataComponent
from ..components.north_arrow import NorthArrowComponent
from ..components.notes import NotesComponent
from ..components.scale_bar import ScaleBarComponent
from ..context import BuiltLayout, LayoutContext
from ..geometry.placement import (
    inset_request,
    north_arrow_request,
    place_decorations,
    scale_bar_layout,
    scale_bar_request,
)
from ..geometry.scale import scale_bar_spec
from ..models import CheckResult, CheckStatus, ContentMeasurement, LayoutCandidate
from ..models import TypographyConfig
from ..templates import PanelInput, PanelText
from ..templates.side_panel import PAGE_A3
from ..text import header_text, metadata_text
from .factory import LayoutItemFactory
from .occupancy import render_occupancy
from .session import RenderSession

# Protective margin (mm) kept between map content and decorations.
CONTENT_MARGIN_MM = 1.5


def _set_page_size(layout: Any, width: float, height: float) -> None:
    layout.pageCollection().page(0).setPageSize(
        QgsLayoutSize(width, height, QgsUnitTypes.LayoutMillimeters)
    )


class LayoutRenderer:
    """Three steps: ``start`` (items needed for measuring), ``measure``, ``build``."""

    def __init__(
        self, project: Any, crs: Any, north_arrow_svg: str, typography: TypographyConfig
    ) -> None:
        self._project = project
        self._crs = crs
        self._typography = typography
        self.map_frame = MapFrameComponent(crs)
        self.frame = FrameComponent()
        self.header = HeaderComponent()
        self.legend = LegendComponent(typography)
        self.notes = NotesComponent()
        self.north_arrow = NorthArrowComponent(north_arrow_svg)
        self.scale_bar = ScaleBarComponent()
        self.metadata = MetadataComponent()
        self.inset = InsetMapComponent(crs)

    def start(self, context: LayoutContext) -> RenderSession:
        layout = QgsPrintLayout(self._project)
        layout.initializeDefaults()
        _set_page_size(layout, *PAGE_A3)
        factory = LayoutItemFactory(layout, self._typography)
        map_item = self.map_frame.create(factory, context)
        legend, legend_root = self.legend.create(
            layout,
            map_item,
            context.content.legend_layers,
            context.config.effective_legend_font_size,
        )
        return RenderSession(
            layout=layout,
            factory=factory,
            map_item=map_item,
            legend=legend,
            legend_root=legend_root,
            render_context=QgsLayoutUtils.createRenderContextForLayout(layout, None),
            built=BuiltLayout(layout=layout, page_size_mm=PAGE_A3),
        )

    def measure(
        self, session: RenderSession, context: LayoutContext
    ) -> ContentMeasurement:
        """Legend sizes per column count plus the measured panel text.

        The notes are measured per candidate (at its legend width), so the
        legend sizes returned here exclude them.
        """
        content = context.content
        sizes = self.legend.measure(
            session.legend,
            session.render_context,
            context.config.max_legend_columns,
            0.0,
            0.0,
        )
        panel = PanelInput(
            PanelText(
                header=header_text(context.site, content.identity),
                info=metadata_text(context.site, max(context.config.allowed_scales)),
                source=content.source,
                notes=tuple(content.notes),
            ),
            session.factory.metrics,
        )
        return ContentMeasurement(
            legend_sizes=sizes,
            notes_height_mm=self.notes.measure(content.notes),
            legend_font_size=context.config.effective_legend_font_size,
            panel=panel,
        )

    def build(
        self,
        session: RenderSession,
        context: LayoutContext,
        candidate: LayoutCandidate,
        measurement: ContentMeasurement,
    ) -> BuiltLayout:
        """Add all components; their order defines the stacking order on the page."""
        page = (candidate.page_width_mm, candidate.page_height_mm)
        _set_page_size(session.layout, *page)
        built = session.built
        built.page_size_mm = page
        built.has_notes = bool(context.content.notes)
        built.has_inset = context.content.inset is not None
        self.map_frame.build(session, context, candidate)
        self.frame.build(session, candidate)
        self.header.build(session, context, candidate)
        notes_height = (
            measurement.notes_height_mm
            if candidate.notes_height_mm is None
            else candidate.notes_height_mm
        )
        notes_top = self.legend.build(session, candidate, notes_height)
        self.notes.build(
            session, context.content.notes, candidate.legend_rect, notes_top
        )
        self._build_decorations(session, context, candidate)
        self.metadata.build(session, context, candidate)
        built.record_checks([self._text_fit_check(session)])
        return built

    def _build_decorations(
        self, session: RenderSession, context: LayoutContext, candidate: LayoutCandidate
    ) -> None:
        """Place north arrow, scale bar and inset where they cover no content."""
        frame = candidate.map_rect
        occupancy = render_occupancy(
            context.content.layers, self._crs, candidate.extent, frame
        )
        segment, segments = scale_bar_spec(candidate.scale, frame.width)
        bar_size = self.scale_bar.background_size(session, segment, segments)
        inset = context.content.inset
        requests = [inset_request(frame)] if inset is not None else []
        requests += [scale_bar_request(*bar_size), north_arrow_request()]
        placed = place_decorations(
            frame, requests, occupancy.dilated(CONTENT_MARGIN_MM)
        )
        session.built.decorations = placed
        session.built.content_share = occupancy.occupied_ratio
        self.north_arrow.build(session, placed["north_arrow"].rect)
        self.scale_bar.build(
            session,
            scale_bar_layout(placed["scale_bar"].rect),
            candidate.scale,
            segment,
            segments,
        )
        if inset is not None:
            self.inset.build(session, inset, placed["inset_map"].rect)

    @staticmethod
    def _text_fit_check(session: RenderSession) -> CheckResult:
        """Every label raises on overflow, so reaching here means all fitted."""
        count = session.factory.text_boxes_checked
        status = CheckStatus.PASSED if count else CheckStatus.NOT_CHECKED
        return CheckResult("text_fit", status, ("%d text boxes verified" % count,))
