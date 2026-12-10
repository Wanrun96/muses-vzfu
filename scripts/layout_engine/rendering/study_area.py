# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Study-area (``obvod``) boundary measurements (duck-typed, no PyQGIS import)."""

from __future__ import annotations

from typing import Any, Tuple

from ..exceptions import LayoutValidationError
from ..models import Bounds


def rectangle_bounds(rectangle: Any) -> Bounds:
    """``(xmin, ymin, xmax, ymax)`` of a QgsRectangle-like object."""
    return (
        rectangle.xMinimum(),
        rectangle.yMinimum(),
        rectangle.xMaximum(),
        rectangle.yMaximum(),
    )


def measure_study_area(boundary: Any) -> Tuple[Bounds, float]:
    """Bounds and polygon area (m²) of the boundary layer; raise if unusable."""
    if not boundary.isValid() or boundary.featureCount() == 0:
        raise LayoutValidationError(
            "the study-area boundary layer 'obvod' is unavailable or empty"
        )
    area = sum(
        feature.geometry().area()
        for feature in boundary.getFeatures()
        if not feature.geometry().isEmpty()
    )
    extent = boundary.extent()
    if extent is None or extent.isEmpty():
        raise LayoutValidationError("the requested map extent is empty")
    return rectangle_bounds(extent), area
