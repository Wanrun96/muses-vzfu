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
from ..geometry.placement import map_decorations
from ..models import CheckResult, CheckStatus, ContentMeasurement, LayoutCandidate
from ..models import TypographyConfig
from ..templates.side_panel import PAGE_A3
from .factory import LayoutItemFactory
from .session import RenderSession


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
        notes = context.content.notes
        notes_height = self.notes.measure(notes)
        sizes = self.legend.measure(
            session.legend,
            session.render_context,
            context.config.max_legend_columns,
            notes_height,
            self.notes.reserved_gap(notes),
        )
        return ContentMeasurement(
            legend_sizes=sizes,
            notes_height_mm=notes_height,
            legend_font_size=context.config.effective_legend_font_size,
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
        notes_top = self.legend.build(session, candidate, measurement.notes_height_mm)
        self.notes.build(
            session, context.content.notes, candidate.legend_rect, notes_top
        )
        decorations = map_decorations(candidate.map_rect)
        self.north_arrow.build(session, decorations.north_arrow)
        self.scale_bar.build(session, decorations.scale_bar, candidate.scale)
        self.metadata.build(session, context, candidate)
        self.inset.build(session, context.content.inset, decorations.inset)
        built.record_checks([self._text_fit_check(session)])
        return built

    @staticmethod
    def _text_fit_check(session: RenderSession) -> CheckResult:
        """Every label raises on overflow, so reaching here means all fitted."""
        count = session.factory.text_boxes_checked
        status = CheckStatus.PASSED if count else CheckStatus.NOT_CHECKED
        return CheckResult("text_fit", status, ("%d text boxes verified" % count,))
