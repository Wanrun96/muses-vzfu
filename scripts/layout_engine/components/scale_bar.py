# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Graphic scale bar with its numeric ``M 1 : n`` label.

The bar's segment length follows the frame width and the measured width of
its tick labels (``scale_bar_spec``); its white background is sized to the
bar QGIS actually draws, so the last distance label never sticks out over
the map.
"""

from __future__ import annotations

from typing import Any, Tuple

from qgis.core import QgsLayoutItemScaleBar, QgsLayoutPoint, QgsUnitTypes

from ..geometry.placement import ScaleBarPlacement, scale_bar_background_size
from ..rendering.factory import SCALE_BACKGROUND
from ..rendering.session import RenderSession
from ..templates.blocks import TextBlock
from ..text import scale_label

BAR_HEIGHT_MM = 2
LABEL_FONT_SIZE = 9


class ScaleBarComponent:
    name = "scale_bar"

    @staticmethod
    def _bar(session: RenderSession, segment: float, segments: int) -> Any:
        bar = QgsLayoutItemScaleBar(session.layout)
        bar.setStyle("Single Box")
        bar.setLinkedMap(session.map_item)
        bar.setUnits(QgsUnitTypes.DistanceMeters)
        bar.setUnitLabel("m")
        bar.setUnitsPerSegment(segment)
        bar.setNumberOfSegments(segments)
        bar.setNumberOfSegmentsLeft(0)
        bar.setHeight(BAR_HEIGHT_MM)
        return bar

    def label_size_pt(self, session: RenderSession) -> float:
        """Font size (pt) QGIS uses for the tick labels of a new scale bar."""
        return float(self._bar(session, 1000.0, 1).textFormat().size())

    def background_size(
        self, session: RenderSession, segment: float, segments: int
    ) -> Tuple[float, float]:
        """Size of the block (background) for the bar QGIS will draw."""
        probe = self._bar(session, segment, segments)
        session.layout.addLayoutItem(probe)
        size = probe.sizeWithUnits()
        session.layout.removeLayoutItem(probe)
        return scale_bar_background_size(size.width(), size.height())

    def build(
        self,
        session: RenderSession,
        placement: ScaleBarPlacement,
        scale: int,
        segment: float,
        segments: int,
    ) -> None:
        session.factory.rectangle(placement.background, SCALE_BACKGROUND)
        bar = self._bar(session, segment, segments)
        bar.attemptMove(QgsLayoutPoint(*placement.bar_origin))
        session.factory.add(bar)
        session.factory.label(
            TextBlock(scale_label(scale), placement.label, LABEL_FONT_SIZE, bold=True)
        )
        container = session.built.decorations[self.name].container
        session.built.place(self.name, placement.background, container)
        session.built.record(self.name)
