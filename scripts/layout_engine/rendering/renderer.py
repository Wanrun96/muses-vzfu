# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Builds a QGIS print layout for a context and a selected candidate."""

from __future__ import annotations

from typing import Any, Dict, Sequence, Tuple

from qgis.core import (
    QgsFeature,
    QgsGeometry,
    QgsLayoutSize,
    QgsLayoutUtils,
    QgsPrintLayout,
    QgsRectangle,
    QgsUnitTypes,
    QgsVectorLayer,
)

from ..components.frame import FrameComponent
from ..components.header import HeaderComponent
from ..components.inset_map import InsetMapComponent
from ..components.legend import LegendComponent
from ..components.map_frame import MapFrameComponent
from ..components.metadata import MetadataComponent
from ..components.north_arrow import NorthArrowComponent
from ..components.notes import NotesComponent, map_notes_size
from ..components.scale_bar import ScaleBarComponent
from ..context import BuiltLayout, LayoutContext
from ..exceptions import LayoutValidationError
from ..geometry.placement import (
    COVERAGE_HEAVY,
    coverage_class,
    inset_request,
    north_arrow_request,
    notes_request,
    overview_panel,
    place_decorations,
    scale_bar_layout,
    scale_bar_request,
)
from ..geometry.atlas import AtlasTile
from ..geometry.scale import scale_bar_spec
from ..models import CheckResult, CheckStatus, ContentMeasurement, LayoutCandidate
from ..models import Rect, TypographyConfig
from ..styling.labels import label
from ..styling.symbols import fill_sym, single
from ..templates import PanelInput, PanelText
from ..templates.side_panel import PAGE_A3
from ..text import header_text, metadata_text
from .factory import LayoutItemFactory
from .occupancy import render_occupancy
from .session import RenderSession

# Protective margin (mm) kept between map content and decorations.
CONTENT_MARGIN_MM = 1.5
# Tick labels are measured in the layout's label font, which may differ
# slightly from the scale bar's own font family; keep a 15 % reserve.
SCALE_BAR_LABEL_SAFETY = 1.15
ATLAS_INDEX_NAME = "Klad mapových listov"
ATLAS_INDEX_COLOR = "#1f3c88"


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

    def atlas_index_layer(self, tiles: Sequence[AtlasTile]) -> Any:
        """Memory layer outlining the atlas sheets with their numbers.

        Drawn on the overview sheet; the caller registers it in the project
        and releases it after rendering.
        """
        layer = QgsVectorLayer(
            "Polygon?crs=%s&field=list:integer" % self._crs.authid(),
            ATLAS_INDEX_NAME,
            "memory",
        )
        features = []
        for tile in tiles:
            feature = QgsFeature(layer.fields())
            feature.setGeometry(QgsGeometry.fromRect(QgsRectangle(*tile.bounds)))
            feature.setAttributes([tile.number])
            features.append(feature)
        layer.dataProvider().addFeatures(features)
        layer.updateExtents()
        single(layer, fill_sym("#00000000", ATLAS_INDEX_COLOR, 0.5))
        label(layer, '"list"', 16, ATLAS_INDEX_COLOR, bold=True)
        return layer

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
        sizes_by_font = self._measure_legend_fonts(session, context)
        sizes = next(iter(sizes_by_font.values()))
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
            legend_sizes_by_font=sizes_by_font,
        )

    def _measure_legend_fonts(
        self, session: RenderSession, context: LayoutContext
    ) -> Dict[float, Dict[int, Tuple[float, float]]]:
        """Legend sizes per column count at the preferred, then minimum font.

        The minimum size is a readability concession the planner may use when
        the legend does not fit at the preferred size. The legend is left
        styled at the preferred size.
        """
        config = context.config
        preferred = config.effective_legend_font_size
        fonts = [preferred]
        if config.min_legend_font_size < preferred:
            fonts.append(config.min_legend_font_size)
        sizes_by_font = {}
        for font_size in fonts:
            self.legend.set_label_size(session.legend, font_size)
            sizes_by_font[font_size] = self.legend.measure(
                session.legend,
                session.render_context,
                config.max_legend_columns,
                0.0,
                0.0,
                context.content.legend_picture,
            )
        self.legend.set_label_size(session.legend, preferred)
        return sizes_by_font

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
        notes_top = self.legend.build(
            session, candidate, notes_height, context.content.legend_picture
        )
        if not candidate.notes_on_map:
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
        inset = context.content.inset
        segment, segments = self._scale_bar_segments(
            session, candidate, inset is not None
        )
        bar_size = self.scale_bar.background_size(session, segment, segments)
        requests = [inset_request(frame)] if inset is not None else []
        requests += [scale_bar_request(*bar_size), north_arrow_request()]
        notes = context.content.notes
        if candidate.notes_on_map and notes:
            size = map_notes_size(notes, frame.width, session.factory.metrics)
            requests.append(notes_request(*size))
        try:
            placed = place_decorations(
                frame, requests, occupancy.dilated(CONTENT_MARGIN_MM)
            )
        except ValueError as error:  # a decoration larger than the free frame
            raise LayoutValidationError(str(error)) from error
        if inset is not None:
            legend = candidate.legend_rect
            top = max(
                [legend.y] + [
                    item.rect.bottom for item in session.built.elements
                    if item.container == "panel" and item.rect.overlaps(legend)
                ]
            )
            space = Rect(legend.x, top, legend.width, legend.bottom - top)
            placed = overview_panel(
                placed, space, inset.extent.width() / inset.extent.height()
            )
        session.built.decorations = placed
        session.built.content_share = occupancy.occupied_ratio
        if "notes" in placed:
            self._require_free_notes_position(placed["notes"])
            self.notes.build_on_map(session, notes, placed["notes"].rect)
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

    def _scale_bar_segments(
        self, session: RenderSession, candidate: LayoutCandidate, overview: bool = False
    ) -> Tuple[float, int]:
        """Segments whose tick labels, measured in the bar's font, do not touch."""
        size = self.scale_bar.label_size_pt(session)
        metrics = session.factory.metrics

        def label_width(text: str) -> float:
            return metrics.width(text, size, False, False) * SCALE_BAR_LABEL_SAFETY

        segment, segments = scale_bar_spec(
            candidate.scale, candidate.map_rect.width, label_width
        )
        if overview:
            # Keep the labelled distance of each segment. Only shorten the
            # number of segments if the measured box exceeds the panel width.
            while segments > 2:
                width, _ = self.scale_bar.background_size(session, segment, segments)
                if width <= candidate.legend_rect.width:
                    break
                segments -= 1
        session.built.record_checks(
            [
                CheckResult(
                    "scale_bar_labels",
                    CheckStatus.PASSED,
                    ("%d x %g m, labels apart" % (segments, segment),),
                )
            ]
        )
        return segment, segments

    @staticmethod
    def _require_free_notes_position(placed: Any) -> None:
        """Notes leave the panel only for a position that hides (almost) no content."""
        if coverage_class(placed.occupied_share) == COVERAGE_HEAVY:
            raise LayoutValidationError(
                "notes moved to the map would cover %.0f %% of map content"
                % (100 * placed.occupied_share)
            )

    @staticmethod
    def _text_fit_check(session: RenderSession) -> CheckResult:
        """Every label raises on overflow, so reaching here means all fitted."""
        count = session.factory.text_boxes_checked
        status = CheckStatus.PASSED if count else CheckStatus.NOT_CHECKED
        return CheckResult("text_fit", status, ("%d text boxes verified" % count,))
