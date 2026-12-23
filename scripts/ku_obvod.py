# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Step obvod_ku: when the assignment gives no shp of the obvod PPÚ, build an approximate one:
#   k. ú. boundary (INSPIRE CP WFS of ÚGKK, by the k. ú. code) minus the built-up area (OSM landuse residential, commercial,
#   industrial, retail ..., closed by 30 m, parts >= 2 ha). Result: <work>/data/obvod_z_ku.gpkg (polygons with holes).
# Only an approximation of the real obvod – for a real project use the boundary from the assignment / OÚ PLO.
import os, sys, json, urllib.parse
sys.path.insert(0, os.path.dirname(__file__))
from site_cfg import SITE, KU, ROOT, RAW, SRC_OBVOD, cfg, qgis_paths
from fetch import get, overpass_query
from qgis.core import *
QgsApplication.setPrefixPath(qgis_paths()[0], True)
app = QgsApplication([], False); app.initQgis()
import atexit; atexit.register(app.exitQgis)   # bez exitQgis() QGIS na Linuxe pri skončení padá
CRS = QgsCoordinateReferenceSystem("EPSG:5514")

if cfg("obvod_shp"):
    print("obvod_shp is set in the site file – nothing to do"); sys.exit(0)
out_ku = os.path.join(RAW, "ku_hranica.geojson")
if not os.path.exists(out_ku):
    q = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": "cp:CP.CadastralZoning",
         "outputFormat": "application/json", "srsName": "EPSG:5514", "cql_filter": "nationalCadastalZoningReference='%s'" % KU["kod"]}
    data = get("https://inspirews.skgeodesy.sk/geoserver/cp/ows?" + urllib.parse.urlencode(q), timeout=300)
    open(out_ku, "wb").write(data)
d = json.load(open(out_ku, encoding="utf8"))
if not d.get("features"):
    raise SystemExit("K. ú. s kódom %s sa vo WFS ÚGKK nenašlo – skontroluj ku.kod v sites/*.yaml" % KU["kod"])
print("k. ú.", d["features"][0]["properties"].get("label"), KU["kod"])
kl = QgsVectorLayer(out_ku, "ku", "ogr")
ku = QgsGeometry.unaryUnion([f.geometry() for f in kl.getFeatures()]).makeValid()

# built-up area from OSM landuse + buildings with buffer
out_lu = os.path.join(RAW, "osm_intravilan.json")
bb = ku.boundingBox()
tr = QgsCoordinateTransform(CRS, QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance())
r = tr.transformBoundingBox(bb)
if not os.path.exists(out_lu):
    b = "%f,%f,%f,%f" % (r.yMinimum(), r.xMinimum(), r.yMaximum(), r.xMaximum())
    ql = ('[out:json][timeout:300];(way["landuse"~"^(residential|commercial|retail|industrial|garages|construction)$"](%s);'
          'relation["landuse"~"^(residential|commercial|retail|industrial)$"](%s););out geom;' % (b, b))
    data = overpass_query(ql)   # write only after a successful download
    open(out_lu, "wb").write(data)
back = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), CRS, QgsProject.instance())
polys = []
for e in json.load(open(out_lu, encoding="utf8"))["elements"]:
    rings = [e["geometry"]] if e["type"] == "way" else [m["geometry"] for m in e.get("members", []) if m.get("role") == "outer" and m.get("geometry")]
    for g in rings:
        pts = [back.transform(QgsPointXY(p["lon"], p["lat"])) for p in g]
        if len(pts) > 3 and pts[0] == pts[-1]:
            polys.append(QgsGeometry.fromPolygonXY([pts]).makeValid())
built = QgsGeometry.unaryUnion(polys).buffer(30, 4).buffer(-30, 4).intersection(ku) if polys else QgsGeometry()
parts = [p for p in built.asGeometryCollection() if p.area() >= cfg("intravilan_min_ha", 2) * 1e4] if not built.isEmpty() else []

# Optional building clusters must use the same boundary query on first run and rerun.
building_polys = []
if cfg("intravilan_budovy", False):
    out_osm = os.path.join(RAW, "osm_budovy.json")
    if not os.path.exists(out_osm):
        bounds = "%f,%f,%f,%f" % (r.yMinimum(), r.xMinimum(), r.yMaximum(), r.xMaximum())
        data = overpass_query('[out:json][timeout:300];way["building"](%s);out geom;' % bounds)
        with open(out_osm, "wb") as stream:
            stream.write(data)
    for e in json.load(open(out_osm, encoding="utf8"))["elements"]:
        if e.get("type") != "way" or not e.get("tags", {}).get("building"): continue
        rings = [e["geometry"]] if e["type"] == "way" else []
        for g in rings:
            pts = [back.transform(QgsPointXY(p["lon"], p["lat"])) for p in g]
            if len(pts) > 3 and pts[0] == pts[-1]:
                building_polys.append(QgsGeometry.fromPolygonXY([pts]).makeValid())
    if building_polys:
        buildings = QgsGeometry.unaryUnion(building_polys).buffer(40, 4).buffer(-40, 4).intersection(ku)
        building_parts = [p for p in buildings.asGeometryCollection() if p.area() >= cfg("intravilan_min_ha", 2) * 1e4] if not buildings.isEmpty() else []
        parts.extend(building_parts)
        print("additional buildings from OSM (ha):", [round(p.area() / 1e4, 1) for p in building_parts])

# check if built-up is too small vs. number of buildings
if len(polys) + len(building_polys) > 100 and sum(p.area() for p in parts) / 1e4 < 1:
    print("WARNING: many buildings detected but small built-up area – check OSM landuse markup")

print("built-up parts excluded (ha):", [round(p.area() / 1e4, 1) for p in sorted(parts, key=lambda p: -p.area())])
obv = ku.difference(QgsGeometry.unaryUnion(parts)) if parts else ku
obv = QgsGeometry.unaryUnion([p for p in obv.asGeometryCollection() if p.area() > 1e4])   # drop slivers at the edges

lyr = QgsVectorLayer("MultiPolygon?crs=EPSG:5514&field=nazov:string", "obvod_z_ku", "memory")
f = QgsFeature(lyr.fields()); f.setGeometry(obv); f.setAttributes(["obvod PPÚ (k. ú. %s bez intravilánu, odvodené)" % KU["nazov"]])
if obv.isEmpty() or not obv.isGeosValid() or not lyr.dataProvider().addFeatures([f])[0]:
    raise RuntimeError("Cannot create the project boundary")
o = QgsVectorFileWriter.SaveVectorOptions(); o.driverName = "GPKG"; o.layerName = "obvod_z_ku"
err = QgsVectorFileWriter.writeAsVectorFormatV3(lyr, SRC_OBVOD, QgsProject.instance().transformContext(), o)
if err[0] != 0:
    raise RuntimeError(str(err))
print("saved", SRC_OBVOD, err[0], "k. ú. %.1f ha, obvod %.1f ha" % (ku.area() / 1e4, obv.area() / 1e4))
