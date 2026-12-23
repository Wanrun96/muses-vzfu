# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Step 0: obvod PPÚ from the assignment shp, excluded areas (enclaves, intravilán), separate parts, tab. 1 numbers.
# The shp may contain polygons (holes = excluded areas) or boundary lines (polygonized first).
import csv
from common import *
from build_helpers import add_feature

src = QgsVectorLayer(SRC_OBVOD, "src", "ogr")
if not src.isValid():
    raise SystemExit("Neviem otvoriť hranicu obvodu: " + SRC_OBVOD)
NAME = "Obvod PPÚ " + KU["nazov"]

if src.geometryType() == Qgis.GeometryType.Line:
    # boundary lines -> faces; the largest face is the obvod, faces touching it are excluded areas,
    # faces lying apart are separate parts of the obvod
    r = processing.run("native:polygonize", {"INPUT": src, "KEEP_FIELDS": False, "OUTPUT": "memory:"})["OUTPUT"]
    fs = sorted([f.geometry() for f in r.getFeatures()], key=lambda g: -g.area())
    big = fs[0]; bb = big.buffer(1, 2)
    sep = [g for g in fs[1:] if not g.intersects(bb)]
    holes = [g for g in fs[1:] if g.intersects(bb)]
    net = QgsGeometry.unaryUnion([big] + sep) if sep else big
    outer = QgsGeometry.fromPolygonXY([big.asPolygon()[0]])
else:
    g = QgsGeometry.unaryUnion([f.geometry() for f in src.getFeatures()])
    polys = sorted(g.asMultiPolygon() if g.isMultipart() else [g.asPolygon()], key=lambda p: -QgsGeometry.fromPolygonXY(p).area())
    outer = QgsGeometry.fromPolygonXY([polys[0][0]])
    holes = [QgsGeometry.fromPolygonXY([ring]) for ring in polys[0][1:]]
    sep = [QgsGeometry.fromPolygonXY(p) for p in polys[1:]]
    net = g

obv = QgsVectorLayer("MultiPolygon?crs=EPSG:5514&field=nazov:string&field=vymera_ha:double", "obvod", "memory")
if net.isEmpty() or net.area() <= 0 or not net.isGeosValid():
    raise RuntimeError("Empty or invalid project boundary")
add_feature(obv, net, [NAME, net.area() / 1e4])
save(obv, "obvod")
vyl = QgsVectorLayer("Polygon?crs=EPSG:5514&field=id:int&field=vymera_ha:double&field=inside:int", "vylucene", "memory")
for i, h in enumerate(holes, 1):
    add_feature(vyl, h, [i, h.area() / 1e4, int(outer.contains(h.pointOnSurface()))])
save(vyl, "vylucene")
oc = QgsVectorLayer("Polygon?crs=EPSG:5514&field=nazov:string&field=vymera_ha:double", "obvod_cast", "memory")
for gg in sep:
    add_feature(oc, gg, ["samostatná časť obvodu PPÚ", gg.area() / 1e4])
save(oc, "obvod_cast")
c = outer.centroid().asPoint()
rows = [["ukazovateľ", "hodnota"],
        ["výmera obvodu po vonkajšej hranici (ha)", "%.2f" % (outer.area() / 1e4)],
        ["počet vylúčených plôch (enklávy)", len(holes)],
        ["výmera vylúčených plôch (ha)", "%.2f" % (sum(h.area() for h in holes) / 1e4)],
        ["počet samostatných častí obvodu", len(sep)],
        ["výmera obvodu netto (ha)", "%.2f" % (net.area() / 1e4)],
        ["dĺžka vonkajšej hranice (m)", "%.0f" % outer.constGet().exteriorRing().length()],
        ["dĺžka hranice vrátane enkláv (m)", "%.0f" % net.length()],
        ["rozsah X (S-JTSK)", "%.0f – %.0f" % (net.boundingBox().xMinimum(), net.boundingBox().xMaximum())],
        ["rozsah Y (S-JTSK)", "%.0f – %.0f" % (net.boundingBox().yMinimum(), net.boundingBox().yMaximum())],
        ["centroid", "%.0f; %.0f" % (c.x(), c.y())]]
if not sep: rows.pop(4)
with open(os.path.join(TAB, "obvod_vymery.csv.tmp"), "w", encoding="utf-8-sig", newline="") as stream:
    csv.writer(stream, delimiter=";").writerows(rows)
os.replace(os.path.join(TAB, "obvod_vymery.csv.tmp"), os.path.join(TAB, "obvod_vymery.csv"))
for r in rows: print(*r, sep=" | ")
print("holes ha", [round(h.area() / 1e4, 3) for h in holes], "separate parts ha", [round(g.area() / 1e4, 3) for g in sep])
tr = QgsCoordinateTransform(CRS, QgsCoordinateReferenceSystem("EPSG:4326"), QgsProject.instance())
print("centroid WGS84", tr.transform(c))
