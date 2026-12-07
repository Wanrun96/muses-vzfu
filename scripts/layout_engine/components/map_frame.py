# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Main map frame."""

from __future__ import annotations

from typing import Any

from qgis.core import QgsLayoutMeasurement, QgsRectangle
from qgis.PyQt.QtGui import QColor

from ..context import LayoutContext
from ..exceptions import LayoutValidationError
from ..models import LayoutCandidate
from ..rendering.factory import LayoutItemFactory, place
from ..rendering.session import RenderSession
from ..rendering.study_area import rectangle_bounds
from ..validation.geometry import check_rendered_extent, check_rendered_scale

FRAME_STROKE_MM = 0.4


class MapFrameComponent:
    """Creates the map item early (the legend links to it), positions it later."""

    name = "map"

    def __init__(self, crs: Any) -> None:
        self._crs = crs

    def create(self, factory: LayoutItemFactory, context: LayoutContext) -> Any:
        return factory.add(factory.map(context.content.layers, self._crs))

    def build(
        self, session: RenderSession, context: LayoutContext, candidate: LayoutCandidate
    ) -> None:
        """Apply the candidate and verify QGIS kept the full extent and scale."""
        item = session.map_item
        place(item, candidate.map_rect)
        item.setExtent(QgsRectangle(*candidate.extent))
        item.setScale(candidate.scale)
        item.setFrameEnabled(True)
        item.setFrameStrokeWidth(QgsLayoutMeasurement(FRAME_STROKE_MM))
        item.setBackgroundColor(QColor("#ffffff"))
        checks = (
            check_rendered_extent(rectangle_bounds(item.extent()), context.bounds),
            check_rendered_scale(item.scale(), candidate.scale),
        )
        session.built.record_checks(checks)
        for check in checks:
            if check.failed:
                raise LayoutValidationError(check.details[0])
        session.built.place(self.name, candidate.map_rect, "page")
        session.built.record(self.name)
