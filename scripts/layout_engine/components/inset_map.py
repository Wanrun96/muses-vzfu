# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Optional locator inset map inside the main map frame."""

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
        session.built.place(self.name, placement, "map")
        session.built.record(self.name)
