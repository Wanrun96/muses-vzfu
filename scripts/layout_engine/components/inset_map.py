# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Optional locator inset map on the map frame or in the information panel."""

from __future__ import annotations

from typing import Any, Optional

from qgis.PyQt.QtGui import QColor

from ..context import InsetConfig
from ..models import Rect
from ..rendering.session import RenderSession


class InsetMapComponent:
    name = "inset_map"

    def __init__(self, crs: Any) -> None:
        self._crs = crs

    def build(
        self, session: RenderSession, inset: Optional[InsetConfig], placement: Rect
    ) -> None:
        if inset is None:
            return
        item = session.factory.map(inset.layers, self._crs, placement)
        item.setExtent(inset.extent)
        item.setFrameEnabled(True)
        item.setBackgroundColor(QColor("#ffffff"))
        session.factory.add(item)
        container = session.built.decorations[self.name].container
        session.built.place(self.name, placement, container)
        session.built.record(self.name)
