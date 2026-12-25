# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Step 0: obvod PPÚ from the assignment shp, excluded areas (enclaves, intravilán), separate parts, tab. 1 numbers.
# The shp may contain polygons (holes = excluded areas) or boundary lines (polygonized first).
import csv
from common import *
from build_helpers import add_feature, boundary_parts

src = QgsVectorLayer(SRC_OBVOD, "src", "ogr")
if not src.isValid():
    raise SystemExit("Neviem otvoriť hranicu obvodu: " + SRC_OBVOD)
if (src.crs() != CRS or src.featureCount() <= 0
        or src.geometryType() not in (Qgis.GeometryType.Polygon, Qgis.GeometryType.Line)):
    raise SystemExit("Obvod musí byť neprázdna polygónová alebo líniová vrstva v EPSG:5514.")
NAME = "Obvod PPÚ " + KU["nazov"]

if src.geometryType() == Qgis.GeometryType.Line:
    # boundary lines -> faces; the largest face is the obvod, faces touching it are excluded areas,
    # faces lying apart are separate parts of the obvod
    r = processing.run("native:polygonize", {"INPUT": src, "KEEP_FIELDS": False, "OUTPUT": "memory:"})["OUTPUT"]
    fs = sorted([f.geometry() for f in r.getFeatures()], key=lambda g: -g.area())
    if not fs:
        raise SystemExit("Z línií obvodu sa nepodarilo zostaviť žiadny polygón.")
    big = fs[0]; bb = big.buffer(1, 2)
    sep = [g for g in fs[1:] if not g.intersects(bb)]
    net = QgsGeometry.unaryUnion([big] + sep) if sep else big
else:
    net = QgsGeometry.unaryUnion([f.geometry() for f in src.getFeatures()])
outer, holes, sep = boundary_parts(net)

obv = QgsVectorLayer("MultiPolygon?crs=EPSG:5514&field=nazov:string&field=vymera_ha:double", "obvod", "memory")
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
        ["dĺžka vonkajšej hranice (m)", "%.0f" % outer.length()],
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

# Leave a usable project even if a later online data service is unavailable.
if os.environ.get("MUSES_PROJECT_LAYOUTS") == "1" and not os.path.isfile(os.path.join(ROOT, "podklady.qgz")):
    from publish_project import publish
    publish(preview=True)
