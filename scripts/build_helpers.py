# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Small geometry and table helpers shared by the Build scripts (build_design, build_vzfu, build_hist).

Importing this module does not start QGIS, read data or write files: the calling script imports ``common``
first, as before. Geometry is in EPSG:5514.
"""
import csv

from qgis.core import QgsFeature, QgsGeometry, QgsVectorLayer


def union_geometries(geometries):
    """Union of the non-empty geometries; an empty geometry when there are none."""
    non_empty = [geometry for geometry in geometries if geometry is not None and not geometry.isEmpty()]
    if not non_empty:
        return QgsGeometry()
    return QgsGeometry.unaryUnion(non_empty)


def geometry_parts(geometry):
    """Non-empty parts of a geometry; [] for an empty geometry."""
    if geometry.isEmpty():
        return []
    return [part for part in geometry.asGeometryCollection() if not part.isEmpty()]


def memory_layer(geometry_type, name, fields):
    """Empty memory layer in EPSG:5514; ``fields`` is a list of (name, type) pairs, e.g. ("kod", "string")."""
    field_spec = "&".join("field=%s:%s" % field for field in fields)
    return QgsVectorLayer("%s?crs=EPSG:5514&%s" % (geometry_type, field_spec), name, "memory")


def add_feature(layer, geometry, attributes):
    """Add one feature to ``layer`` as it is (no conversion of the geometry type)."""
    feature = QgsFeature(layer.fields())
    feature.setGeometry(geometry)
    feature.setAttributes(attributes)
    layer.dataProvider().addFeatures([feature])


def write_semicolon_csv(path, header, rows):
    """Write a table with ';' delimiter in UTF-8 with BOM, so that it opens directly in Excel."""
    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(header)
        writer.writerows(rows)
