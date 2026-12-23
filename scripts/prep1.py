# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Import vstupných vrstiev GeoJSON a údajov OSM do GeoPackage.
import json
from common import *

# Prázdne alebo chýbajúce vstupné vrstvy sa vynechávajú.
for n in ["bpej", "veterna_erozia", "lpis", "geologia50", "geologia50_linie", "igr50", "hg50_vrchny", "kvarter", "hgr", "ig_rajon_atlas"]:
    p = os.path.join(RAW, n + ".geojson")
    if not os.path.exists(p) or not json.load(open(p, encoding="utf8")).get("features"):
        print("skip (no data)", n); continue
    l = QgsVectorLayer(p, n, "ogr")
    l = processing.run("native:fixgeometries", {"INPUT": l, "OUTPUT": "memory:"})["OUTPUT"]
    l.setCrs(CRS)
    save(l, n)

# Ak ŠGÚDŠ (ags.geology.sk) neodpovedá, geologické vrstvy chýbajú. Vytvoria sa prázdne vrstvy s očakávanou schémou,
# aby MÚSES, VZFU a mapy prebehli (bez zosuvov OP 4 a bez IG rajónov); chýbajúce vrstvy sa zapíšu do data/geologia_chyba.txt.
GEO_SCHEMA = {"geologia50": ("MultiPolygon", ["in_tl", "popis", "utv"]), "geologia50_linie": ("MultiLineString", ["popis"]),
              "igr50": ("MultiPolygon", ["rajon_symb", "rajon_nazo"]), "hgr": ("MultiPolygon", ["hgr", "utp"])}
_missing_geo = []
for n, (gtype, fields) in GEO_SCHEMA.items():
    if QgsVectorLayer(GPKG + "|layername=" + n, n, "ogr").isValid():
        continue
    from qgis.PyQt.QtCore import QVariant as _QV
    l = QgsVectorLayer(gtype + "?crs=EPSG:5514", n, "memory")
    l.dataProvider().addAttributes([QgsField(x, _QV.String) for x in fields]); l.updateFields()
    save(l, n); _missing_geo.append(n)
_marker = os.path.join(os.path.dirname(GPKG), "geologia_chyba.txt")
if _missing_geo:
    open(_marker, "w", encoding="utf8").write(" ".join(_missing_geo) + "\n")
    print("WARNING: geologické vrstvy chýbajú (ŠGÚDŠ nedostupné), prázdne:", ", ".join(_missing_geo))
elif os.path.exists(_marker):
    os.remove(_marker)

# katastre: simplify attributes
kd = json.load(open(os.path.join(RAW, "katastre.geojson"), encoding="utf8"))
for f in kd["features"]:
    p = f["properties"]
    f["properties"] = {"nazov": p.get("label"), "kod": p.get("nationalCadastalZoningReference")}
p = os.path.join(RAW, "katastre_s.geojson")
json.dump(kd, open(p, "w", encoding="utf8"))
l = QgsVectorLayer(p, "k", "ogr"); l.setCrs(CRS); save(l, "katastre")

# 3. OSM
osm = json.load(open(os.path.join(RAW, "osm.json"), encoding="utf8"))["elements"]
tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), CRS, QgsProject.instance())
F = ["osm_id", "kind", "type", "name", "ref"]

def mk(geomtype, name):
    l = QgsVectorLayer(geomtype + "?crs=EPSG:5514", name, "memory")
    l.dataProvider().addAttributes([QgsField(x, QVariant.String) for x in F]); l.updateFields(); return l

try:
    from qgis.PyQt.QtCore import QVariant
except Exception:
    pass
lyr = {k: mk(g, k) for k, g in [("osm_roads", "LineString"), ("osm_water_l", "LineString"), ("osm_water_a", "Polygon"),
                                 ("osm_landuse", "Polygon"), ("osm_buildings", "Polygon"), ("osm_rail", "LineString"),
                                 ("osm_power", "LineString"), ("osm_pipeline", "LineString"), ("osm_trees", "Point"),
                                 ("osm_places", "Point"), ("osm_treerow", "LineString")]}
feats = {k: [] for k in lyr}

def pts(geom):
    return [tr.transform(QgsPointXY(p["lon"], p["lat"])) for p in geom if p]

def add(k, g, t, kind, typ):
    f = QgsFeature(lyr[k].fields()); f.setGeometry(g)
    f.setAttributes([str(t.get("_id", "")), kind, typ, t.get("name", ""), t.get("ref", "")]); feats[k].append(f)

def polys_from_rel(e):
    outers = [pts(m["geometry"]) for m in e.get("members", []) if m.get("role") in ("outer", "") and m.get("geometry")]
    lines = [QgsGeometry.fromPolylineXY(o) for o in outers if len(o) > 1]
    if not lines: return None
    g = QgsGeometry.unaryUnion(lines)
    pg = QgsGeometry.polygonize([g])
    return pg if not pg.isEmpty() else None

for e in osm:
    t = dict(e.get("tags", {})); t["_id"] = e["id"]
    if e["type"] == "node":
        p = QgsGeometry.fromPointXY(tr.transform(QgsPointXY(e["lon"], e["lat"])))
        if t.get("natural") == "tree": add("osm_trees", p, t, "tree", "tree")
        elif "place" in t: add("osm_places", p, t, "place", t["place"])
        continue
    if e["type"] == "way":
        P = pts(e.get("geometry", []))
        if len(P) < 2: continue
        closed = P[0] == P[-1] and len(P) > 3
        line = QgsGeometry.fromPolylineXY(P)
        poly = QgsGeometry.fromPolygonXY([P]) if closed else None
    else:
        poly = polys_from_rel(e); line = None
        if poly is None: continue
    if "highway" in t and line: add("osm_roads", line, t, "highway", t["highway"])
    elif "railway" in t and line: add("osm_rail", line, t, "railway", t["railway"])
    elif t.get("power") == "line" and line: add("osm_power", line, t, "power", t.get("voltage", ""))     # type = voltage (V)
    elif t.get("man_made") == "pipeline" and line: add("osm_pipeline", line, t, "pipeline", t.get("substance", ""))
    elif t.get("natural") == "tree_row" and line: add("osm_treerow", line, t, "natural", "tree_row")
    elif "waterway" in t and line is not None and not poly: add("osm_water_l", line, t, "waterway", t["waterway"])
    elif "building" in t and poly: add("osm_buildings", poly, t, "building", t["building"])
    elif poly is not None:
        if t.get("natural") == "water" or t.get("waterway") == "riverbank" or t.get("landuse") in ("reservoir", "basin"):
            add("osm_water_a", poly, t, "water", t.get("water", "water"))
        elif "landuse" in t: add("osm_landuse", poly, t, "landuse", t["landuse"])
        elif "natural" in t: add("osm_landuse", poly, t, "natural", t["natural"])
        elif "leisure" in t: add("osm_landuse", poly, t, "leisure", t["leisure"])
        elif t.get("amenity") == "grave_yard": add("osm_landuse", poly, t, "landuse", "cemetery")
    elif "waterway" in t and line: add("osm_water_l", line, t, "waterway", t["waterway"])

for k, l in lyr.items():
    l.dataProvider().addFeatures(feats[k]); l.updateExtents()
    fx = processing.run("native:fixgeometries", {"INPUT": l, "OUTPUT": "memory:"})["OUTPUT"] if l.geometryType() == 2 else l
    save(fx, k)
