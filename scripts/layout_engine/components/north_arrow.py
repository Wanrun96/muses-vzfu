# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""North arrow linked to the main map (grid north)."""

from __future__ import annotations

from qgis.core import QgsLayoutItemPicture

from ..models import Rect
from ..rendering.factory import place
from ..rendering.session import RenderSession


class NorthArrowComponent:
    name = "north_arrow"

    def __init__(self, svg_path: str) -> None:
        self._svg_path = svg_path

    def build(self, session: RenderSession, placement: Rect) -> None:
        arrow = QgsLayoutItemPicture(session.layout)
        arrow.setPicturePath(self._svg_path)
        place(arrow, placement)
        arrow.setLinkedMap(session.map_item)
        arrow.setNorthMode(QgsLayoutItemPicture.GridNorth)
        session.factory.add(arrow)
        container = session.built.decorations[self.name].container
        session.built.place(self.name, placement, container)
        session.built.record(self.name)
