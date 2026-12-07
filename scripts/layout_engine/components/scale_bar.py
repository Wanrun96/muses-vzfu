# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Graphic scale bar with its numeric ``M 1 : n`` label."""

from __future__ import annotations

from qgis.core import QgsLayoutItemScaleBar, QgsLayoutPoint, QgsUnitTypes

from ..geometry.placement import ScaleBarPlacement
from ..geometry.scale import scale_bar_segment
from ..rendering.factory import SCALE_BACKGROUND
from ..rendering.session import RenderSession
from ..templates.blocks import TextBlock
from ..text import scale_label

SEGMENTS = 4
BAR_HEIGHT_MM = 2
LABEL_FONT_SIZE = 9


class ScaleBarComponent:
    name = "scale_bar"

    def build(
        self, session: RenderSession, placement: ScaleBarPlacement, scale: int
    ) -> None:
        session.factory.rectangle(placement.background, SCALE_BACKGROUND)
        bar = QgsLayoutItemScaleBar(session.layout)
        bar.setStyle("Single Box")
        bar.setLinkedMap(session.map_item)
        bar.setUnits(QgsUnitTypes.DistanceMeters)
        bar.setUnitLabel("m")
        bar.setUnitsPerSegment(scale_bar_segment(scale))
        bar.setNumberOfSegments(SEGMENTS)
        bar.setNumberOfSegmentsLeft(0)
        bar.setHeight(BAR_HEIGHT_MM)
        bar.attemptMove(QgsLayoutPoint(*placement.bar_origin))
        session.factory.add(bar)
        session.factory.label(
            TextBlock(scale_label(scale), placement.label, LABEL_FONT_SIZE, bold=True)
        )
        session.built.record(self.name)
