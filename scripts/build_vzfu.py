# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Derived layers and tables for VZFU (Všeobecné zásady funkčného usporiadania územia).

Pipeline step ``vzfu`` of ``run.py``; runs as a script in its own process, one territory per process.
Stages run in a fixed order (see ``main``); later stages read layers saved by earlier ones.

Units and CRS: all geometry is EPSG:5514 (S-JTSK / Krovak East North), lengths in metres,
areas in m² unless a name ends with ``_ha``. Raster NoData: -9999 (elevation), 255 (aspect classes).

Outputs (names are a contract with maps_vzfu.py / maps_all.py):
  GeoPackage: bpej_obvod, nepolnohosp, kanaly, cesty_sucasne, mosty_priepusty, ochranne_pasma, el_vedenie_obvod,
              cesty_navrh, vyhybne, hony, vetrolamy_delenie, szo
  tables:     A_UM5a_TPK_vymery.csv, A_UM7_dlzky_ciest.csv, C_UM1_cesty_navrh.csv, VZFU_hony.csv,
              VZFU_bilancia_SZO.csv, VZFU_bilancia_druhov.csv
  rasters:    dmr_bpv_10m.tif, dmr_bpv_10m_clip.tif, expozicia_10m_clip.tif
"""
import math
import os
import time
from dataclasses import dataclass, field

T0 = time.time()

import numpy as np
from osgeo import gdal

# common initialises QGIS and the processing framework; it must be imported before qgis.core / processing.
from common import GPKG, RAST, TAB, ZBGIS_GPKG, bpv_offset, cfg, gpkg_layer, save
from raster_io import clip_to_boundary
from build_helpers import add_feature, geometry_parts, memory_layer, union_geometries, write_semicolon_csv
from build_helpers import difference_or_self, intersection_area
from szo_balance import Coverage
from site_cfg import WITHOUT_VUPOP
import windbreaks

import processing
from qgis.core import Qgis, QgsGeometry, QgsPointXY, QgsSpatialIndex, QgsVectorLayer


def vzfu_setting(key, default=None):
    """Value of ``vzfu.<key>`` from sites/<site>.yaml."""
    return cfg("vzfu." + key, default)


# ------------------------------------------------------------ settings (sites/*.yaml, section vzfu)
HON_MAX = vzfu_setting("hon_max_ha", 60) * 1e4      # m²; largest hon, bigger ones are split by a new VPC
HON_MIN = vzfu_setting("hon_min_ha", 8) * 1e4       # m²; remnants below are joined to a neighbour
TTP_SVAH = vzfu_setting("ttp_podiel_svahy_12", 0.5)  # arable hon -> TTP when this share lies on slopes > 12°
TTP_ZOSUV = vzfu_setting("ttp_podiel_zosuvy", 0.3)   # ... or this share on landslides (OP 4)

# road categories (OSM highway=*) -> names used in the maps and tables (vzfu.cesty, e.g. primary: "cesta I/49")
ROAD_CATEGORY_NAMES = vzfu_setting("cesty") or {
    "primary": "cesty I. triedy", "secondary": "cesty II. triedy", "tertiary": "cesty III. triedy",
    "residential": "miestna komunikácia", "track": "poľná a lesná cesta", "service": "obslužná cesta"}
ROAD_SURFACE = {
    "primary": "spevnená (asfalt)", "secondary": "spevnená (asfalt)", "tertiary": "spevnená (asfalt)",
    "residential": "spevnená (asfalt)", "track": "nespevnená (zemná, štrková)", "service": "spevnená",
    "unclassified": "spevnená (asfalt)"}

# ------------------------------------------------------------ fixed parameters of the current implementation
EMPTY = QgsGeometry()

# technical protection zones, metres from the axis / outer conductor
ROAD_ZONE_I_M, ROAD_ZONE_II_M, ROAD_ZONE_III_M = 50, 25, 20
VN_ZONE_M = 11                 # VN line: 10 m from the outer conductor
VVN_EXCLUSION_M = 40           # VN zone is not drawn around a VVN line
VVN_ZONE_M = 20                # VVN 110 kV: 15 m from the outer conductor, ~20 m from the axis
RIPARIAN_MAIN_M = 10           # pobrežné pozemky of a vodohospodársky významný tok
RIPARIAN_SMALL_M = 5           # pobrežné pozemky of small streams

# road proposal (STN 73 6109 categories; widths in metres)
ROAD_LAND_WIDTH = {"HPC": 8.0, "VPC": 7.0, "prístupová": 5.0}   # pozemok cesty = koruna + krajnice, priekopy
EXISTING_ROAD_CATEGORY = {"primary": "C 11,5/80", "secondary": "C 9,5/70", "tertiary": "C 7,5/60",
                          "residential": "MO", "service": "-"}
EXISTING_ROAD_WIDTH = {"primary": 11.5, "secondary": 9.5, "tertiary": 7.5, "residential": 6.0, "service": 3.5}
MIN_ROAD_PART_M = 20
INACTIVE_ROAD_KINDS = ("zrušená", "lesná")     # not part of the designed network
NEW_STRIP_ROAD = "navrhovaná – nová (pri protieróznom páse)"

# hony
MIN_HON_PART_M2 = 5000
CONTOUR_BARRIER_M = 6
ROW_STEP_M = 500                # hony are numbered in 500 m rows from north to south, then west to east

# public facilities (SZO, balance 6.2), groups by decreasing priority
SZO_PRIORITY = ["verejné", "spoločné – komunikačné", "spoločné – vodohospodárske", "spoločné – ekologické",
                "spoločné – protierózne", "spoločné – krajinotvorné"]

# current VM1 class -> hon function
HON_FUNCTION_BY_VM1 = {1: "orná pôda", 2: "TTP", 3: "sady a záhrady", 18: "ostatné"}


# ------------------------------------------------------------ helpers
def log_progress(message):
    """Print the elapsed time since the start of the script and a message."""
    print("[%5.0f s] %s" % (time.time() - T0, message), flush=True)


def vm1_union(*codes):
    """Union of the vm1_raw polygons with the given VM1 class codes."""
    return union_geometries([f.geometry() for f in gpkg_layer("vm1_raw").getFeatures() if f["kod"] in codes])


def zbgis_union(layer_name):
    """Union of all geometries of a layer in the ZBGIS GeoPackage."""
    layer = QgsVectorLayer(ZBGIS_GPKG + "|layername=" + layer_name, layer_name, "ogr")
    return union_geometries([f.geometry() for f in layer.getFeatures()])


def read_raster_array(path):
    """First band of a raster as a numpy array."""
    dataset = gdal.Open(path)
    return dataset.GetRasterBand(1).ReadAsArray()


def extend_line_ends(geometry, distance=150):
    """Extend both ends of every line part by ``distance`` m along its first-to-last vertex direction."""
    extended = []
    for part in geometry_parts(geometry):
        vertices = part.asPolyline()
        if len(vertices) < 2:
            continue
        start, end = vertices[0], vertices[-1]
        length = math.hypot(end.x() - start.x(), end.y() - start.y()) or 1
        ux, uy = (end.x() - start.x()) / length, (end.y() - start.y()) / length
        new_start = QgsPointXY(start.x() - ux * distance, start.y() - uy * distance)
        new_end = QgsPointXY(end.x() + ux * distance, end.y() + uy * distance)
        extended.append(QgsGeometry.fromPolylineXY([new_start] + vertices[1:-1] + [new_end]))
    return union_geometries(extended)


def principal_axis_azimuth_deg(geometry):
    """Azimuth (0–180°, clockwise from north) of the principal axis of the geometry's vertices.

    Vertex-based PCA: sensitive to vertex density along the boundary, not area-weighted.
    """
    points = list(geometry.vertices())
    xs = [p.x() for p in points]
    ys = [p.y() for p in points]
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return (90 - math.degrees(0.5 * math.atan2(2 * sxy, sxx - syy))) % 180


def north_to_south_key(polygon):
    """Sort key: 500 m rows from north to south, west to east within a row."""
    point = polygon.centroid().asPoint()
    return (-round(point.y() / ROW_STEP_M), point.x())


def water_erosion_class(bpej):
    """Water erosion hazard class 0–4 from the BPEJ code (5th digit = slope / exposure); HPJ 00 -> 4."""
    if bpej[2:4] == "00":
        return 4
    return {"0": 0, "1": 0, "2": 1, "3": 1, "4": 2, "5": 2, "6": 3, "7": 3}.get(bpej[4], 4)


def dominant_value_by_area(geometry, index, features, field_name):
    """Value of ``field_name`` covering the largest part of ``geometry``; None when nothing intersects."""
    areas = {}
    for fid in index.intersects(geometry.boundingBox()):
        feature = features[fid]
        area = feature.geometry().intersection(geometry).area()
        if area > 0:
            areas[feature[field_name]] = areas.get(feature[field_name], 0) + area
    return max(areas, key=areas.get) if areas else None


# ------------------------------------------------------------ data passed between stages
@dataclass
class WaterFeatures:
    """Streams and water polygons in and around the obvod."""
    main_stream_name: str                # VVT_N: names of vodohospodársky významné toky, for texts
    main_stream_lines: QgsGeometry       # OSM lines of the VVT
    water_polygons: QgsGeometry          # VM1 classes 9, 10
    main_stream: QgsGeometry             # water polygons along the VVT
    other_water: QgsGeometry             # all other water polygons


@dataclass
class RoadNetwork:
    """Proposed road network (layer cesty_navrh) and the state of its design."""
    layer: QgsVectorLayer                # memory layer, EPSG:5514
    public_zone: QgsGeometry             # public roads buffered by 30 m (access check)
    belt_land: QgsGeometry               # exact MÚSES windbreak footprints
    kept: list = field(default_factory=list)          # (kat, stav, part) in insertion order
    removed_ids: set = field(default_factory=set)     # pruned new VPC (feature ids in ``layer``)


@dataclass
class HonBarriers:
    """Fixed hon boundaries that do not depend on the road design."""
    fixed: QgsGeometry                   # all fixed barriers
    muses: QgsGeometry                   # MÚSES elements and OP 1, 2, 3, 6
    forest_and_built: QgsGeometry        # VM1 5, 6, 11, 12


# ------------------------------------------------------------ stage 1: DMR in Bpv (aspect classes: prep2.py)
def write_bpv_raster(source_path, target_path, offset):
    """Copy a DMR converting ETRS89 ellipsoidal heights to Bpv; NoData -> -9999."""
    source = gdal.Open(source_path)
    band = source.GetRasterBand(1)
    heights = band.ReadAsArray().astype("float32")
    nodata = band.GetNoDataValue()
    bpv_heights = np.where(heights == nodata, -9999, heights - offset).astype("float32")
    target = gdal.GetDriverByName("GTiff").Create(target_path, source.RasterXSize, source.RasterYSize, 1, gdal.GDT_Float32)
    target.SetGeoTransform(source.GetGeoTransform())
    target.SetProjection(source.GetProjection())
    target.GetRasterBand(1).SetNoDataValue(-9999)
    target.GetRasterBand(1).WriteArray(bpv_heights)
    target = None   # closes and flushes the file before it is clipped


def prepare_bpv_rasters():
    """dmr_bpv_10m.tif and obvod clips of it and of the aspect classes; prints their statistics."""
    offset = bpv_offset()     # ETRS89 ellipsoidal -> Bpv (sites/*.yaml or step 'bpv')
    bpv_path = os.path.join(RAST, "dmr_bpv_10m.tif")
    aspect_path = os.path.join(RAST, "expozicia_10m.tif")
    write_bpv_raster(os.path.join(RAST, "dmr_10m.tif"), bpv_path, offset)
    cells = [clip_to_boundary(path, path.replace(".tif", "_clip.tif"), GPKG)
             for path in (bpv_path, aspect_path)]
    if cells[0] != cells[1]:
        raise ValueError("The height and aspect masks differ")
    heights = read_raster_array(bpv_path.replace(".tif", "_clip.tif"))
    heights = heights[heights > -9000]
    if heights.size == 0:
        raise RuntimeError("DMR clipped by obvod is empty (%s) - check the obvod geometry and the DMR extent" % bpv_path)
    print("Bpv min/p2/median/p98/max", [round(float(x), 2) for x in (
        heights.min(), np.percentile(heights, 2), np.median(heights), np.percentile(heights, 98), heights.max())])
    aspect = read_raster_array(aspect_path.replace(".tif", "_clip.tif"))
    aspect = aspect[aspect != 255]
    print("aspect share rovina %", round(100 * (aspect == 0).mean(), 1))


# ------------------------------------------------------------ stage 2: soils – TPK, protected soils
def build_soil_layers(obvod):
    """bpej_obvod, nepolnohosp and A_UM5a_TPK_vymery.csv.

    Protected soil (zákon 220/2004 v znení 82/2025): BPEJ quality groups 1–4 (attribute Skupina, VÚPOP –
    verify against NV SR 58/2013); a missing group counts as unprotected.
    """
    clipped = processing.run("native:clip", {"INPUT": gpkg_layer("bpej"), "OVERLAY": gpkg_layer("obvod"),
                                             "OUTPUT": "memory:"})["OUTPUT"]
    soils = memory_layer("MultiPolygon", "bpej_obvod", [("BPEJ", "string"), ("TPK", "string"), ("Skupina", "int"),
                                                        ("chranena", "int"), ("vymera_ha", "double")])
    for f in clipped.getFeatures():
        protected = int((f["Skupina"] or 99) <= 4)
        add_feature(soils, f.geometry(), [f["BPEJ"], f["TPK"], f["Skupina"], protected, f.geometry().area() / 1e4])
    save(soils, "bpej_obvod")

    agricultural = union_geometries([f.geometry() for f in soils.getFeatures()])
    non_agricultural = difference_or_self(obvod, agricultural)
    non_agricultural_layer = memory_layer("MultiPolygon", "nepolnohosp", [("vymera_ha", "double")])
    add_feature(non_agricultural_layer, non_agricultural, [non_agricultural.area() / 1e4])
    save(non_agricultural_layer, "nepolnohosp")

    tpk_ha = {}
    for f in soils.getFeatures():
        tpk_ha[f["TPK"]] = tpk_ha.get(f["TPK"], 0) + f["vymera_ha"]
    obvod_ha = obvod.area() / 1e4
    header = ["TPK", "výmera (ha)", "podiel z obvodu (%)"]
    rows = []
    for tpk, area_ha in sorted(tpk_ha.items()):
        rows.append([tpk, round(area_ha, 2), round(100 * area_ha / obvod_ha, 1)])
    non_agricultural_ha = round(non_agricultural.area() / 1e4, 2)
    non_agricultural_share = round(100 * non_agricultural.area() / obvod.area(), 1)
    rows.append(["nepoľnohospodárske plochy", non_agricultural_ha, non_agricultural_share])
    write_semicolon_csv(os.path.join(TAB, "A_UM5a_TPK_vymery.csv"), header, rows)
    protected_ha = sum(f["vymera_ha"] for f in soils.getFeatures() if f["chranena"])
    print("TPK", {k: round(v, 1) for k, v in tpk_ha.items()}, "nonagri", round(non_agricultural.area() / 1e4, 1),
          "chranena ha", round(protected_ha, 1))


# ------------------------------------------------------------ stage 3: water – streams, canals
def join_names(names):
    """'A', 'A a B', 'A, B a C'."""
    if len(names) < 3:
        return " a ".join(names)
    return ", ".join(names[:-1]) + " a " + names[-1]


def text_field(*labels):
    """Keep long lists of stream names. Qt measures field length in UTF-16 units."""
    width = max([255] + [len(label.encode("utf-16-le")) // 2 for label in labels])
    return f"string({width})"


def build_water_layers(obvod):
    """Layer kanaly; returns the water geometries used by later stages.

    Vodohospodársky významné toky (vzfu.vvt_toky) and named small streams (vzfu.drobne_toky); without
    settings: OSM rivers / other named streams and canals within 20 m of the obvod. OSM tags are not an
    official classification – the names are provisional until set in the site file.
    """
    osm_water = gpkg_layer("osm_water_l")
    vicinity = obvod.buffer(20, 2)
    nearby = [f for f in osm_water.getFeatures() if f.geometry().intersects(vicinity)]
    main_names = vzfu_setting("vvt_toky") or sorted(set(
        f["name"] for f in nearby if f["name"] and f["type"] == "river"))
    small_names = vzfu_setting("drobne_toky") or sorted(set(
        f["name"] for f in nearby if f["name"] and f["name"] not in main_names and f["type"] in ("stream", "canal")))
    main_label = ", ".join(main_names) or "vodohospodársky významný tok"
    small_label = vzfu_setting("drobne_toky_nazov") or join_names(small_names)

    main_lines = union_geometries([f.geometry() for f in osm_water.getFeatures() if f["name"] in main_names])
    small_lines = union_geometries([f.geometry() for f in osm_water.getFeatures() if f["name"] in small_names])
    water_polygons = vm1_union(9, 10)

    main_parts, other_parts = [], []
    for part in geometry_parts(water_polygons):
        if not main_lines.isEmpty() and part.distance(main_lines) < 15:
            main_parts.append(part)
        else:
            other_parts.append(part)
    main_stream = union_geometries(main_parts)
    other_water = union_geometries(other_parts)
    small_streams = union_geometries([p for p in geometry_parts(other_water)
                                      if not small_lines.isEmpty() and p.distance(small_lines) < 10])
    remaining_water = other_water.difference(small_streams) if not small_streams.isEmpty() else other_water

    canals = memory_layer("MultiPolygon", "kanaly", [
        ("nazov", text_field(main_label, small_label)), ("typ", "string"),
        ("spravca", "string"), ("vymera_ha", "double")])
    if not main_stream.isEmpty():
        geometry = main_stream.intersection(obvod)
        add_feature(canals, geometry, [main_label, "vodohospodársky významný tok",
                                       vzfu_setting("vvt_spravca", "SVP, š. p. (overiť správcu)"), geometry.area() / 1e4])
    if not small_streams.isEmpty():
        geometry = small_streams.intersection(obvod)
        add_feature(canals, geometry, [small_label, "drobný vodný tok",
                                       vzfu_setting("drobne_spravca", "SVP, š. p. (overiť správcu)"), geometry.area() / 1e4])
    geometry = remaining_water.intersection(obvod)
    add_feature(canals, geometry, ["", "ostatné drobné toky, rigoly a vodné plochy", "SVP, š. p. / vlastník",
                                   geometry.area() / 1e4])
    save(canals, "kanaly")
    return WaterFeatures(main_label, main_lines, water_polygons, main_stream, other_water)


# ------------------------------------------------------------ stage 4: roads – present state
def build_current_roads(obvod):
    """Layer cesty_sucasne (OSM roads merged per category) and A_UM7_dlzky_ciest.csv."""
    roads = [f for f in gpkg_layer("osm_roads").getFeatures() if f.geometry().intersects(obvod)]
    current = memory_layer("MultiLineString", "cesty_sucasne", [("typ", "string"), ("kat", "string"),
                                                                ("povrch", "string"), ("dlzka_m", "double")])
    for road_type in ROAD_CATEGORY_NAMES:
        geometry = union_geometries([f.geometry() for f in roads if f["type"] == road_type]).intersection(obvod)
        if geometry.isEmpty():
            continue
        geometry = geometry.mergeLines()
        for part in geometry_parts(geometry):
            if part.length() > 5:
                add_feature(current, part, [road_type, ROAD_CATEGORY_NAMES[road_type], ROAD_SURFACE[road_type],
                                            part.length()])
    save(current, "cesty_sucasne")

    length_by_category = {}
    for f in current.getFeatures():
        length_by_category[f["kat"]] = length_by_category.get(f["kat"], 0) + f["dlzka_m"]
    header = ["kategória", "povrch (odhad)", "dĺžka v obvode (km)"]
    rows = []
    for road_type, name in ROAD_CATEGORY_NAMES.items():
        length_km = round(length_by_category.get(name, 0) / 1000, 2)
        rows.append([name, ROAD_SURFACE.get(road_type, ""), length_km])
    write_semicolon_csv(os.path.join(TAB, "A_UM7_dlzky_ciest.csv"), header, rows)
    print("roads km", {k: round(v / 1000, 2) for k, v in length_by_category.items()})
    return current


def build_road_water_crossings(obvod, current_roads, water):
    """Layer mosty_priepusty: road × water crossings, at most one per 25 m; bridge within 20 m of the VVT."""
    osm_water = union_geometries([f.geometry() for f in gpkg_layer("osm_water_l").getFeatures()
                                  if f.geometry().intersects(obvod)])
    any_water = water.water_polygons.combine(osm_water.buffer(2, 2))
    all_roads = union_geometries([f.geometry() for f in current_roads.getFeatures()])
    crossings = memory_layer("Point", "mosty_priepusty", [("typ", "string")])
    points = []
    for part in geometry_parts(all_roads.intersection(any_water)):
        centre = part.centroid()
        if any(centre.distance(q) < 25 for q in points):
            continue
        points.append(centre)
        is_bridge = not water.main_stream_lines.isEmpty() and centre.distance(water.main_stream_lines) < 20
        add_feature(crossings, centre, ["most" if is_bridge else "priepust"])
    save(crossings, "mosty_priepusty")
    print("crossings", crossings.featureCount())


# ------------------------------------------------------------ stage 5: technical protection zones
def public_road_classes(current_roads):
    """Union of the current roads of classes I, II and III (OSM primary / secondary / tertiary)."""
    return {road_type: union_geometries([f.geometry() for f in current_roads.getFeatures() if f["typ"] == road_type])
            for road_type in ("primary", "secondary", "tertiary")}


def is_vvn_line(feature, osm_ids):
    """VVN 110 kV: one of the OSM ways in vzfu.vvn_osm_id, otherwise an OSM line with voltage 110000."""
    if osm_ids:
        return str(feature["osm_id"]) in osm_ids
    return "110000" in (feature["type"] or "")


def buffer_or_empty(geometry, distance, segments):
    return geometry.buffer(distance, segments) if not geometry.isEmpty() else EMPTY


def build_protection_zones(obvod, road_classes, water):
    """Layers ochranne_pasma and el_vedenie_obvod."""
    vn_lines = zbgis_union("el_vedenie").intersection(obvod.buffer(50, 2))
    # Buffer the many disconnected ZBGIS fragments individually before dissolving them.
    def power_buffer(distance):
        return union_geometries([part.buffer(distance, 2) for part in geometry_parts(vn_lines)])

    vvn_ids = [str(x) for x in (vzfu_setting("vvn_osm_id") or [])]
    vvn_lines = union_geometries([f.geometry() for f in gpkg_layer("osm_power").getFeatures()
                                  if is_vvn_line(f, vvn_ids)]).intersection(obvod.buffer(50, 2))
    print("VVN 110 kV in obvod m", round(vvn_lines.intersection(obvod).length()) if not vvn_lines.isEmpty() else 0)

    road_i_name = ROAD_CATEGORY_NAMES.get("primary", "cesty I. triedy")
    if road_i_name.startswith("cesta "):          # "cesta I/49" -> "ochranné pásmo cesty I/49"
        road_i_name = road_i_name.replace("cesta ", "cesty ", 1)
    main_stream = water.main_stream
    other_water = water.other_water
    vn_zone = EMPTY
    if not vn_lines.isEmpty():
        vn_zone = difference_or_self(power_buffer(VN_ZONE_M), buffer_or_empty(vvn_lines, VVN_EXCLUSION_M, 2))
    main_riparian = main_stream.buffer(RIPARIAN_MAIN_M, 4).difference(main_stream) if not main_stream.isEmpty() else EMPTY
    small_riparian = EMPTY
    if not other_water.isEmpty():
        small_riparian = difference_or_self(other_water.buffer(RIPARIAN_SMALL_M, 4).difference(other_water),
                                            buffer_or_empty(main_stream, RIPARIAN_MAIN_M, 4))
    zones = [
        ("ochranné pásmo %s mimo zastavaného územia (50 m od osi)" % road_i_name,
         buffer_or_empty(road_classes["primary"], ROAD_ZONE_I_M, 4)),
        ("ochranné pásmo ciest II. triedy mimo zastavaného územia (25 m od osi)",
         buffer_or_empty(road_classes["secondary"], ROAD_ZONE_II_M, 4)),
        ("ochranné pásmo ciest III. triedy mimo zastavaného územia (20 m od osi)",
         buffer_or_empty(road_classes["tertiary"], ROAD_ZONE_III_M, 4)),
        ("ochranné pásmo vonkajšieho vedenia VN (10 m od krajného vodiča)", vn_zone),
        ("ochranné pásmo vedenia VVN 110 kV (15 m od krajného vodiča, cca 20 m od osi)",
         buffer_or_empty(vvn_lines, VVN_ZONE_M, 2)),
        ("pobrežné pozemky vodohospodársky významného toku %s (10 m)" % water.main_stream_name, main_riparian),
        ("pobrežné pozemky drobných vodných tokov (5 m)", small_riparian),
    ]
    zones_layer = memory_layer("MultiPolygon", "ochranne_pasma", [
        ("kat", text_field(*(category for category, _ in zones))), ("vymera_ha", "double")])
    for category, geometry in zones:
        if geometry.isEmpty():
            continue
        geometry = geometry.intersection(obvod)
        if not geometry.isEmpty():
            add_feature(zones_layer, geometry, [category, geometry.area() / 1e4])
    save(zones_layer, "ochranne_pasma")

    power_lines = memory_layer("MultiPolygon", "el_vedenie_obvod", [("v", "int")])
    add_feature(power_lines, power_buffer(1.5), [1])
    save(power_lines, "el_vedenie_obvod")
    print("protection zones", [(f["kat"][:30], round(f["vymera_ha"], 1)) for f in zones_layer.getFeatures()])


# ------------------------------------------------------------ stage 6: road network proposal (C_UM-1)
def road_parts(network, obvod, geometry, state, land_width):
    """Segments usable after applying the same constraints as the road proposal."""
    if not network.belt_land.isEmpty() and state.startswith("navrhovaná"):
        geometry = geometry.difference(network.belt_land.buffer(land_width / 2 + 0.1, 8))
    return [p for p in geometry_parts(geometry.intersection(obvod)) if p.length() >= MIN_ROAD_PART_M]


def add_road(network, obvod, geometry, kind, state, category, width, land_width=None):
    """Add the parts of ``geometry`` inside the obvod that are >= 20 m long to the proposed network.

    ``kind`` (kat): HPC, VPC, prístupová, existujúca, lesná, zrušená; ``width``: koruna (m);
    ``land_width``: pozemok cesty (m), by default from ROAD_LAND_WIDTH, otherwise the crown width.
    """
    if land_width is None:
        land_width = ROAD_LAND_WIDTH.get(kind, width)
    for part in road_parts(network, obvod, geometry, state, land_width):
        add_feature(network.layer, part, ["", kind, state, category, width, land_width, part.length()])
        network.kept.append((kind, state, part))


def add_field_track_roads(network, obvod, tracks, riparian):
    """Classify field tracks (longest first) as VPC, prístupová or zrušená.

    A track >= 400 m becomes a VPC unless >70 % of it lies within 150 m of a HPC/VPC already chosen and it is
    shorter than 600 m (then it is a duplicate to be cancelled). On riparian land / biocorridors (>50 m) the
    VPC stays unpaved.
    """
    for track in tracks:
        main_roads = [p for kind, _, p in network.kept if kind in ("HPC", "VPC")]
        near = union_geometries(main_roads).buffer(150, 2) if network.kept else QgsGeometry()
        duplicate = (not near.isEmpty()) and track.intersection(near).length() > 0.7 * track.length() and track.length() < 600
        if track.length() >= 400 and not duplicate:
            riparian_part = track.intersection(riparian)
            if not riparian_part.isEmpty() and riparian_part.length() > 50:
                add_road(network, obvod, riparian_part, "VPC",
                         "existujúca – ponechaná nespevnená (biokoridor, pobrežné pozemky)", "P 4/30 – bez spevnenia", 4.0, 4.0)
                track = track.difference(riparian)
            add_road(network, obvod, track, "VPC", "existujúca – rekonštrukcia", "P 4/30", 4.0)
        elif duplicate:
            add_road(network, obvod, track, "zrušená", "navrhnutá na zrušenie", "-", 0.0)
        else:
            add_road(network, obvod, track, "prístupová", "existujúca – ponechaná", "P 3,5/30", 3.5)


def add_strip_roads(network, obvod, strip_axes):
    """New VPC along contour strips (IP), on the lower side 10 m from the strip axis.

    Only for strips >= 300 m without a road within 250 m along most (>60 %) of their length; the new roads
    are pruned later (access from one side of a hon is enough).
    """
    existing = union_geometries([p for kind, _, p in network.kept if kind not in INACTIVE_ROAD_KINDS])
    skipped = 0
    for axis in sorted(strip_axes, key=lambda g: -g.length()):
        if axis.length() < 300:
            continue
        if axis.intersection(existing.buffer(250, 2)).length() > 0.6 * axis.length():
            skipped += 1
            continue
        offset = axis.offsetCurve(-10, 4, Qgis.JoinStyle.Miter, 2)
        if offset.isEmpty():
            offset = axis
        add_road(network, obvod, offset, "VPC", NEW_STRIP_ROAD, "P 4/30", 4.0)
        existing = existing.combine(offset)
    print("contour strips with an existing road nearby (no new VPC):", skipped)


def propose_road_network(obvod, current_roads, water, strip_axes):
    """Proposed network in memory: existing roads kept, forest roads, HPC, VPC, access roads, new VPC."""
    layer = memory_layer("MultiLineString", "cesty_navrh", [
        ("kod", "string"), ("kat", "string"), ("stav", "string"), ("kategoria", "string"),
        ("sirka_m", "double"), ("sirka_poz_m", "double"), ("dlzka_m", "double")])
    belts = [f.geometry() for f in gpkg_layer("interakcne").getFeatures() if f["stav"] == windbreaks.STATUS]
    network = RoadNetwork(layer=layer, public_zone=QgsGeometry(), belt_land=union_geometries(belts))

    # hydric biocorridors along named streams (they have a width; the forest complex has none) and riparian
    # land: field roads stay unpaved there (no reconstruction)
    named_corridors = union_geometries([f.geometry() for f in gpkg_layer("biokoridory").getFeatures()
                                        if f["sirka_m"] and not f["nazov"].startswith("bezmenný")])
    riparian = union_geometries([water.main_stream.buffer(25, 4), named_corridors.buffer(3, 2)])
    for f in current_roads.getFeatures():
        if f["typ"] in EXISTING_ROAD_CATEGORY:
            add_road(network, obvod, f.geometry(), "existujúca", "ponechaná bez zmeny",
                     EXISTING_ROAD_CATEGORY[f["typ"]], EXISTING_ROAD_WIDTH[f["typ"]])

    # forest roads stay outside the PPÚ road network (lesné cesty); field roads in open land are designed
    forest = vm1_union(5, 6).simplify(3).buffer(0, 2)
    log_progress("forest ready")
    network.public_zone = union_geometries([f.geometry() for f in current_roads.getFeatures()
                                            if f["typ"] in ("primary", "secondary", "tertiary", "residential")]).buffer(30, 2)
    all_tracks = [f.geometry() for f in current_roads.getFeatures() if f["typ"] == "track"]
    forest_zone = forest.buffer(5, 2)
    for track in all_tracks:
        if track.intersection(forest_zone).length() > 0.7 * track.length():
            add_road(network, obvod, track, "lesná", "existujúca lesná cesta – mimo návrhu PPÚ", "-", 3.0, 3.0)
    field_tracks = [part for track in all_tracks if track.intersection(forest_zone).length() <= 0.7 * track.length()
                    for part in geometry_parts(difference_or_self(track, forest_zone)) if part.length() > 20]
    field_tracks = sorted(field_tracks, key=lambda g: -g.length())
    log_progress("tracks classified")

    # HPC: the (up to 3) longest field roads >= 400 m that start at a public road (main access to the fields)
    main_tracks = [g for g in field_tracks if g.length() >= 400 and g.intersects(network.public_zone)][:3]
    for track in main_tracks:
        add_road(network, obvod, track, "HPC", "existujúca – rekonštrukcia", "P 4,5/30", 4.5)
    field_tracks = [g for g in field_tracks if not any(g.equals(h) for h in main_tracks)]
    add_field_track_roads(network, obvod, field_tracks, riparian)
    add_strip_roads(network, obvod, strip_axes)
    return network


# ------------------------------------------------------------ stage 7: hony (blocks); blocks > 60 ha are split by new VPC
def build_fixed_barriers(obvod, water, strip_axes, belt_land):
    """Keep the original windbreak footprints even after simplifying other MÚSES elements."""
    muses = union_geometries([f.geometry() for f in gpkg_layer("biocentra").getFeatures()] +
                             [f.geometry() for f in gpkg_layer("biokoridory").getFeatures()] +
                             [f.geometry() for f in gpkg_layer("interakcne").getFeatures()] +
                             [f.geometry() for f in gpkg_layer("opatrenia").getFeatures()
                              if f["kod"] in ("OP 1", "OP 2", "OP 3", "OP 6")])
    # Extend only the contour axes to neighbouring roads and block edges.
    contours = union_geometries([extend_line_ends(g, 30) for g in strip_axes]).intersection(obvod)
    forest_and_built = vm1_union(5, 6, 11, 12).simplify(3).buffer(0.5, 2)
    muses = muses.simplify(2).buffer(0, 2)
    fixed = union_geometries([contours.buffer(CONTOUR_BARRIER_M, 2), belt_land, muses,
                              water.water_polygons.simplify(2).buffer(0.5, 2), forest_and_built]).intersection(obvod.buffer(10, 2))
    log_progress("fixed barrier ready")
    return HonBarriers(fixed=fixed, muses=muses, forest_and_built=forest_and_built)


def build_hony(obvod, network, barriers, removed_ids=None):
    """Hony = obvod minus road land and barriers; parts > 5000 m², ordered north to south.

    ``removed_ids`` defaults to the network's current pruning state.
    """
    removed_ids = network.removed_ids if removed_ids is None else removed_ids
    road_land = [f.geometry().buffer(max(f["sirka_poz_m"], 3) / 2, 2) for f in network.layer.getFeatures()
                 if f["kat"] not in INACTIVE_ROAD_KINDS and f.id() not in removed_ids]
    barrier = union_geometries(road_land + [barriers.fixed])
    rest = difference_or_self(obvod, barrier)
    return sorted([p for p in geometry_parts(rest) if p.area() > MIN_HON_PART_M2], key=north_to_south_key)


def equal_area_cut_line(hon, cut_azimuth_deg, share):
    """Line in direction ``cut_azimuth_deg`` that leaves ``share`` of the hon's area on one side.

    The offset is found by 30 bisection steps; the line is clipped to the hon buffered by 3 m.
    """
    centre = hon.pointOnSurface().asPoint()
    bbox = hon.boundingBox()
    span = math.hypot(bbox.width(), bbox.height())
    half_length = span + 10
    r = math.radians(cut_azimuth_deg)
    dx, dy = half_length * math.sin(r), half_length * math.cos(r)
    ox, oy = math.sin(r + math.pi / 2), math.cos(r + math.pi / 2)    # unit normal of the cut
    low, high = -span, span
    for _ in range(30):
        mid = (low + high) / 2
        cx, cy = centre.x() + ox * mid, centre.y() + oy * mid
        half_plane = QgsGeometry.fromPolygonXY([[QgsPointXY(cx - dx, cy - dy),
                                                 QgsPointXY(cx + dx, cy + dy),
                                                 QgsPointXY(cx + dx - ox * 2 * span, cy + dy - oy * 2 * span),
                                                 QgsPointXY(cx - dx - ox * 2 * span, cy - dy - oy * 2 * span)]])
        fraction = hon.intersection(half_plane).area() / hon.area()
        if fraction < share:
            low = mid
        else:
            high = mid
    cx, cy = centre.x() + ox * mid, centre.y() + oy * mid      # offset of the last bisection step
    line = QgsGeometry.fromPolylineXY([QgsPointXY(cx - dx, cy - dy), QgsPointXY(cx + dx, cy + dy)])
    return line.intersection(hon.buffer(3, 2))


DIVIDING_ROAD = "navrhovaná – nová (delenie honu)"


def dividing_road(hon, obvod, network):
    """Test the actual buffered segments before adding a road.

    On a concave field a cut may leave a narrow neck connected when short
    segments are filtered out. Try another offset or direction in that case.
    """
    azimuth = (principal_axis_azimuth_deg(hon) + 90) % 180
    width = ROAD_LAND_WIDTH["VPC"]
    for offset in (0, 15, -15, 30, -30, 45, -45, 90):
        for share in (0.50, 0.45, 0.55):
            line = equal_area_cut_line(hon, (azimuth + offset) % 180, share)
            parts = road_parts(network, obvod, line, DIVIDING_ROAD, width)
            if not parts:
                continue
            footprint = union_geometries([part.buffer(width / 2, 2) for part in parts])
            areas = [p.area() for p in geometry_parts(hon.difference(footprint)) if p.area() > MIN_HON_PART_M2]
            if len(areas) >= 2 and max(areas) <= 0.75 * hon.area():
                return line
    return None


def split_large_hony(obvod, network, barriers):
    """Prefer a perpendicular half-area split, without accumulating ineffective roads."""
    log_progress("splitting large hony (up to 10 iterations)")
    for iteration in range(10):
        hony = build_hony(obvod, network, barriers)
        large = [p for p in hony if p.area() > HON_MAX]
        print("iteration", iteration, "hony", len(hony), "limit ha", HON_MAX / 1e4, [round(p.area() / 1e4) for p in large])
        if not large:
            break
        changed = False
        for hon in large:
            line = dividing_road(hon, obvod, network)
            if line is not None:
                add_road(network, obvod, line, "VPC", DIVIDING_ROAD, "P 4/30", 4.0)
                changed = True
        if not changed:
            break


# ------------------------------------------------------------ stage 8: pruning of new VPC
def active_roads(network, removed_ids):
    return [f.geometry() for f in network.layer.getFeatures()
            if f["kat"] not in INACTIVE_ROAD_KINDS and f.id() not in removed_ids]


def inaccessible_hony_area_ha(network, hony, removed_ids):
    """Area (ha) of hony >= HON_MIN with < 150 m of their boundary within 12 m of a road."""
    road_zone = union_geometries(active_roads(network, removed_ids) + [network.public_zone]).buffer(12, 2)
    return sum(p.area() for p in hony if p.area() >= HON_MIN and
               QgsGeometry(p.constGet().boundary()).intersection(road_zone).length() < 150) / 1e4


def remote_arable_area_ha(network, arable, removed_ids):
    """Area (ha) of arable land farther than 600 m from the active road network."""
    roads = union_geometries(active_roads(network, removed_ids))
    remote = difference_or_self(arable, roads.buffer(600, 4))
    return remote.area() / 1e4 if not remote.isEmpty() else 0


def protected_share(geometry, protected_soil):
    """Share of the road land (3.5 m each side) on protected soil."""
    road_land = geometry.buffer(3.5, 2)
    return intersection_area(road_land, protected_soil) / max(road_land.area(), 1)


def prune_new_roads(obvod, network, barriers, arable, protected_soil):
    """Drop new strip VPC that are not needed for access, those on protected soil (A_UM-5b) tested first.

    A hon needs access from one side only: a road is dropped (all IPs stay as hon boundaries) when all
    hony stay <= HON_MAX, the inaccessible hony area grows by <= 0.5 ha and the arable area > 600 m from a road
    grows by <= 2 ha against the state before pruning.
    """
    log_progress("pruning new VPC roads")
    base_remote = remote_arable_area_ha(network, arable, set())
    base_inaccessible = inaccessible_hony_area_ha(network, build_hony(obvod, network, barriers), set())
    print("hony without road access before pruning (ha):", round(base_inaccessible, 1))
    candidates = [f for f in network.layer.getFeatures() if f["stav"] == NEW_STRIP_ROAD]
    if protected_soil is None:
        candidates.sort(key=lambda f: -f["dlzka_m"])
    else:
        candidates.sort(key=lambda f: (-protected_share(f.geometry(), protected_soil), -f["dlzka_m"]))
    log_progress("evaluating %d strip road candidates" % len(candidates))
    for candidate in candidates:
        log_progress("  testing candidate road %d" % candidate.id())
        removed_ids = network.removed_ids | {candidate.id()}
        if remote_arable_area_ha(network, arable, removed_ids) > base_remote + 2.0:
            continue
        hony = build_hony(obvod, network, barriers, removed_ids)
        if (max((p.area() for p in hony), default=0) <= HON_MAX and
                inaccessible_hony_area_ha(network, hony, removed_ids) <= base_inaccessible + 0.5):
            network.removed_ids.add(candidate.id())
    pruned_km = sum(f["dlzka_m"] for f in network.layer.getFeatures() if f.id() in network.removed_ids) / 1000
    print("pruned new VPC:", len(network.removed_ids), "km", round(pruned_km, 2))
    log_progress("deleting pruned roads from network")
    if network.removed_ids and not network.layer.dataProvider().deleteFeatures(list(network.removed_ids)):
        raise RuntimeError("Failed to remove redundant roads")
    network.removed_ids.clear()


# ------------------------------------------------------------ stage 9: final road network
def assign_road_codes(layer):
    """Codes HPC n, VPC n, PC n in feature order."""
    prefixes = {"HPC": "HPC", "VPC": "VPC", "prístupová": "PC"}
    counters = {"HPC": 0, "VPC": 0, "prístupová": 0}
    if not layer.startEditing():
        raise RuntimeError("Cannot edit road codes")
    for f in layer.getFeatures():
        if f["kat"] in counters:
            counters[f["kat"]] += 1
            f["kod"] = "%s %d" % (prefixes[f["kat"]], counters[f["kat"]])
            if not layer.updateFeature(f):
                raise RuntimeError("Cannot assign road code " + f["kod"])
    if not layer.commitChanges():
        raise RuntimeError(str(layer.commitErrors()))


def build_passing_places(layer):
    """Layer vyhybne: passing places every 300 m on single-lane HPC/VPC >= 450 m, not in the last 100 m."""
    passing_places = memory_layer("Point", "vyhybne", [("kod", "string")])
    for f in layer.getFeatures():
        if f["kat"] not in ("HPC", "VPC") or f["dlzka_m"] < 450:
            continue
        distance = 300.0
        while distance < f["dlzka_m"] - 100:
            add_feature(passing_places, f.geometry().interpolate(distance), [f["kod"]])
            distance += 300
    save(passing_places, "vyhybne")


def road_proposal_rows(layer):
    """Rows of C_UM1_cesty_navrh.csv: length and area per kind, state and road category."""
    rows = []
    for kind in ("HPC", "VPC", "prístupová", "existujúca", "lesná", "zrušená"):
        for state, category in sorted(set((f["stav"], f["kategoria"]) for f in layer.getFeatures() if f["kat"] == kind)):
            group = [f for f in layer.getFeatures() if f["kat"] == kind and f["stav"] == state and f["kategoria"] == category]
            length = sum(f["dlzka_m"] for f in group)
            width = group[0]["sirka_m"]
            land_width = group[0]["sirka_poz_m"]
            designed = kind in ("HPC", "VPC", "prístupová")
            rows.append([kind, state, group[0]["kategoria"], round(length / 1000, 2), width, land_width,
                         round(length * width / 1e4, 2) if designed else "",
                         round(length * land_width / 1e4, 2) if designed else ""])
    return rows


def finalize_road_network(network, arable, protected_soil):
    """Codes, cesty_navrh, vyhybne, C_UM1_cesty_navrh.csv and the 600 m access check."""
    layer = network.layer
    assign_road_codes(layer)
    save(layer, "cesty_navrh")
    build_passing_places(layer)
    roads = union_geometries([f.geometry() for f in layer.getFeatures() if f["kat"] not in INACTIVE_ROAD_KINDS])
    remote = difference_or_self(arable, roads.buffer(600, 4))
    remote_ha = remote.area() / 1e4 if not remote.isEmpty() else 0
    rows = road_proposal_rows(layer)
    header = ["kategória", "stav", "kategória cesty (STN 73 6109)", "dĺžka (km)", "šírka koruny (m)",
              "šírka pozemku cesty (m)", "výmera koruny (ha)", "výmera pozemku cesty (ha)"]
    write_semicolon_csv(os.path.join(TAB, "C_UM1_cesty_navrh.csv"), header, rows)
    new_land = union_geometries([f.geometry().buffer(f["sirka_poz_m"] / 2, 2) for f in layer.getFeatures()
                                 if (f["stav"] or "").startswith("navrhovaná")])
    if protected_soil is None:
        print("Protected soil impact not evaluated without BPEJ")
    else:
        print("new road land on protected soils (ha):", round(intersection_area(new_land, protected_soil) / 1e4, 2),
              "of", round(new_land.area() / 1e4, 2) if not new_land.isEmpty() else 0)
    print("road proposal", rows, "arable >600 m from road (ha):", round(remote_ha, 2))


# ------------------------------------------------------------ stage 10: remnants < 8 ha
def merge_small_remnants(obvod, network, barriers, water):
    """Join remnants < HON_MIN to the neighbour with the longest contact (sum <= HON_MAX).

    The joint is bridged across contour extensions / gaps, never across a road, a MÚSES element or water;
    a neighbour reachable without such a crossing is preferred. Remnants without any neighbour stay as
    isolated small plots. Returns (all hony ordered north to south, isolated plots).
    """
    road_land = union_geometries([f.geometry().buffer(max(f["sirka_poz_m"], 3) / 2, 2) for f in network.layer.getFeatures()
                                  if f["kat"] not in INACTIVE_ROAD_KINDS])
    no_bridge = union_geometries([
        road_land, barriers.muses, water.water_polygons.buffer(0.5, 2), barriers.forest_and_built,
        union_geometries([f.geometry() for f in gpkg_layer("interakcne").getFeatures()])])
    log_progress("merging small remnant hony")
    hony = build_hony(obvod, network, barriers)
    merged_count = 0
    isolated = []
    while True:
        small = sorted([p for p in hony if p.area() < HON_MIN], key=lambda p: p.area())
        if not small:
            break
        remnant = small[0]
        hony.remove(remnant)
        neighbours = []
        nearby = remnant.boundingBox().buffered(60)
        remnant_buffer = remnant.buffer(30, 2)
        for hon in hony:
            if not nearby.intersects(hon.boundingBox()) or hon.area() + remnant.area() > HON_MAX:
                continue
            contact = remnant_buffer.intersection(hon.buffer(30, 2))
            if not contact.isEmpty():
                neighbours.append((contact.area(), hon, contact))
        if not neighbours:   # isolated remnant (e.g. between canal and road): kept aside as a small plot
            isolated.append(remnant)
            continue
        scored = []
        for contact_area, hon, contact in neighbours:
            bridge = difference_or_self(contact.intersection(obvod), no_bridge)
            for other in hony + isolated:
                if other is not hon and bridge.boundingBox().intersects(other.boundingBox()):
                    bridge = bridge.difference(other)
                    if bridge.lastError():
                        raise RuntimeError(bridge.lastError())
            joined = union_geometries([remnant, hon, bridge]) if not bridge.isEmpty() else union_geometries([remnant, hon])
            if joined.area() > HON_MAX:
                continue
            scored.append((not joined.isMultipart(), contact_area, hon, joined))
        if not scored:
            isolated.append(remnant)
            continue
        _, _, hon, joined = max(scored, key=lambda t: (t[0], t[1]))
        hony.remove(hon)
        hony.append(joined)
        merged_count += 1
    print("remnant hony joined:", merged_count, "isolated small plots:", [round(p.area() / 1e4, 1) for p in isolated])
    return sorted(hony + isolated, key=north_to_south_key), isolated


# ------------------------------------------------------------ stage 11: hon function
def dominant_erosion_class(geometry, soil_index, soil_features):
    """Water erosion class covering the largest part of ``geometry``; None when no BPEJ polygon intersects."""
    areas = {}
    for fid in soil_index.intersects(geometry.boundingBox()):
        feature = soil_features[fid]
        area = feature.geometry().intersection(geometry).area()
        if area > 0:
            erosion_class = water_erosion_class(feature["BPEJ"])
            areas[erosion_class] = areas.get(erosion_class, 0) + area
    return max(areas, key=areas.get) if areas else None


def arable_hon_function(tpk, slope_share, landslide_share, historic_meadow_share):
    """Function and reason for a currently arable hon.

    TPK O1 stays arable; TPK T* -> TTP; otherwise TTP when >= TTP_SVAH lies on slopes > 12° or >= TTP_ZOSUV
    on landslides (OP 4); else arable land with erosion-control organisation (OP 5).
    """
    if tpk == "O1":
        return "orná pôda", "orná pôda – TPK O1 (najprodukčnejšia) sa ponecháva"
    if tpk and tpk.startswith("T"):
        return "TTP", ("zatrávnenie: prevládajúca TPK %s – pôdy určené pre trvalé trávne porasty (zásada VZFU); "
                       "%d %% honu na svahoch > 12°, %d %% na zosuvoch, B_UM-7: %d %% historických lúk") % (
            tpk, round(100 * slope_share), round(100 * landslide_share), round(100 * historic_meadow_share))
    if slope_share >= TTP_SVAH or landslide_share >= TTP_ZOSUV:
        return "TTP", ("zatrávnenie: %d %% honu na svahoch > 12°, %d %% na zosuvoch; TPK %s, B_UM-7: %d %% historických "
                       "lúk – trvalý porast chráni pôdu pred eróziou") % (
            round(100 * slope_share), round(100 * landslide_share), tpk, round(100 * historic_meadow_share))
    return "orná pôda", ("orná pôda s protieróznou organizáciou (OP 5): vrstevnicové obrábanie, pásové striedanie plodín; "
                         "TPK %s, %d %% na svahoch > 12°") % (tpk, round(100 * slope_share))


def unclassified_hony(hony, isolated):
    """Keep parcel geometry, numbering and access checks without inferring soil properties."""
    layer = memory_layer("MultiPolygon", "hony", [("kod", "string"), ("vymera_ha", "double"),
                         ("tpk", "string"), ("vod_eroz", "int"), ("funkcia", "string"), ("dovod", "string")])
    counts = {"Hon": 0, "Z": 0}
    for polygon in hony:
        kind = "Z" if any(polygon is piece for piece in isolated) else "Hon"
        counts[kind] += 1
        code = f"{kind} {counts[kind]}"
        area = polygon.area() / 1e4
        reason = "Bez BPEJ a LPIS, vyžaduje doplnenie podkladov."
        add_feature(layer, polygon, [code, area, None, None, "neurčená", reason])
    save(layer, "hony")
    # The memory provider rounds double fields to five decimals. Derive
    # the published two-decimal values from the actual stored attributes.
    rows = [[f["kod"], round(f["vymera_ha"], 2), "", "", f["funkcia"], f["dovod"]]
            for f in gpkg_layer("hony").getFeatures()]
    write_semicolon_csv(os.path.join(TAB, "VZFU_hony.csv"),
                        ["hon", "výmera (ha)", "TPK", "vodná erózia", "funkcia", "poznámka"], rows)
    return layer


def assign_hon_functions(hony, isolated):
    """Layer hony and VZFU_hony.csv: code, dominant TPK, water erosion class, function and reason.

    Current TTP / orchards keep their function; isolated remnants are grassed (codes Z n, not hony).
    Slopes > 12° = BPEJ with water erosion class >= 3 (5th digit 6–9, HPJ 00).
    """
    soils = gpkg_layer("bpej_obvod")
    gpkg_layer("veterna_erozia")   # not used by the rules; still required as before (missing layer -> error)
    vm1_raw = gpkg_layer("vm1_raw")
    soil_index = QgsSpatialIndex(soils.getFeatures())
    soil_features = {f.id(): f for f in soils.getFeatures()}
    vm1_index = QgsSpatialIndex(vm1_raw.getFeatures())
    vm1_features = {f.id(): f for f in vm1_raw.getFeatures()}

    landslides = union_geometries([f.geometry() for f in gpkg_layer("opatrenia").getFeatures() if f["kod"] == "OP 4"])
    steep = union_geometries([f.geometry() for f in soils.getFeatures() if water_erosion_class(f["BPEJ"]) >= 3])
    historic_meadows = union_geometries([f.geometry() for f in gpkg_layer("hist_vyuzitie").getFeatures()
                                         if f["kat"] == "lúky a pasienky"])

    hon_layer = memory_layer("MultiPolygon", "hony", [("kod", "string"), ("vymera_ha", "double"), ("tpk", "string"),
                                                      ("vod_eroz", "int"), ("funkcia", "string"), ("dovod", "string")])
    hon_count = 0
    remnant_count = 0
    for hon in hony:
        tpk = dominant_value_by_area(hon, soil_index, soil_features, "TPK")
        function = HON_FUNCTION_BY_VM1.get(dominant_value_by_area(hon, vm1_index, vm1_features, "kod"), "ostatné")
        reason = "súčasné využitie"
        historic_meadow_share = intersection_area(hon, historic_meadows) / hon.area()
        if any(hon is x for x in isolated):   # remnant enclosed by MÚSES elements / water / roads -> grassed, not a hon
            remnant_count += 1
            code = "Z %d" % remnant_count
            function, reason = "TTP", f"izolovaný zvyšok < {HON_MIN / 1e4:g} ha medzi prvkami MÚSES a cestami – zatrávnenie"
        else:
            hon_count += 1
            code = "Hon %d" % hon_count
            if function == "orná pôda":
                slope_share = intersection_area(hon, steep) / hon.area()
                landslide_share = intersection_area(hon, landslides) / hon.area()
                function, reason = arable_hon_function(tpk, slope_share, landslide_share, historic_meadow_share)
            elif function == "TTP":
                reason = "existujúci TTP sa zachováva (TPK %s)" % tpk
            elif function == "sady a záhrady":
                fits_tpk = " a zodpovedá TPK T (pôdy pre trvalé porasty)" if tpk and tpk.startswith("T") else ""
                reason = "existujúce extenzívne sady sa zachovávajú – trvalý porast, protierózne účinný%s; TPK %s" % (fits_tpk, tpk)
        add_feature(hon_layer, hon, [code, hon.area() / 1e4, tpk,
                                     dominant_erosion_class(hon, soil_index, soil_features), function, reason])

    log_progress("saving hon layer")
    save(hon_layer, "hony")
    too_large = [(f["kod"], round(f["vymera_ha"], 1)) for f in hon_layer.getFeatures() if f["vymera_ha"] * 1e4 > HON_MAX]
    header = ["hon", "výmera (ha)", "prevládajúca TPK", "ohrozenosť vodnou eróziou (0–4, podľa BPEJ)",
              "funkcia", "dôvod funkcie"]
    rows = []
    for hon in gpkg_layer("hony").getFeatures():
        rows.append([hon["kod"], round(hon["vymera_ha"], 2), hon["tpk"], hon["vod_eroz"], hon["funkcia"], hon["dovod"]])
    write_semicolon_csv(os.path.join(TAB, "VZFU_hony.csv"), header, rows)
    print("TTP hony:", [(f["kod"], round(f["vymera_ha"], 1)) for f in hon_layer.getFeatures() if f["funkcia"] == "TTP"])
    print("hony", hon_layer.featureCount(), "sum ha", round(sum(f["vymera_ha"] for f in hon_layer.getFeatures()), 1),
          "limit ha:", HON_MAX / 1e4, "max", round(max((f["vymera_ha"] for f in hon_layer.getFeatures()), default=0), 1))
    if too_large:
        print("WARNING: hony above the configured limit (ha)", too_large)
    return hon_layer


# ------------------------------------------------------------ stage 12: common / public facilities (balance 6.2)
def save_windbreak_layer():
    """Map view of the existing IPs. The SZO balance counts them only in the IP loop."""
    layer = memory_layer("MultiPolygon", "vetrolamy_delenie", [
        ("nazov", "string"), ("dlzka_m", "double"), ("kod", "string"), ("vymera_ha", "double")])
    for f in gpkg_layer("interakcne").getFeatures():
        if f["stav"] == windbreaks.STATUS:
            add_feature(layer, f.geometry(), [f["typ"], f["dlzka_m"], f["kod"], f["vymera_ha"]])
    save(layer, "vetrolamy_delenie")


def add_szo_feature(layer, counters, group, prefix, name, geometry, length=None):
    """Add an SZO element with the code <prefix>-<n> (numbered per prefix); empty geometries are skipped."""
    if geometry.isEmpty():
        return
    counters[prefix] = counters.get(prefix, 0) + 1
    add_feature(layer, geometry, ["%s-%d" % (prefix, counters[prefix]), group, name, length, geometry.area() / 1e4, None])


def exclude_forest_land(geometry, forest_land):
    """Geometry minus forest land (lesné pozemky stay forest land under LHP and are not SZO)."""
    rest = difference_or_self(geometry, forest_land)
    return rest if not rest.isEmpty() else QgsGeometry()


def collect_szo_elements(obvod, network, road_classes, water):
    """Memory layer szo with all elements, before the balance."""
    stream_label = "vodný tok %s (SVP, š. p.)" % water.main_stream_name
    szo = memory_layer("MultiPolygon", "szo", [("kod", "string"), ("skupina", "string"), ("nazov", text_field(stream_label)),
                                               ("dlzka_m", "double"), ("vymera_ha", "double"), ("vymera_bil_ha", "double(20,8)")])
    counters = {}
    for f in network.layer.getFeatures():
        if f["kat"] in ("HPC", "VPC", "prístupová"):
            name = "%s %s (%s, %s, pozemok š. %g m)" % (f["kod"], f["kat"], f["kategoria"], f["stav"], f["sirka_poz_m"])
            add_szo_feature(szo, counters, "spoločné – komunikačné", "SZO-DOP", name,
                            f.geometry().buffer(f["sirka_poz_m"] / 2, 2).intersection(obvod), f["dlzka_m"])
    if not WITHOUT_VUPOP:
        save_windbreak_layer()
    for f in gpkg_layer("opatrenia").getFeatures():
        if f["kod"] == "OP 1":
            add_szo_feature(szo, counters, "spoločné – vodohospodárske", "SZO-VOD",
                            "OP 1 – ochranný trávnatý pás pozdĺž tokov a kanálov", f.geometry())
    # MÚSES elements: only their non-forest land counts
    forest_land = vm1_union(5).simplify(2).buffer(0, 2)
    for f in gpkg_layer("biocentra").getFeatures():
        add_szo_feature(szo, counters, "spoločné – ekologické", "SZO-EKOL", "%s %s (bez lesných pozemkov)" % (f["kod"], f["nazov"]),
                        exclude_forest_land(f.geometry(), forest_land))
    for f in gpkg_layer("biokoridory").getFeatures():
        add_szo_feature(szo, counters, "spoločné – ekologické", "SZO-EKOL",
                        "%s %s (bez lesných pozemkov)" % (f["kod"], f["nazov"][:60]),
                        exclude_forest_land(f.geometry(), forest_land), f["dlzka_m"])
    for f in gpkg_layer("interakcne").getFeatures():
        if f["stav"] in ("existujúci", "navrhovaná aleja"):
            add_szo_feature(szo, counters, "spoločné – ekologické", "SZO-EKOL", "%s %s" % (f["kod"], f["typ"]),
                            f.geometry(), f["dlzka_m"])
        else:
            add_szo_feature(szo, counters, "spoločné – protierózne", "SZO-PEO", "%s %s" % (f["kod"], f["typ"]),
                            f.geometry(), f["dlzka_m"])
    for f in gpkg_layer("opatrenia").getFeatures():
        if f["kod"] in ("OP 2", "OP 3"):
            add_szo_feature(szo, counters, "spoločné – krajinotvorné", "SZO-KRAJ", "%s %s" % (f["kod"], f["typ"]),
                            f.geometry().intersection(obvod))
        if f["kod"] == "OP 6":
            add_szo_feature(szo, counters, "spoločné – protierózne", "SZO-PEO", "%s %s" % (f["kod"], f["typ"]),
                            f.geometry().intersection(obvod))
    # public roads: half width of the road land (5.75 / 4.75 / 3.75 m)
    vuc = vzfu_setting("spravca_vuc", "VÚC")
    public_roads = (
        (road_classes["primary"], "%s (existujúca, správca SSC)" % ROAD_CATEGORY_NAMES.get("primary", "cesty I. triedy"), 5.75),
        (road_classes["secondary"], "%s (existujúce, správca %s)" % (ROAD_CATEGORY_NAMES.get("secondary", "cesty II. triedy"), vuc), 4.75),
        (road_classes["tertiary"], "%s (existujúce, správca %s)" % (
            vzfu_setting("cesty_iii_szo", ROAD_CATEGORY_NAMES.get("tertiary", "cesty III. triedy")), vuc), 3.75))
    for geometry, name, half_width in public_roads:
        if not geometry.isEmpty():
            add_szo_feature(szo, counters, "verejné", "VZ", name, geometry.buffer(half_width, 2).intersection(obvod),
                            geometry.intersection(obvod).length())
    if not water.main_stream.isEmpty():
        add_szo_feature(szo, counters, "verejné", "VZ", stream_label,
                        water.main_stream.intersection(obvod))
    return szo


def balance_szo_without_overlaps(szo):
    """Fill vymera_bil_ha: each m² counts once, in the group of the highest priority (then by code).

    Returns the union of all elements.
    """
    coverage = Coverage()
    if not szo.startEditing():
        raise RuntimeError("Cannot edit SZO balance")
    for group in SZO_PRIORITY:
        for f in sorted([f for f in szo.getFeatures() if f["skupina"] == group], key=lambda f: f["kod"]):
            f["vymera_bil_ha"] = coverage.claim(f.geometry()) / 1e4
            if not szo.updateFeature(f):
                raise RuntimeError(f"SZO {f.id()}: cannot write exclusive area")
    taken = coverage.union()
    if not szo.commitChanges():
        raise RuntimeError(str(szo.commitErrors()))
    total = sum(f["vymera_bil_ha"] for f in szo.getFeatures()) * 1e4
    if abs(total - (0.0 if taken.isEmpty() else taken.area())) > 1:
        raise RuntimeError(f"SZO: inconsistent area balance ({total} vs {taken.area()} m2)")
    return taken


def write_szo_csv(szo, union_ha, obvod_ha):
    """VZFU_bilancia_SZO.csv from an already-balanced szo layer."""
    balance_ha = {}
    raw_ha = {}
    for f in szo.getFeatures():
        balance_ha[f["skupina"]] = balance_ha.get(f["skupina"], 0) + f["vymera_bil_ha"]
        raw_ha[f["skupina"]] = raw_ha.get(f["skupina"], 0) + f["vymera_ha"]
    element_rows = [[f["kod"], f["skupina"], f["nazov"], round(f["dlzka_m"]) if f["dlzka_m"] else "",
                     round(f["vymera_ha"], 3), round(f["vymera_bil_ha"], 3)] for f in szo.getFeatures()]
    group_rows = [["", "SPOLU – " + k, "súčet prvkov %.2f ha, prekrytia s vyššou prioritou odpočítané" % raw_ha.get(k, 0), "",
                   round(raw_ha.get(k, 0), 2), round(balance_ha.get(k, 0), 2)] for k in SZO_PRIORITY]
    total_row = ["", "SPOLU – verejné a spoločné zariadenia (zjednotenie)",
                 "%.1f %% výmery obvodu %.1f ha" % (100 * union_ha / obvod_ha, obvod_ha), "",
                 round(sum(raw_ha.values()), 2), round(union_ha, 2)]
    header = ["kód", "skupina", "názov", "dĺžka (m)", "výmera prvku (ha)", "výmera do bilancie bez prekrytí (ha)"]
    rows = element_rows + group_rows + [total_row]
    write_semicolon_csv(os.path.join(TAB, "VZFU_bilancia_SZO.csv"), header, rows)
    print("SZO raw", {k: round(v, 2) for k, v in raw_ha.items()}, "sum", round(sum(raw_ha.values()), 2))
    print("SZO balance", {k: round(v, 2) for k, v in balance_ha.items()}, "union", round(union_ha, 2),
          "% obvodu", round(100 * union_ha / obvod_ha, 1), "check", round(sum(balance_ha.values()), 2))


def build_szo_balance(obvod, network, road_classes, water):
    """Layer szo and VZFU_bilancia_SZO.csv (balance 6.2)."""
    szo = collect_szo_elements(obvod, network, road_classes, water)
    union = balance_szo_without_overlaps(szo)
    log_progress("saving szo layer")
    save(szo, "szo")
    write_szo_csv(szo, union.area() / 1e4 if not union.isEmpty() else 0.0, obvod.area() / 1e4)


# ------------------------------------------------------------ stage 13: balance 6.1 by land type
def build_land_type_balance(network, hon_layer, arable):
    """VZFU_bilancia_druhov.csv: changes on current arable land only.

    Priority: new road land > MÚSES / NDV (biocentres, corridors, new IP, OP 2, OP 3) > TTP (hony with
    function TTP, OP 1, OP 4, OP 6).
    """
    new_roads = union_geometries([f.geometry().buffer(f["sirka_poz_m"] / 2, 2) for f in network.layer.getFeatures()
                                  if (f["stav"] or "").startswith("navrhovaná")]).intersection(arable)
    new_vegetation = union_geometries(
        [f.geometry() for f in gpkg_layer("biocentra").getFeatures()] +
        [f.geometry() for f in gpkg_layer("biokoridory").getFeatures()] +
        [f.geometry() for f in gpkg_layer("interakcne").getFeatures() if f["stav"] != "existujúci"] +
        [f.geometry() for f in gpkg_layer("opatrenia").getFeatures() if f["kod"] in ("OP 2", "OP 3")]).intersection(arable)
    new_vegetation = difference_or_self(new_vegetation, new_roads)
    new_grassland = union_geometries(
        [f.geometry() for f in hon_layer.getFeatures() if f["funkcia"] == "TTP"] +
        [f.geometry() for f in gpkg_layer("opatrenia").getFeatures() if f["kod"] in ("OP 1", "OP 4", "OP 6")]).intersection(arable)
    new_grassland = difference_or_self(new_grassland, union_geometries([new_roads, new_vegetation]))
    road_ha, vegetation_ha, grassland_ha = (g.area() / 1e4 if not g.isEmpty() else 0
                                            for g in (new_roads, new_vegetation, new_grassland))

    current_ha = {}
    for f in gpkg_layer("vm1").getFeatures():
        current_ha[f["kod"]] = current_ha.get(f["kod"], 0) + f.geometry().area() / 1e4
    groups = [("orná pôda", [1], -(road_ha + vegetation_ha + grassland_ha)), ("TTP", [2], grassland_ha),
              ("sady a záhrady, sídelná zeleň", [3, 4], 0), ("lesy a NDV", [5, 6, 7], vegetation_ha),
              ("vodné toky a plochy, mokrade", [8, 9, 10], 0), ("zastavané plochy a nádvoria", [11, 12, 13, 14], 0),
              ("cesty (vrátane poľných)", [15, 16, 17], road_ha), ("ostatné plochy", [18], 0)]
    rows = []
    for name, codes, change in groups:
        current = sum(current_ha.get(k, 0) for k in codes)
        rows.append([name, round(current, 2), round(change, 2), round(current + change, 2)])
    rows.append(["Spolu", round(sum(r[1] for r in rows), 2), round(sum(r[2] for r in rows), 2), round(sum(r[3] for r in rows), 2)])
    header = ["druh pozemku (podľa VM 1)", "súčasný stav (ha)", "zmena (ha)", "navrhovaný stav (ha)"]
    name = "VZFU_bilancia_druhov.csv"
    if WITHOUT_VUPOP:
        name = "VZFU_bilancia_druhov_pracovna.csv"
        header[-1] = "pracovný stav bez pôdneho hodnotenia a funkcií honov (ha)"
    write_semicolon_csv(os.path.join(TAB, name), header, rows)
    print("balance 6.1", rows)


# ------------------------------------------------------------ pipeline
def main():
    obvod = next(gpkg_layer("obvod").getFeatures()).geometry()

    prepare_bpv_rasters()
    if not WITHOUT_VUPOP:
        build_soil_layers(obvod)
    water = build_water_layers(obvod)
    current_roads = build_current_roads(obvod)
    build_road_water_crossings(obvod, current_roads, water)
    road_classes = public_road_classes(current_roads)
    build_protection_zones(obvod, road_classes, water)

    strip_axes = [f.geometry() for f in gpkg_layer("ip_osi").getFeatures() if f["stav"] == "navrhovaný"]
    network = propose_road_network(obvod, current_roads, water, strip_axes)
    barriers = build_fixed_barriers(obvod, water, strip_axes, network.belt_land)
    split_large_hony(obvod, network, barriers)
    protected_soil = None if WITHOUT_VUPOP else union_geometries(
        [f.geometry() for f in gpkg_layer("bpej_obvod").getFeatures() if f["chranena"] == 1])
    arable = vm1_union(1).intersection(obvod)
    prune_new_roads(obvod, network, barriers, arable, protected_soil)
    finalize_road_network(network, arable, protected_soil)

    hony, isolated = merge_small_remnants(obvod, network, barriers, water)
    hon_layer = unclassified_hony(hony, isolated) if WITHOUT_VUPOP else assign_hon_functions(hony, isolated)
    from network_review import review
    from run_checks import write_json
    from pathlib import Path
    checks = review(gpkg_layer("cesty_navrh"), gpkg_layer("hony"), gpkg_layer("biokoridory"),
                    gpkg_layer("biocentra"), obvod, float(vzfu_setting("napojenie_m", 1.0)))
    write_json(Path(TAB) / "network_qa.json", checks)
    print("Network issues to review:", len(checks["issues"]))
    build_szo_balance(obvod, network, road_classes, water)
    build_land_type_balance(network, hon_layer, arable)


if __name__ == "__main__":
    main()
