# SPDX-License-Identifier: GPL-3.0-only
"""Read explicit, sourced historical interpretations, never modern land-use polygons."""
from pathlib import Path

TYPES = ("les", "lúky a pasienky", "orná pôda", "vodné toky",
         "zastavané plochy (domy, dvory)", "nerozpoznané")


def reviewed_areas(data_dir, boundary):
    """Read an optional project-local file. A bad edit must stop publication."""
    from qgis.core import QgsVectorLayer, Qgis
    from build_helpers import union_geometries, layer_geometry

    path = Path(data_dir) / "hist_overene.gpkg"
    if not path.exists():
        return {}, []
    layer = QgsVectorLayer(str(path) + "|layername=hist_overene", "hist_overene", "ogr")
    if (not layer.isValid() or layer.crs().authid() != "EPSG:5514" or
            layer.geometryType() != Qgis.GeometryType.Polygon or
            not {"kat", "zdroj"}.issubset(layer.fields().names())):
        raise ValueError(f"{path}: očakáva sa polygonová vrstva hist_overene v EPSG:5514 s poľami kat, zdroj.")
    groups, trace = {}, []
    for feature in layer.getFeatures():
        category, source = feature["kat"], feature["zdroj"]
        geometry = feature.geometry()
        if (category not in TYPES or not isinstance(source, str) or not source.strip() or
                geometry.isEmpty() or not geometry.isGeosValid() or geometry.area() <= 0):
            raise ValueError(f"hist_overene: skontrolujte kategóriu, zdroj a geometriu prvku {feature.id()}.")
        clipped = layer_geometry(geometry.intersection(boundary), Qgis.GeometryType.Polygon)
        if clipped.isEmpty() or clipped.area() <= 0:
            raise ValueError(f"hist_overene: prvok {feature.id()} leží mimo obvodu.")
        groups.setdefault(category, []).append(clipped)
        trace.append(dict(fid=feature.id(), category=category, source=source.strip(), area_m2=clipped.area()))
    if groups:
        combined = union_geometries([g for group in groups.values() for g in group])
        if (combined.isEmpty() or combined.lastError() or
                sum(item["area_m2"] for item in trace) - combined.area() > 0.0001):
            raise ValueError("hist_overene: odstráňte prekryvy medzi ručne určenými plochami.")
    return {category: union_geometries(features) for category, features in groups.items()}, trace
