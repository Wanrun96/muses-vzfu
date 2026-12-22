# SPDX-License-Identifier: GPL-3.0-only
"""Screening proposal for windbreaks on exposed arable land in S-JTSK."""
from dataclasses import dataclass
import math


STATUS = "navrhovaný vetrolam"
EROSION = {1: "bez erózie", 2: "stredná erózia", 3: "silná erózia", 4: "extrémna erózia"}


@dataclass(frozen=True)
class Settings:
    smer_vetra_deg: float
    sirka_m: float = 12
    rozstup_m: float = 400
    min_dlzka_m: float = 150
    min_plocha_ha: float = 2
    min_erozia: int = 2

    def __post_init__(self):
        for key, value in vars(self).items():
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"muses.vetrolamy.{key} – očakáva sa konečné číslo")
        if not 0 <= self.smer_vetra_deg < 360:
            raise ValueError("muses.vetrolamy.smer_vetra_deg – zadaj azimut od 0 do 360° bez 360°")
        if self.min_erozia not in (2, 3, 4):
            raise ValueError("muses.vetrolamy.min_erozia – povolené hodnoty sú 2, 3 a 4")
        if not 0 < self.sirka_m < self.rozstup_m or self.min_dlzka_m <= 0 or self.min_plocha_ha < 0:
            raise ValueError("muses.vetrolamy – vyžaduje sa 0 < sirka_m < rozstup_m, min_dlzka_m > 0 a min_plocha_ha ≥ 0")

    def grid_bearing(self, true_north):
        # Meteorological direction is measured clockwise from true north.
        return (self.smer_vetra_deg + 90 + true_north) % 180


def settings(value):
    if value is None or value is False:
        return None
    if not isinstance(value, dict) or "smer_vetra_deg" not in value:
        raise ValueError("Doplň muses.vetrolamy.smer_vetra_deg (odkiaľ fúka erózne účinný vietor)")
    return Settings(**value)


def resolve(value, area, crs, raw_dir):
    """Only 'auto' needs WGS84 coordinates and a weather archive."""
    if not isinstance(value, dict):
        return settings(value), None
    params = value.copy()
    months = params.pop("mesiace_vetra", None)
    if params.get("smer_vetra_deg") != "auto":
        return settings(params), None
    from qgis.core import QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsProject
    import wind_rose
    wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
    point = QgsCoordinateTransform(crs, wgs84, QgsProject.instance()).transform(area.centroid().asPoint())
    rose = wind_rose.estimate(raw_dir, point.y(), point.x(), months if months is not None else wind_rose.MONTHS)
    params["smer_vetra_deg"] = rose.direction
    return settings(params), rose


def exposed_land(arable, erosion, options):
    """The input arable geometry already excludes land outside the project."""
    from qgis.core import QgsGeometry
    zones = [f.geometry() for f in erosion.getFeatures()
             if f["Erozia"] in EROSION and f["Erozia"] >= options.min_erozia]
    return arable.intersection(QgsGeometry.unaryUnion(zones)) if zones else QgsGeometry()


def obstacles(area, layer, elements, power, proposed_road):
    """Exclude MÚSES elements and screen nearby infrastructure before siting strips."""
    from qgis.core import QgsFeatureRequest, QgsGeometry
    # The same detailed VM 1 boundary is tested against thousands of OSM features.
    engine = QgsGeometry.createGeometryEngine(area.constGet())
    engine.prepareGeometry()
    excluded = [g for g in elements if not g.isEmpty() and engine.intersects(g.constGet())]
    # Preliminary clearance for mapped corridors. Check actual easements on site.
    for corridor, distance in ((power, 20), (proposed_road, 40)):
        # ZBGIS lines can contain thousands of tiny disconnected raster fragments.
        for g in corridor.asGeometryCollection():
            if engine.distanceWithin(g.constGet(), distance):
                excluded.append(g.buffer(distance, 4))
    bounds = area.boundingBox()
    bounds.grow(50)
    request = QgsFeatureRequest().setFilterRect(bounds)
    roads = {"primary": 50, "secondary": 25, "tertiary": 20}
    for name, distance in (("osm_roads", 6), ("osm_water_l", 10), ("osm_rail", 20),
                           ("osm_power", 20), ("osm_pipeline", 10), ("osm_buildings", 5)):
        for f in layer(name).getFeatures(request):
            radius = roads.get(f["type"], distance) if name == "osm_roads" else distance
            g = f.geometry()
            if not g.isEmpty() and engine.distanceWithin(g.constGet(), radius):
                excluded.append(g.buffer(radius, 4))
    return QgsGeometry.unaryUnion(excluded) if excluded else QgsGeometry()


def strips(area, excluded, options, true_north):
    """Yield matched axes and footprints. Each continuous patch has its own spacing grid."""
    from qgis.core import Qgis, QgsGeometry, QgsPointXY
    if area.isEmpty():
        return
    available = area if excluded.isEmpty() else area.difference(excluded)
    angle = math.radians(options.grid_bearing(true_north))
    dx, dy = math.sin(angle), math.cos(angle)
    half = options.sirka_m / 2
    spacing = options.rozstup_m
    patches = sorted(available.asGeometryCollection(),
                     key=lambda g: (-g.area(), g.boundingBox().xMinimum(), g.boundingBox().yMinimum()))
    for patch in patches:
        if patch.area() < options.min_plocha_ha * 10000 or patch.type() != Qgis.GeometryType.Polygon:
            continue
        # Keep the entire strip inside the patch, including around internal holes.
        inner = patch.buffer(-half, 12)
        if inner.isEmpty():
            continue
        box = patch.boundingBox()
        centre = box.center()
        reach = math.hypot(box.width(), box.height())
        offsets = [(v.x() - centre.x()) * dy - (v.y() - centre.y()) * dx for v in patch.vertices()]
        lo, hi = min(offsets), max(offsets)
        count = max(1, math.floor((hi - lo) / spacing))
        for i in range(count):
            offset = (hi + lo) / 2 + (i - (count - 1) / 2) * spacing
            x, y = centre.x() + dy * offset, centre.y() - dx * offset
            line = QgsGeometry.fromPolylineXY([QgsPointXY(x - dx * reach, y - dy * reach),
                                               QgsPointXY(x + dx * reach, y + dy * reach)])
            for axis in line.intersection(inner).asGeometryCollection():
                if axis.type() != Qgis.GeometryType.Line or axis.length() < options.min_dlzka_m:
                    continue
                belt = axis.buffer(half, 4, Qgis.EndCapStyle.Flat, Qgis.JoinStyle.Miter, 2)
                belt = belt.intersection(patch)
                if not belt.isEmpty() and belt.area() > 0:
                    yield axis, belt
