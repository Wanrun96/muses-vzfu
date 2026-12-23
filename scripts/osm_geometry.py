# SPDX-License-Identifier: GPL-3.0-only
"""Assemble projected polygons from complete Overpass 'out geom' members."""
from qgis.core import Qgis, QgsGeometry, QgsPointXY

from build_helpers import layer_geometry, union_geometries


def _lines_to_rings(lines):
    if not lines:
        return []
    faces = QgsGeometry.polygonize([QgsGeometry.unaryUnion(lines)])
    if faces.lastError():
        raise ValueError(faces.lastError())
    # Polygonize returns one face for each ring, including nested islands.
    # Assign holes explicitly using the relation roles, independent of winding.
    return [QgsGeometry.fromPolygonXY([face.asPolygon()[0]])
            for face in faces.asGeometryCollection() if not face.isEmpty()]


def osm_area(element, transform):
    """Join split ways. Open paths and orphan inner rings are never filled."""
    def projected(way):
        geom = way.get("geometry")
        if not geom or any(p is None for p in geom):
            return []
        return [transform.transform(QgsPointXY(p["lon"], p["lat"])) for p in geom]

    if element["type"] == "way":
        points = projected(element)
        if len(points) < 4 or points[0] != points[-1]:
            return QgsGeometry()
        return layer_geometry(QgsGeometry.fromPolygonXY([points]).makeValid(), Qgis.GeometryType.Polygon)

    outer, inner = [], []
    for member in element.get("members", []):
        role = member.get("role", "")
        if member.get("type") != "way" or role not in ("outer", "", "inner"):
            continue
        path = projected(member)
        if len(path) >= 2:
            (inner if role == "inner" else outer).append(QgsGeometry.fromPolylineXY(path))
    shells = _lines_to_rings(outer)
    holes = _lines_to_rings(inner)
    parts = []
    for shell in shells:
        enclosed = [h for h in holes if shell.boundingBox().contains(h.boundingBox()) and shell.contains(h)]
        if enclosed:
            shell = shell.difference(union_geometries(enclosed))
            if shell.lastError():
                raise ValueError(shell.lastError())
        parts.append(shell)
    return layer_geometry(union_geometries(parts), Qgis.GeometryType.Polygon)
