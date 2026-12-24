# SPDX-License-Identifier: GPL-3.0-only
"""Credit a facility only for area outside higher priority facilities."""
from qgis.core import QgsGeometry, QgsGeometryParameters, QgsSpatialIndex

from build_helpers import difference_or_self, geometry_parts


def checked_union(parts, *, grid=None):
    if not parts:
        return QgsGeometry()
    if grid is None:
        result = parts[0] if len(parts) == 1 else QgsGeometry.unaryUnion(parts)
    else:
        params = QgsGeometryParameters()
        params.setGridSize(grid)
        result = QgsGeometry.unaryUnion(parts, params)
    if result.lastError() or result.isNull():
        raise ValueError(result.lastError() or "Null SZO union")
    return result


class Coverage:
    """Intersect nearby parts. Index each facility after measuring all its parts."""

    def __init__(self):
        self.parts = []
        self.index = QgsSpatialIndex()

    def claim(self, geometry):
        shape = geometry.makeValid()
        if shape.lastError() or shape.isNull():
            raise ValueError(shape.lastError() or "Null SZO geometry")
        parts = [part for part in geometry_parts(shape) if part.area() > 0]
        if abs(sum(part.area() for part in parts) - shape.area()) > 1e-5:
            raise ValueError("SZO polygon parts do not cover the feature")
        area = 0.0
        for part in parts:
            candidates = sorted(self.index.intersects(part.boundingBox()))
            nearby = [self.parts[i] for i in candidates
                      if self.parts[i].intersects(part)]
            exclusive = difference_or_self(part, checked_union(nearby))
            if not exclusive.isEmpty():
                area += exclusive.area()
        for part in parts:
            if not self.index.addFeature(len(self.parts), part.boundingBox()):
                raise ValueError("SZO spatial index rejected a part")
            self.parts.append(part)
        return area

    def union(self):
        # Near-coincident edges in a large floating-point union can turn holes
        # into land. Use a micrometre grid for this independent area check.
        # The stored polygons and the priority calculation keep full precision.
        result = checked_union(self.parts, grid=1e-6)
        if self.parts and (result.isEmpty() or not result.isGeosValid()):
            raise ValueError("Invalid SZO union")
        return result
