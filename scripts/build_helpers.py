# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Small geometry and table helpers shared by the Build scripts (build_design, build_vzfu, build_hist).

Importing this module does not start QGIS, read data or write files: the calling script imports ``common``
first, as before. Geometry is in EPSG:5514.
"""
import csv

from qgis.core import Qgis, QgsFeature, QgsGeometry, QgsVectorLayer, QgsWkbTypes


def union_geometries(geometries):
    """Union of the non-empty geometries; an empty geometry when there are none."""
    non_empty = [geometry for geometry in geometries if geometry is not None and not geometry.isEmpty()]
    if not non_empty:
        return QgsGeometry()
    return QgsGeometry.unaryUnion(non_empty)


def difference_or_self(geometry, other):
    """Keep the original when no features were unioned into the exclusion mask.

    QGIS difference with a null mask otherwise returns a null result even for a
    valid source. Explicit overlay errors must still stop processing.
    """
    if geometry.lastError() or other.lastError():
        raise ValueError(geometry.lastError() or other.lastError())
    if geometry.isEmpty() or other.isEmpty():
        return geometry
    result = geometry.difference(other)
    if result.lastError() or result.isNull():
        raise ValueError(result.lastError() or "Null result from difference of non-empty geometries")
    return result


def intersection_area(geometry, other):
    """A missing optional footprint contributes zero, not the QGIS null area of -1."""
    if geometry.lastError() or other.lastError():
        raise ValueError(geometry.lastError() or other.lastError())
    if geometry.isEmpty() or other.isEmpty():
        return 0.0
    result = geometry.intersection(other)
    if result.lastError() or result.isNull():
        raise ValueError(result.lastError() or "Null result from intersection of non-empty geometries")
    return result.area()


def geometry_parts(geometry):
    """Non-empty parts of a geometry; [] for an empty geometry."""
    if geometry.isEmpty():
        return []
    return [part for part in geometry.asGeometryCollection() if not part.isEmpty()]


def boundary_parts(net):
    """Return all exterior surfaces, excluded areas and secondary project parts."""
    if net.isEmpty() or net.area() <= 0 or not net.isGeosValid():
        raise ValueError("Empty or invalid project boundary")
    parts = sorted(geometry_parts(net), key=lambda p: -p.area())
    outer = union_geometries([QgsGeometry.fromPolygonXY([p.asPolygon()[0]]) for p in parts])
    # A separate project island inside a hole is already counted by the
    # exterior. Subtract the entire net geometry to avoid excluding it twice.
    exclusions = layer_geometry(outer.difference(net), Qgis.GeometryType.Polygon)
    if abs(outer.area() - exclusions.area() - net.area()) > 0.01:
        raise ValueError("Inconsistent project boundary areas")
    return outer, geometry_parts(exclusions), parts[1:]


def memory_layer(geometry_type, name, fields):
    """Empty memory layer in EPSG:5514; ``fields`` is a list of (name, type) pairs, e.g. ("kod", "string")."""
    field_spec = "&".join("field=%s:%s" % field for field in fields)
    return QgsVectorLayer("%s?crs=EPSG:5514&%s" % (geometry_type, field_spec), name, "memory")


def _matching_parts(geometry, kind):
    """Descend into mixed, possibly nested GEOS collections."""
    if geometry.isEmpty():
        return
    if geometry.type() == kind:
        yield geometry
    elif QgsWkbTypes.flatType(geometry.wkbType()) == QgsWkbTypes.GeometryCollection:
        for part in geometry.asGeometryCollection():
            yield from _matching_parts(part, kind)


def layer_geometry(geometry, kind):
    """Strip lower-dimensional overlay remnants without discarding polygon area."""
    if geometry.lastError():
        raise ValueError(geometry.lastError())
    if geometry.isEmpty() or geometry.type() == kind:
        return geometry
    result = union_geometries(list(_matching_parts(geometry, kind)))
    if result.lastError():
        raise ValueError(result.lastError())
    if kind == Qgis.GeometryType.Polygon:
        # A boundary-only intersection has no polygon parts. QGIS reports
        # area -1 on the null geometry returned by the empty union.
        area = 0.0 if result.isEmpty() else result.area()
        if abs(area - max(0.0, geometry.area())) > 0.01:
            raise ValueError("Area changed while extracting polygon parts")
    return result


def add_feature(layer, geometry, attributes):
    """Check each write. Overlay contacts of zero target dimension are not features."""
    geometry = layer_geometry(geometry, layer.geometryType())
    if geometry.isEmpty():
        return
    if not QgsWkbTypes.isMultiType(layer.wkbType()) and geometry.isMultipart():
        for part in geometry.asGeometryCollection():
            add_feature(layer, part, attributes)
        return
    if QgsWkbTypes.isMultiType(layer.wkbType()) and not geometry.isMultipart():
        geometry = QgsGeometry(geometry)
        if not geometry.convertToMultiType():
            raise ValueError(f"{layer.name()}: cannot convert single to multipart")
    feature = QgsFeature(layer.fields())
    feature.setGeometry(geometry)
    feature.setAttributes(attributes)
    provider = layer.dataProvider()
    ok, written = provider.addFeatures([feature])
    if not ok or len(written) != 1:
        raise RuntimeError(f"{layer.name()}: failed to write {attributes[:1]}: {provider.errors()}")


def partition_metrics(boundary, features):
    """Coverage of a polygon partition after storage, in square metres."""
    geoms = [f.geometry() for f in features]
    if boundary.isEmpty() or boundary.area() <= 0 or not geoms:
        raise ValueError("Empty partition or boundary")
    if any(g.isEmpty() or g.type() != Qgis.GeometryType.Polygon for g in geoms):
        raise ValueError("Expected non-empty polygons")
    combined = union_geometries(geoms)
    if combined.isEmpty() or combined.lastError():
        raise ValueError("Invalid polygon union: " + combined.lastError())
    uncovered = boundary.difference(combined)
    outside = combined.difference(boundary)
    for result in (uncovered, outside):
        if result.lastError():
            raise ValueError(result.lastError())
    return dict(boundary_m2=boundary.area(), covered_m2=combined.area()-outside.area(),
                missing_m2=uncovered.area(), outside_m2=outside.area(),
                overlap_m2=max(0.0, sum(g.area() for g in geoms)-combined.area()),
                features=len(geoms))


def clipped_polygons(layer, boundary):
    """Yield the in-boundary polygon of each observation, ignoring line and point contacts."""
    from qgis.core import QgsFeatureRequest

    if boundary.isEmpty() or boundary.area() <= 0 or layer.geometryType() != Qgis.GeometryType.Polygon:
        raise ValueError(f"{layer.name()}: expected polygons and a non-empty project")
    request = QgsFeatureRequest().setFilterRect(boundary.boundingBox()).setNoAttributes()
    for feature in layer.getFeatures(request):
        part = layer_geometry(feature.geometry().intersection(boundary), Qgis.GeometryType.Polygon)
        if not part.isEmpty() and part.area() > 0:
            yield part


def source_coverage(layer, boundary):
    """Measure the union of observations within a project, ignoring boundary-only contacts."""
    pieces = list(clipped_polygons(layer, boundary))
    combined = union_geometries(pieces)
    if combined.lastError() or (pieces and combined.isEmpty()):
        raise ValueError(f"{layer.name()}: failed to measure coverage")
    area = combined.area() if pieces else 0.0
    return dict(features=len(pieces), covered_ha=area / 1e4,
                uncovered_ha=max(0.0, boundary.area() - area) / 1e4,
                percent=100 * area / boundary.area())


def validate_partition(layer, boundary, report_path, tolerance_m2=1.0):
    """Audit the re-opened GeoPackage, not only the in-memory features."""
    import json
    from pathlib import Path
    result = partition_metrics(boundary, layer.getFeatures())
    passed = all(result[key] <= tolerance_m2 for key in ("missing_m2", "outside_m2", "overlap_m2"))
    result.update(layer=layer.name(), passed=passed, tolerance_m2=tolerance_m2)
    Path(report_path).write_text(json.dumps(result, indent=2), encoding="utf-8")
    if not passed:
        raise RuntimeError(f"{layer.name()}: partition check failed: {result}")
    print("Partition checked", layer.name(), result)
    return result


def write_semicolon_csv(path, header, rows):
    """Write a table with ';' delimiter in UTF-8 with BOM, so that it opens directly in Excel."""
    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(header)
        writer.writerows(rows)
