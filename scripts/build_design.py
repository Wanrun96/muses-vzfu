# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Derived MÚSES layers for one territory (VM 3 – návrh MÚSES).

Pipeline step ``muses`` of ``run.py``; runs as a script in its own process, one territory per process.
Designs contour strips on arable slopes and optional windbreaks on exposed arable land.

Units and CRS: geometry in EPSG:5514 (S-JTSK / Krovak East North), lengths in metres, areas in m² unless a
name ends with ``_ha``. Heights in m Bpv; DMR NoData -9999.

Outputs (names are a contract with the map scripts, step5_ihlic.py, step3_*.py and build_vzfu.py):
  GeoPackage: el_vedenie, r6_navrh, ppv, biocentra, biokoridory, interakcne, ip_osi, opatrenia
  JSON:       data/ppv_classes.json
  raster:     data/raster/dmr_bpv_10m_design.tif (input of the contour lines)
  table:      bilancia_prvkov_MUSES.csv
"""
import json
import os
from dataclasses import dataclass

import numpy as np
from osgeo import gdal, ogr

# common initialises QGIS and the processing framework; it must be imported before qgis.core / processing.
from common import CRS, GPKG, KU, RAST, RAW, ROOT, TAB, ZBGIS_GPKG, bpv_offset, cfg, gpkg_layer, ppv_rules, save
from build_helpers import add_feature, geometry_parts, memory_layer, union_geometries, write_semicolon_csv
import windbreaks
from wind_chart import bearings, write_report

import processing
from qgis.core import QgsBearingUtils, QgsGeometry, QgsProject, QgsVectorLayer, QgsWkbTypes


# ------------------------------------------------------------ parameters of the current design rules
# The union of VM1 forest from the 1 m raster has ~600k staircase vertices; GEOS buffer on it needs > 7 GB
# and returns an empty geometry (Modra), so the contour is simplified first, as in build_vzfu.py.
FOREST_SIMPLIFY_M = 3
MIN_BIOCENTRE_M2 = 3.0e4         # local biocentre: at least 3 ha
DEFAULT_STREAM_STATE = "miestny biokoridor hydrický – existujúci, čiastočne funkčný"


# ------------------------------------------------------------ helpers
def vm1_union(*codes):
    """Union of the vm1_raw polygons with the given VM1 class codes."""
    layer = QgsVectorLayer(GPKG + "|layername=vm1_raw", "x", "ogr")
    layer.setSubsetString("kod IN (%s)" % ",".join(map(str, codes)))
    return union_geometries([feature.geometry() for feature in layer.getFeatures()])


def longest_side(geometry):
    """Length of the longer side of the oriented minimum bounding box (m)."""
    box = geometry.orientedMinimumBoundingBox()
    width = box[3]
    height = box[4]
    return max(width, height)


def total_length_km(layer, state):
    """Sum of dlzka_m of the features with stav == ``state``, in km rounded to 0.01."""
    length = 0
    for feature in layer.getFeatures():
        if feature["stav"] == state:
            length += feature["dlzka_m"]
    return round(length / 1000, 2)


def roman(number):
    """Integer as a Roman numeral (2 -> II)."""
    values = [1000, 900, 500, 400, 100, 90, 50, 40, 10, 9, 5, 4, 1]
    symbols = ["M", "CM", "D", "CD", "C", "XC", "L", "XL", "X", "IX", "V", "IV", "I"]
    result = ""
    for value, symbol in zip(values, symbols):
        while number >= value:
            result += symbol
            number -= value
    return result


def polygonize_mask(mask, dmr_ds):
    """Polygons of the True cells of a boolean mask on the grid of ``dmr_ds``, as one geometry.

    buffer(0) repairs the touching rings that GDAL polygonize produces.
    """
    raster = gdal.GetDriverByName("MEM").Create("", dmr_ds.RasterXSize, dmr_ds.RasterYSize, 1, gdal.GDT_Byte)
    raster.SetGeoTransform(dmr_ds.GetGeoTransform())
    raster.SetProjection(dmr_ds.GetProjection())
    raster.GetRasterBand(1).WriteArray(mask.astype(np.uint8))

    vectors = ogr.GetDriverByName("Memory").CreateDataSource("")
    polygons = vectors.CreateLayer("", raster.GetSpatialRef(), ogr.wkbPolygon)
    polygons.CreateField(ogr.FieldDefn("v", ogr.OFTInteger))
    gdal.Polygonize(raster.GetRasterBand(1), None, polygons, 0)

    true_cells = []
    for polygon in polygons:
        if polygon.GetField("v") == 1:
            true_cells.append(QgsGeometry.fromWkt(polygon.GetGeometryRef().ExportToWkt()))
    return union_geometries(true_cells).buffer(0, 2)


def igr_union(ig_layer, symbols):
    """Union of the IG rajóny with the given symbols; empty when the territory has no IG map."""
    if ig_layer is None:
        return QgsGeometry()
    rajony = [feature.geometry() for feature in ig_layer.getFeatures() if feature["rajon_symb"] in symbols]
    return union_geometries(rajony)


# ------------------------------------------------------------ inputs shared by several stages
def read_dmr_in_bpv():
    """DMR 10 m: the open dataset (grid for rasterised masks) and heights in m Bpv, NoData -9999.

    The DMR holds ETRS89 ellipsoidal heights; bpv_offset() converts them to Bpv.
    """
    dmr_ds = gdal.Open(os.path.join(RAST, "dmr_10m.tif"))
    heights = dmr_ds.ReadAsArray().astype(float)
    no_data = heights < -9000
    bpv_heights = np.where(no_data, -9999, heights - bpv_offset())
    return dmr_ds, bpv_heights


def optional_igr_layer():
    """IG rajóny 1 : 50 000 (igr50), or None when the GeoPackage has none for this territory."""
    if QgsVectorLayer(GPKG + "|layername=igr50", "x", "ogr").isValid():
        return gpkg_layer("igr50")
    return None


def streams_near(obvod):
    """Union of the OSM water lines within 50 m of the obvod."""
    near_obvod = obvod.buffer(50, 2)
    lines = [feature.geometry() for feature in gpkg_layer("osm_water_l").getFeatures()
             if feature.geometry().intersects(near_obvod)]
    return union_geometries(lines)


@dataclass
class Locality:
    name: object             # str, or NULL for an unnamed OSM point
    x: float
    y: float
    geometry: QgsGeometry


def make_toponym_namer(obvod):
    """Function ``toponym(geometry, fallback)`` naming an element after the nearest OSM locality.

    Localities: OSM places of type locality / hamlet within 300 m of the obvod (names to be checked on
    ZM SR 1 : 10 000). A repeated name gets a Roman numeral (Letohrádky, Letohrádky II, ...). The counter is
    shared by every call, so the order of the calls decides the numbering. ``fallback`` is returned when the
    territory has no localities at all.
    """
    localities = []
    for place in gpkg_layer("osm_places").getFeatures():
        if place["type"] in ("locality", "hamlet") and place.geometry().distance(obvod) < 300:
            point = place.geometry().asPoint()
            localities.append(Locality(place["name"], point.x(), point.y(), place.geometry()))
    times_used = {}

    def squared_distance(locality, centre):
        return (locality.x - centre.x()) ** 2 + (locality.y - centre.y()) ** 2

    def toponym(geometry, fallback):
        if not localities:
            return fallback
        centre = geometry.pointOnSurface().asPoint()
        nearest = min(localities, key=lambda locality: squared_distance(locality, centre))
        # a locality > 500 m from the obvod is probably outside Slovakia; with the 300 m filter above this
        # cannot happen, the check is kept from the original rule
        if nearest.geometry.distance(obvod) > 500 or not nearest.name:
            return "neznámy názov"
        times_used[nearest.name] = times_used.get(nearest.name, 0) + 1
        if times_used[nearest.name] == 1:
            return nearest.name
        return "%s %s" % (nearest.name, roman(times_used[nearest.name]))

    return toponym


# ------------------------------------------------------------ stage 1: power lines and proposed road
def build_power_line_layer(obvod):
    """Layer el_vedenie: ZBGIS power line polygons within 300 m of the obvod (not cut at its edge)."""
    source = QgsVectorLayer(ZBGIS_GPKG + "|layername=el_vedenie", "e", "ogr")
    power_lines = union_geometries([feature.geometry() for feature in source.getFeatures()])
    power_lines = power_lines.intersection(obvod.buffer(300, 2))

    layer = memory_layer("MultiPolygon", "el_vedenie", [("popis", "string")])
    add_feature(layer, power_lines, ["elektrické vedenie (ZBGIS)"])
    save(layer, "el_vedenie")
    return power_lines


def proposed_road_geometry(proposed_ref):
    """OSM roads highway=proposed whose ref starts with ``proposed_ref`` (e.g. R6); empty without a ref."""
    if not proposed_ref:
        return QgsGeometry()
    roads = []
    for road in gpkg_layer("osm_roads").getFeatures():
        if road["type"] != "proposed":
            continue
        if (road["ref"] or "").startswith(proposed_ref):
            roads.append(road.geometry())
    return union_geometries(roads)


def build_proposed_road_layer(obvod, proposed_ref):
    """Layer r6_navrh (empty when there is no proposed road); returns the road geometry."""
    road = proposed_road_geometry(proposed_ref)
    layer = memory_layer("MultiLineString", "r6_navrh", [("nazov", "string"), ("dlzka_v_obvode_m", "double")])
    if not road.isEmpty():
        name = cfg("navrhovana_cesta.nazov", proposed_ref)
        add_feature(layer, road, ["%s (navrhovaná, trasa podľa OSM)" % name, road.intersection(obvod).length()])
    save(layer, "r6_navrh")
    return road


def build_power_line_and_road_layers(obvod, proposed_ref):
    """Return both corridor geometries for measure OP 3 and windbreak clearances."""
    power_lines = build_power_line_layer(obvod)
    road = build_proposed_road_layer(obvod, proposed_ref)
    road_in_obvod_m = round(road.intersection(obvod).length()) if not road.isEmpty() else 0
    power_lines_ha = round(power_lines.intersection(obvod).area() / 1e4, 2)
    print("proposed road in obvod m", road_in_obvod_m, "el ha", power_lines_ha)
    return power_lines, road


# ------------------------------------------------------------ stage 2: PPV units
def ppv_rule_area(rule, obvod, ig_layer, stream_lines, bpv_array, dmr_ds):
    """Area a PPV rule asks for, before the areas of the earlier rules are removed.

    niva: IG floodplain rajóny (default Fh, P) and 15 m along streams; ig_rajony: the listed IG rajóny;
    nad / pod: above / below rule["vyska"] m Bpv; any other rule: the whole obvod.
    """
    kind = rule["pravidlo"]
    if kind == "niva":
        floodplain = igr_union(ig_layer, rule.get("ig_rajony", ["Fh", "P"]))
        return union_geometries([floodplain, stream_lines.buffer(15, 4)])
    if kind == "ig_rajony":
        return igr_union(ig_layer, rule["ig_rajony"])
    if kind == "nad":
        return polygonize_mask(bpv_array > rule["vyska"], dmr_ds)
    if kind == "pod":
        has_height = bpv_array > -9000
        return polygonize_mask(has_height & (bpv_array < rule["vyska"]), dmr_ds)
    return obvod


def build_ppv_layer(obvod, ig_layer, stream_lines, bpv_array, dmr_ds):
    """Layer ppv and data/ppv_classes.json; returns the limestone area (used for biocentre descriptions).

    The rules (sites/*.yaml, ppv) are applied in order; each takes only what the earlier ones left.
    Limestone: units of rules with vapence: true and all ig_rajony units.
    """
    rules = ppv_rules()
    taken = QgsGeometry()            # area already assigned to earlier rules
    limestone = QgsGeometry()
    unit_areas = []                  # (rule, area) in rule order
    for rule in rules:
        area = ppv_rule_area(rule, obvod, ig_layer, stream_lines, bpv_array, dmr_ds)
        if not area.isEmpty():
            area = area.intersection(obvod)
        if not taken.isEmpty() and not area.isEmpty():
            area = area.difference(taken)
        if rule.get("vapence") or rule["pravidlo"] == "ig_rajony":
            limestone = union_geometries([limestone, area])
        unit_areas.append((rule, area))
        if not area.isEmpty():
            taken = union_geometries([taken, area])

    layer = memory_layer("MultiPolygon", "ppv", [("kod", "string"), ("jednotka", "string"), ("vymera_ha", "double")])
    for rule, area in unit_areas:
        if not area.isEmpty():
            add_feature(layer, area, [rule["kod"], rule["nazov"], area.area() / 1e4])
    save(layer, "ppv")

    ppv_classes = {}
    for rule in rules:
        ppv_classes[rule["kod"]] = (rule["nazov"], rule["farba"])
    with open(os.path.join(ROOT, "data", "ppv_classes.json"), "w", encoding="utf8") as file:
        json.dump(ppv_classes, file, ensure_ascii=False)
    print("PPV", {feature["kod"]: round(feature["vymera_ha"], 1) for feature in layer.getFeatures()})
    return limestone


# ------------------------------------------------------------ stage 3: forest – biocentres and the forest complex
def forest_patches(obvod):
    """Forest and NDV patches (VM1 5, 6) larger than 1 ha, largest first.

    The forest is closed by +12 / −12 m: patches less than 24 m apart become one element.
    The contour is simplified first (see FOREST_SIMPLIFY_M, ARC-012).
    """
    forest = vm1_union(5, 6).simplify(FOREST_SIMPLIFY_M).buffer(0, 2)
    closed = forest.buffer(12, 4).buffer(-12, 4).intersection(obvod)
    if closed.isEmpty() and not forest.isEmpty():
        raise RuntimeError("forest closing returned an empty geometry for a non-empty VM1 5/6 input")
    patches = [patch for patch in geometry_parts(closed) if patch.area() > 1.0e4]
    patches.sort(key=lambda patch: -patch.area())
    return patches


def forest_complex_settings(largest_patch, ruses_abbr):
    """kod, nazov, stav of the regional forest complex, or None when there is none.

    From sites/*.yaml (muses.lesny_komplex); otherwise a provisional RÚSES element when the largest patch is
    larger than muses.lesny_komplex_od_ha (default 100 ha) – its code and extent need checking in RÚSES.
    """
    settings = cfg("muses.lesny_komplex")
    if settings:
        return settings
    if largest_patch is None:
        return None
    if largest_patch.area() <= cfg("muses.lesny_komplex_od_ha", 100) * 1e4:
        return None
    return {
        "kod": "RBk L",
        "nazov": "lesný komplex (prvok RÚSES – kód a vymedzenie overiť)",
        "stav": "regionálny prvok ÚSES (%s) – existujúci, funkčný; vymedzený orientačne celým lesným komplexom"
                " v obvode" % ruses_abbr,
    }


def add_forest_complex(biocorridors, patch, settings, ruses_abbr):
    """The forest complex as a terrestrial biocorridor; its length is the long side of the patch."""
    default_state = ("regionálny biokoridor terestrický (%s) – existujúci, funkčný; trasa v obvode orientačná"
                     % ruses_abbr)
    state = settings.get("stav", default_state)
    add_feature(biocorridors, patch, [settings["kod"], settings["nazov"], state,
                                      longest_side(patch), None, patch.area() / 1e4])


def widen_to_minimum_size(patch, open_land):
    """Patch widened on adjacent open land in 5 m steps (at most 80 m) until it has 3 ha."""
    widened = patch
    distance = 5
    while widened.area() < MIN_BIOCENTRE_M2 and distance <= 80:
        widened = patch.combine(patch.buffer(distance, 4).intersection(open_land))
        distance += 5
    return widened


def biocentre_description(patch, limestone):
    """Text of the popis field: limestone crag when more than 40 % of the patch lies on limestone."""
    # TODO (FIX-3.8): generate description from PPV rules (dreviny) instead of hardcoded text
    limestone_share = patch.intersection(limestone).area() / patch.area()
    if limestone_share > 0.4:
        return "lesík a NDV na vápencovom bradle"
    return "lesík a NDV (dub, hrab, buk), lesné lemy"


def add_biocentres(biocentres, patches, obvod, limestone, toponym):
    """Local biocentres MBc 1, 2, ... from the forest patches; patches < 3 ha are widened on open land.

    Names: sites/*.yaml (muses.mbc_nazvy, checked on ZM SR 1 : 10 000), otherwise the nearest OSM locality.
    """
    open_land = vm1_union(1, 2, 3, 18).intersection(obvod)      # arable, TTP, gardens, other
    name_overrides = cfg("muses.mbc_nazvy") or {}
    for number, patch in enumerate(patches, 1):
        code = "MBc %d" % number
        if patch.area() < MIN_BIOCENTRE_M2:
            geometry = widen_to_minimum_size(patch, open_land)
            state = "existujúce – čiastočne funkčné, navrhované rozšírenie na 3 ha"
        else:
            geometry = patch
            state = "existujúce – funkčné"
        # toponym() runs even for an overridden name: it advances the counter of repeated names
        osm_name = toponym(patch, "lokalita %d" % number)
        name = name_overrides.get(code, osm_name)
        add_feature(biocentres, geometry, [code, name, state, geometry.area() / 1e4,
                                           biocentre_description(patch, limestone)])


# ------------------------------------------------------------ stage 4: streams – hydric biocorridors
@dataclass
class StreamCorridor:
    name: str
    code: str
    state: str
    half_width: float        # m on each side of the stream axis


def named_stream_lengths(obvod, osm_water):
    """Length in the obvod (m) of every named river, stream and canal, in OSM feature order."""
    lengths = {}
    for line in osm_water.getFeatures():
        if not line["name"] or line["type"] not in ("river", "stream", "canal"):
            continue
        if not line.geometry().intersects(obvod):
            continue
        lengths[line["name"]] = lengths.get(line["name"], 0) + line.geometry().intersection(obvod).length()
    return lengths


def named_stream_corridors(obvod, osm_water):
    """Hydric biocorridors along named streams.

    From sites/*.yaml (muses.toky: nazov, kod, stav, pol_sirka); by default every named stream with at least
    500 m in the obvod, longest first, coded MBk 1, 2, ..., 30 m wide.
    """
    configured = cfg("muses.toky")
    if configured is not None:
        corridors = []
        for stream in configured:
            corridors.append(StreamCorridor(stream["nazov"], stream["kod"], stream.get("stav", DEFAULT_STREAM_STATE),
                                            stream.get("pol_sirka", 15)))
        return corridors

    lengths = named_stream_lengths(obvod, osm_water)
    longest_first = sorted(lengths.items(), key=lambda item: -item[1])
    corridors = []
    for name, length in longest_first:
        if length >= 500:
            corridors.append(StreamCorridor(name, "MBk %d" % (len(corridors) + 1), DEFAULT_STREAM_STATE, 15))
    return corridors


def add_named_stream_corridors(biocorridors, corridors, obvod, osm_water):
    """Buffer of each named stream (axis within 20 m of the obvod) by its half width, cut to the obvod."""
    near_obvod = obvod.buffer(20, 4)
    for corridor in corridors:
        lines = [feature.geometry() for feature in osm_water.getFeatures() if feature["name"] == corridor.name]
        axis = union_geometries(lines).intersection(near_obvod)
        if axis.isEmpty():
            continue
        polygon = axis.buffer(corridor.half_width, 4).intersection(obvod)
        add_feature(biocorridors, polygon, [corridor.code, corridor.name, corridor.state,
                                            axis.intersection(obvod).length(), 2 * corridor.half_width,
                                            polygon.area() / 1e4])


def add_unnamed_stream_corridors(biocorridors, first_number, obvod, osm_water, toponym):
    """Proposed MBk, 20 m wide, along unnamed streams, ditches and drains of at least 800 m, longest first.

    A stream is skipped when less than half of its strip remains outside the corridors already designed.
    """
    designed = union_geometries([feature.geometry() for feature in biocorridors.getFeatures()])
    lines = []
    for line in osm_water.getFeatures():
        if not line["name"] and line["type"] in ("stream", "ditch", "drain"):
            lines.append(line.geometry())
    unnamed_streams = union_geometries(lines).intersection(obvod).mergeLines()

    number = first_number
    for stream in sorted(geometry_parts(unnamed_streams), key=lambda part: -part.length()):
        if stream.length() < 800:
            continue
        strip = stream.buffer(10, 4)
        polygon = strip.intersection(obvod).difference(designed)
        if polygon.area() < 0.5 * strip.area():
            continue
        code = "MBk %d" % number
        name = "bezmenný prítok – " + toponym(stream, code)
        add_feature(biocorridors, polygon, [code, name,
                                            "miestny biokoridor hydrický – navrhovaný (doplnenie brehových porastov)",
                                            stream.length(), 20, polygon.area() / 1e4])
        number += 1


def build_biocentres_and_biocorridors(obvod, limestone, toponym, ruses_abbr):
    """Layers biocentra and biokoridory.

    The largest forest patch may be the regional forest complex (stored as a biocorridor); the other
    patches become local biocentres. Biocorridors follow named streams and long unnamed ones.
    """
    biocentres = memory_layer("MultiPolygon", "biocentra", [
        ("kod", "string"), ("nazov", "string"), ("stav", "string"), ("vymera_ha", "double"), ("popis", "string")])
    biocorridors = memory_layer("MultiPolygon", "biokoridory", [
        ("kod", "string"), ("nazov", "string"), ("stav", "string"),
        ("dlzka_m", "double"), ("sirka_m", "double"), ("vymera_ha", "double")])

    patches = forest_patches(obvod)
    largest_patch = patches[0] if patches else None
    complex_settings = forest_complex_settings(largest_patch, ruses_abbr)
    if complex_settings and patches:
        add_forest_complex(biocorridors, patches[0], complex_settings, ruses_abbr)
        patches = patches[1:]
    add_biocentres(biocentres, patches, obvod, limestone, toponym)
    print("biocentres", [(f["kod"], f["nazov"], round(f["vymera_ha"], 1)) for f in biocentres.getFeatures()])

    osm_water = gpkg_layer("osm_water_l")
    corridors = named_stream_corridors(obvod, osm_water)
    add_named_stream_corridors(biocorridors, corridors, obvod, osm_water)
    numbered = [corridor for corridor in corridors if corridor.code.startswith("MBk")]
    add_unnamed_stream_corridors(biocorridors, len(numbered) + 1, obvod, osm_water, toponym)
    print("biocorridors", [(f["kod"], round(f["dlzka_m"] or 0), round(f["vymera_ha"], 1))
                           for f in biocorridors.getFeatures()])

    save(biocentres, "biocentra")
    save(biocorridors, "biokoridory")
    return biocentres, biocorridors


# ------------------------------------------------------------ stage 5: interaction elements (IP)
def add_existing_hedgerows(ip, obvod, number):
    """Existing linear NDV (VM1 7: tree rows, hedgerows with trees) with a long side of at least 100 m.

    Largest first; returns the next free IP number.
    """
    linear_ndv = vm1_union(7).buffer(25, 2).buffer(-25, 2).intersection(obvod)
    for part in sorted(geometry_parts(linear_ndv), key=lambda part: -part.area()):
        length = longest_side(part)
        if length < 100:
            continue
        add_feature(ip, part, ["IP %d" % number, "líniová NDV (stromoradie, medza s drevinami)", "existujúci",
                               part.area() / 1e4, length])
        number += 1
    return number


def arable_on_slopes(arable, dmr_ds):
    """Arable land on slopes > 7° in blocks larger than 2 ha (slope mask closed by 10 m)."""
    slopes = gdal.Open(os.path.join(RAST, "sklon_deg.tif")).ReadAsArray()
    steep = polygonize_mask(slopes > 7, dmr_ds).buffer(10, 2).buffer(-10, 2)
    blocks = [block for block in geometry_parts(arable.intersection(steep)) if block.area() > 2e4]
    return union_geometries(blocks)


def write_bpv_raster(path, bpv_array, dmr_ds):
    """GeoTIFF of the heights in Bpv on the grid of ``dmr_ds``, NoData -9999."""
    raster = gdal.GetDriverByName("GTiff").Create(path, dmr_ds.RasterXSize, dmr_ds.RasterYSize, 1, gdal.GDT_Float32)
    raster.SetGeoTransform(dmr_ds.GetGeoTransform())
    raster.SetProjection(dmr_ds.GetProjection())
    raster.GetRasterBand(1).WriteArray(bpv_array)
    raster.GetRasterBand(1).SetNoDataValue(-9999)
    raster = None    # closes and flushes the file before gdal:contour reads it


def contour_lines(bpv_path):
    """Contour lines every 15 m of height (temporary layer)."""
    result = processing.run("gdal:contour", {"INPUT": bpv_path, "BAND": 1, "INTERVAL": 15,
                                             "FIELD_NAME": "ELEV", "OUTPUT": "TEMPORARY_OUTPUT"})
    return QgsVectorLayer(result["OUTPUT"], "c", "ogr")


def add_contour_strips(ip, axes, contours, arable_steep, obvod, muses_elements, number):
    """Proposed anti-erosion strips along contours (grass with trees, 10 m) on arable slopes > 7°.

    Contour pieces of at least 150 m, 5 m inside the arable blocks and 5 m away from MÚSES elements.
    Returns the next free IP number.
    """
    inside_blocks = arable_steep.buffer(-5, 2)
    near_elements = muses_elements.buffer(5, 2)
    for contour in contours.getFeatures():
        line = contour.geometry().simplify(5).intersection(inside_blocks).difference(near_elements)
        for part in geometry_parts(line):
            if part.type() != QgsWkbTypes.LineGeometry or part.length() < 150:
                continue
            strip = part.buffer(5, 2).intersection(obvod)
            add_feature(ip, strip, ["IP %d" % number,
                                    "líniový – navrhovaný protierózny pás po vrstevnici (trávnatý pás s drevinami, š. 10 m)",
                                    "navrhovaný", strip.area() / 1e4, part.length()])
            add_feature(axes, part, ["IP %d" % number, "navrhovaný", part.length()])
            number += 1
    return number


def add_field_road_alleys(ip, axes, obvod, muses_elements, number):
    """Proposed alleys (6 m) along field roads of at least 300 m lying mostly (70 %) in open land.

    Alleys smaller than 1000 m² after removing MÚSES elements are skipped. Returns the next free IP number.
    """
    road_lines = [road.geometry() for road in gpkg_layer("osm_roads").getFeatures()
                  if road["type"] in ("track", "unclassified")]
    field_roads = union_geometries(road_lines).intersection(obvod).mergeLines()
    open_land = vm1_union(1, 2, 3).intersection(obvod).buffer(5, 2)
    for road in geometry_parts(field_roads):
        if road.length() < 300:
            continue
        if road.intersection(open_land).length() < 0.7 * road.length():
            continue
        alley = road.buffer(3, 2).intersection(obvod).difference(muses_elements)
        if alley.area() < 1000:
            continue
        add_feature(ip, alley, ["IP %d" % number,
                                "líniový – navrhovaná aleja pozdĺž poľnej cesty (ovocné a pôvodné dreviny, š. 6 m)",
                                "navrhovaná aleja", alley.area() / 1e4, road.length()])
        add_feature(axes, road, ["IP %d" % number, "navrhovaná aleja", road.length()])
        number += 1
    return number


def build_interaction_elements(obvod, muses_elements, bpv_array, dmr_ds):
    """Layers interakcne and ip_osi: existing hedgerows, contour strips and alleys, numbered IP 1, 2, ...

    ``muses_elements``: union of biocentres and biocorridors; new elements are not placed on them.
    Keep the layers in memory until the measures and optional windbreaks have been placed.
    """
    ip = memory_layer("MultiPolygon", "interakcne", [
        ("kod", "string"), ("typ", "string"), ("stav", "string"), ("vymera_ha", "double"), ("dlzka_m", "double")])
    axes = memory_layer("MultiLineString", "ip_osi", [("kod", "string"), ("stav", "string"), ("dlzka_m", "double")])

    after_hedgerows = add_existing_hedgerows(ip, obvod, 1)

    arable = vm1_union(1).intersection(obvod)
    arable_steep = arable_on_slopes(arable, dmr_ds)
    print("arable on slopes > 7 deg (ha)", round(arable_steep.area() / 1e4, 1), "of", round(arable.area() / 1e4, 1))

    bpv_path = os.path.join(RAST, "dmr_bpv_10m_design.tif")
    write_bpv_raster(bpv_path, bpv_array, dmr_ds)
    contours = contour_lines(bpv_path)
    after_strips = add_contour_strips(ip, axes, contours, arable_steep, obvod, muses_elements, after_hedgerows)
    after_alleys = add_field_road_alleys(ip, axes, obvod, muses_elements, after_strips)

    print("IP existing", after_hedgerows - 1,
          "contour strips", after_strips - after_hedgerows, "km", total_length_km(axes, "navrhovaný"),
          "alleys", after_alleys - after_strips, "km", total_length_km(axes, "navrhovaná aleja"))
    return ip, axes, after_alleys, arable, arable_steep


# ------------------------------------------------------------ stage 6: measures OP 1–6
def stream_protection_strip(stream_lines, obvod, arable, muses_elements):
    """OP 1: grass strip 3–13 m from the stream axis on arable land, pieces larger than 300 m²."""
    streams = stream_lines.intersection(obvod)
    ring = streams.buffer(13, 4).difference(streams.buffer(3, 4))
    strip = ring.intersection(arable).difference(muses_elements)
    pieces = [piece for piece in geometry_parts(strip) if piece.area() > 300]
    return union_geometries(pieces)


def farmyard_isolation_belt(obvod, muses_elements):
    """OP 2: belt 1–15 m around farmyards and industrial areas (VM1 12, OSM landuse within 5 m)."""
    built_up_parts = [vm1_union(12)]
    for landuse in gpkg_layer("osm_landuse").getFeatures():
        if landuse["type"] in ("industrial", "farmyard") and landuse.geometry().distance(obvod) < 5:
            built_up_parts.append(landuse.geometry())
    built_up = union_geometries(built_up_parts)
    if built_up.isEmpty():
        return QgsGeometry()
    belt = built_up.buffer(15, 4).difference(built_up.buffer(1, 2))
    return belt.intersection(obvod).difference(muses_elements)


def proposed_road_belt(road, obvod, muses_elements):
    """OP 3: belt 20–40 m from the proposed road axis, outside MÚSES elements, built-up land and roads."""
    if road.isEmpty():
        return QgsGeometry()
    belt = road.buffer(40, 4).difference(road.buffer(20, 4))
    belt = belt.intersection(obvod).difference(muses_elements)
    return belt.difference(vm1_union(11, 15, 16))


def landslide_areas(obvod):
    """OP 4: landslides of the geological map 1 : 50 000 (in_tl = 'z')."""
    landslides = [feature.geometry() for feature in gpkg_layer("geologia50").getFeatures() if feature["in_tl"] == "z"]
    return union_geometries(landslides).intersection(obvod)


def steep_arable_land(arable):
    """OP 6: arable land on slopes > 12° (5th BPEJ digit 6–9), pieces larger than 1000 m²."""
    steep_soils = [feature.geometry() for feature in gpkg_layer("bpej").getFeatures() if feature["BPEJ"][4] in "6789"]
    steep_arable = union_geometries(steep_soils).intersection(arable)
    pieces = [piece for piece in geometry_parts(steep_arable) if piece.area() > 1000]
    return union_geometries(pieces)


def add_measure(measures, code, description, geometry):
    """Add a measure with its area when its geometry is not empty."""
    if geometry.isEmpty():
        return
    add_feature(measures, geometry, [code, description, geometry.area() / 1e4, None])


def build_measures(obvod, muses_elements, stream_lines, ip, arable, arable_steep, road, proposed_ref):
    """Layer opatrenia: measures OP 1–6 in code order.

    OP 5 (erosion-control farming on slopes > 7°) stores the area covered by proposed contour strips in
    vymera_ha and the whole block area in vymera_bloku_ha.
    """
    measures = memory_layer("MultiPolygon", "opatrenia", [
        ("kod", "string"), ("typ", "string"), ("vymera_ha", "double"), ("vymera_bloku_ha", "double")])

    add_measure(measures, "OP 1", "ochranný trávnatý pás pozdĺž vodných tokov na ornej pôde (š. 10 m)",
                stream_protection_strip(stream_lines, obvod, arable, muses_elements))
    add_measure(measures, "OP 2", "izolačná zeleň okolo hospodárskeho dvora / areálu",
                farmyard_isolation_belt(obvod, muses_elements))
    add_measure(measures, "OP 3",
                "izolačná a sprievodná zeleň pozdĺž navrhovanej %s (pás š. 20 m za cestným telesom)" % proposed_ref,
                proposed_road_belt(road, obvod, muses_elements))
    add_measure(measures, "OP 4", "zosuvné územia – ponechať TTP a les, nerozorávať, zachytiť povrchový odtok",
                landslide_areas(obvod))

    if not arable_steep.isEmpty():
        strips = union_geometries([feature.geometry() for feature in ip.getFeatures() if feature["stav"] == "navrhovaný"])
        covered_by_strips = arable_steep.intersection(strips)
        add_feature(measures, arable_steep, [
            "OP 5",
            "protierózna organizácia ornej pôdy na svahoch > 7° (pásové striedanie plodín, vrstevnicové obrábanie)",
            covered_by_strips.area() / 1e4, arable_steep.area() / 1e4])

    add_measure(measures, "OP 6", "zatrávnenie ornej pôdy na svahoch > 12° (5. číslica BPEJ 6 – 9)",
                steep_arable_land(arable))

    save(measures, "opatrenia")
    print("OP", [(feature["kod"], round(feature["vymera_ha"], 2)) for feature in measures.getFeatures()])
    return measures


def add_windbreaks(ip, axes, number, obvod, arable, muses_elements, measures, power_lines, road, wind, rose):
    """Place belts after the other IPs and measures so all of them take precedence."""
    exposed = windbreaks.exposed_land(arable, gpkg_layer("veterna_erozia"), wind)
    if not exposed.isEmpty():
        elements = [muses_elements] + [f.geometry() for layer in (ip, measures) for f in layer.getFeatures()]
        excluded = windbreaks.obstacles(exposed, gpkg_layer, elements, power_lines, road)
        north = QgsBearingUtils.bearingTrueNorth(CRS, QgsProject.instance().transformContext(),
                                                obvod.boundingBox().center())
        direction = ("os vetra ERA5 " + bearings(rose.direction) if rose else "vietor z %g°" % wind.smer_vetra_deg)
        description = "vetrolam s krovinným podrastom (šírka %g m, %s, rozstup %g m)" % (
            wind.sirka_m, direction, wind.rozstup_m)
        for axis, belt in windbreaks.strips(exposed, excluded, wind, north):
            code = "IP %d" % number
            add_feature(ip, belt, [code, description, windbreaks.STATUS, belt.area() / 1e4, axis.length()])
            add_feature(axes, axis, [code, windbreaks.STATUS, axis.length()])
            number += 1
    belts = [f for f in ip.getFeatures() if f["stav"] == windbreaks.STATUS]
    print("exposed arable %.2f ha, windbreaks %d, %.2f km, %.3f ha" % (
        0 if exposed.isEmpty() else exposed.area() / 1e4, len(belts),
        sum(f["dlzka_m"] for f in belts) / 1000, sum(f["vymera_ha"] for f in belts)))


# ------------------------------------------------------------ stage 7: balance table
def balance_rows(biocentres, biocorridors, ip, measures):
    """Rows of bilancia_prvkov_MUSES.csv: biocentres, biocorridors, interaction elements, measures."""
    rows = []
    for element in biocentres.getFeatures():
        rows.append([element["kod"], "biocentrum – " + element["nazov"], element["stav"], "",
                     round(element["vymera_ha"], 2), ""])
    for element in biocorridors.getFeatures():
        rows.append([element["kod"], "biokoridor – " + element["nazov"], element["stav"],
                     round(element["dlzka_m"] or 0), round(element["vymera_ha"], 2), ""])
    for element in ip.getFeatures():
        rows.append([element["kod"], element["typ"], element["stav"], round(element["dlzka_m"]),
                     round(element["vymera_ha"], 3), ""])
    for measure in measures.getFeatures():
        block_ha = round(measure["vymera_bloku_ha"], 2) if measure["vymera_bloku_ha"] else ""
        rows.append([measure["kod"], measure["typ"], "navrhované", "", round(measure["vymera_ha"], 2), block_ha])
    return rows


def write_muses_balance(biocentres, biocorridors, ip, measures):
    """bilancia_prvkov_MUSES.csv: all MÚSES elements and measures with length and area."""
    header = ["kód", "prvok / typ", "stav", "dĺžka (m)", "výmera prvku / opatrenia (ha)", "výmera bloku (ha)"]
    rows = balance_rows(biocentres, biocorridors, ip, measures)
    write_semicolon_csv(os.path.join(TAB, "bilancia_prvkov_MUSES.csv"), header, rows)
    print("table written")


# ------------------------------------------------------------ pipeline
def main():
    obvod = next(gpkg_layer("obvod").getFeatures()).geometry()
    wind, rose = windbreaks.resolve(cfg("muses.vetrolamy"), obvod, CRS, RAW)
    if rose:
        print("ERA5 wind axis %s, P90 %.2f m/s, R2 %.3f, belt %.2f°" % (
            bearings(rose.direction), rose.p90, rose.concentration, rose.belt))
    ruses_abbr = cfg("ruses.skratka", "RÚSES")
    proposed_ref = cfg("navrhovana_cesta.ref")
    dmr_ds, bpv_array = read_dmr_in_bpv()
    ig_layer = optional_igr_layer()
    stream_lines = streams_near(obvod)
    toponym = make_toponym_namer(obvod)

    power_lines, road = build_power_line_and_road_layers(obvod, proposed_ref)
    limestone = build_ppv_layer(obvod, ig_layer, stream_lines, bpv_array, dmr_ds)
    biocentres, biocorridors = build_biocentres_and_biocorridors(obvod, limestone, toponym, ruses_abbr)

    element_geometries = [feature.geometry() for feature in biocentres.getFeatures()]
    element_geometries += [feature.geometry() for feature in biocorridors.getFeatures()]
    muses_elements = union_geometries(element_geometries)

    ip, axes, number, arable, arable_steep = build_interaction_elements(obvod, muses_elements, bpv_array, dmr_ds)
    measures = build_measures(obvod, muses_elements, stream_lines, ip, arable, arable_steep, road, proposed_ref)
    if wind:
        add_windbreaks(ip, axes, number, obvod, arable, muses_elements, measures, power_lines, road, wind, rose)
    save(axes, "ip_osi")
    save(ip, "interakcne")
    if rose:
        write_report(rose, TAB, KU["nazov"])
    write_muses_balance(biocentres, biocorridors, ip, measures)


if __name__ == "__main__":
    main()
