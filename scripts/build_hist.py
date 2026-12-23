# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# B_UM-7: historické využitie krajiny v období 1876 až 1884 podľa III. vojenského mapovania.
# Vstup: hist_trieda.tif s bunkou 10 m; ručne odčítané toky a sídla v historia.tok_px a historia.domy_px.
# Plochy bez značiek sa zaraďujú do ornej pôdy, okrem nečitateľných plôch (šrafy, popis), ktoré ostávajú nerozpoznané.
import csv
from osgeo import gdal, ogr
from common import *

obv = QgsGeometry.unaryUnion([f.geometry() for f in gpkg_layer("obvod").getFeatures()]).makeValid()
ds = gdal.Open(os.path.join(RAST, "hist_trieda.tif")); b = ds.GetRasterBand(1)
src = ogr.GetDriverByName("Memory").CreateDataSource("m"); lyr = src.CreateLayer("h", ds.GetSpatialRef(), ogr.wkbPolygon)
lyr.CreateField(ogr.FieldDefn("v", ogr.OFTInteger)); gdal.Polygonize(b, None, lyr, 0)
G = {1: [], 2: [], 3: [], 4: []}
for f in lyr:
    v = f.GetField("v")
    if v in G: G[v].append(QgsGeometry.fromWkt(f.GetGeometryRef().ExportToWkt()))
U = lambda gs: QgsGeometry.unaryUnion(gs) if gs else QgsGeometry()
les = U(G[1]).simplify(4).buffer(0, 2); luky = U(G[2]).simplify(4).buffer(0, 2); zast = U(G[3]).simplify(4).buffer(0, 2)
necit = U(G[4]).simplify(4).buffer(0, 2)

# main stream – centreline read from the double line of the III. VM (pixels of the 1600 px control image hist_kontrola.png)
X0, Y1, S = BBOX[0], BBOX[3], (BBOX[2] - BBOX[0]) / 1600
BV = cfg("historia.tok_px") or []
bv = QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x * S, Y1 - y * S) for x, y in BV]).buffer(5, 4) if len(BV) > 1 else QgsGeometry()   # channel ~10 m

# hamlets – houses read by eye on the III. VM (small squares are not separated by hist_detect.py)
HOUSES = cfg("historia.domy_px") or []
if HOUSES:
    hz = QgsGeometry.unaryUnion([QgsGeometry.fromPointXY(QgsPointXY(X0 + x * S, Y1 - y * S)).buffer(30, 8) for x, y in HOUSES])
    zast = zast.combine(hz) if not zast.isEmpty() else hz

# Note: VM 1 code 9 (water bodies, including modern reservoirs) is excluded here.
# Modern reservoirs (e.g. Oravská priehrada) should not appear as historical water (1876–1884).
if not BV:
    # no traced channel: present streams from VM 1 (only code 10 for waterways, not 9 for water bodies/reservoirs)
    bv = QgsGeometry.unaryUnion([f.geometry() for f in gpkg_layer("vm1").getFeatures() if f["kod"] == 10])
NEROZP = "nerozpoznané (šrafy, popis – bez čitateľných značiek)"
hv = QgsVectorLayer("MultiPolygon?crs=EPSG:5514&field=kat:string&field=vymera_ha:double", "hist_vyuzitie", "memory")
done = QgsGeometry()
def add(kat, g):
    global done
    if g.isEmpty(): return
    # makeValid: simplify().buffer() and the unions leave invalid rings; GEOS then returns an empty
    # difference and the arable remainder disappeared (12/2026: 15 of 71 sites, 0 ha arable)
    g = g.makeValid().intersection(obv)
    if not done.isEmpty(): g = g.difference(done.makeValid())
    # overlays may return a GeometryCollection (polygons plus slivers/lines); a MultiPolygon layer silently
    # rejects it, which is how the arable remainder was lost (E12): keep the polygon parts only
    if not g.isEmpty() and QgsWkbTypes.flatType(g.wkbType()) not in (QgsWkbTypes.Polygon, QgsWkbTypes.MultiPolygon):
        polys = [p for p in g.asGeometryCollection() if p.type() == QgsWkbTypes.PolygonGeometry]
        g = QgsGeometry.unaryUnion(polys) if polys else QgsGeometry()
    if g.isEmpty() or g.area() < 100: return
    g.convertToMultiType()
    f = QgsFeature(hv.fields()); f.setGeometry(g); f.setAttributes([kat, g.area() / 1e4])
    if not hv.dataProvider().addFeatures([f])[0]:
        raise RuntimeError("hist_vyuzitie: could not store %s (%s)" % (kat, QgsWkbTypes.displayString(g.wkbType())))
    done = g if done.isEmpty() else done.combine(g).makeValid()
add("vodné toky", bv)
add("zastavané plochy (domy, dvory)", zast)
add("les", les)
add("lúky a pasienky", luky)
add(NEROZP, necit)
add("orná pôda", obv)
save(hv, "hist_vyuzitie")
A = {}
for f in hv.getFeatures(): A[f["kat"]] = A.get(f["kat"], 0) + f["vymera_ha"]
print({k: round(v, 1) for k, v in A.items()}, "sum", round(sum(A.values()), 2))
if abs(sum(A.values()) - obv.area() / 1e4) > 0.01 * obv.area() / 1e4:
    print("WARNING: historical categories cover %.1f of %.1f ha of the obvod" % (sum(A.values()), obv.area() / 1e4))
# Current land use (VM 1) grouped into the historical categories for the area comparison.
cur = {}
for f in gpkg_layer("vm1").getFeatures():
    k = f["kod"]
    grp = ("orná pôda" if k == 1 else "lúky, pasienky, TTP" if k == 2 else "les, NDV" if k in (5, 6, 7) else
           "vody, mokrade" if k in (8, 9, 10) else "ostatné (zastavané, cesty, sady)")
    cur[grp] = cur.get(grp, 0) + f.geometry().area() / 1e4
hist = {"orná pôda": A.get("orná pôda", 0), "lúky, pasienky, TTP": A.get("lúky a pasienky", 0), "les, NDV": A.get("les", 0),
        "vody, mokrade": A.get("vodné toky", 0), "ostatné (zastavané, cesty, sady)": A.get("zastavané plochy (domy, dvory)", 0),
        "nerozpoznané (III. VM nečitateľná)": A.get(NEROZP, 0)}
tot = sum(cur.values())
with open(os.path.join(TAB, "B_UM7_historicke_vs_sucasne.csv"), "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh, delimiter=";")
    w.writerow(["kategória", "1876 – 1884 (ha)", "1876 – 1884 (%)", "súčasnosť (ha)", "súčasnosť (%)", "zmena (ha)"])
    for k in ["orná pôda", "lúky, pasienky, TTP", "les, NDV", "vody, mokrade", "ostatné (zastavané, cesty, sady)",
              "nerozpoznané (III. VM nečitateľná)"]:
        w.writerow([k, round(hist[k], 1), round(100 * hist[k] / tot, 1), round(cur.get(k, 0), 1), round(100 * cur.get(k, 0) / tot, 1),
                    round(cur.get(k, 0) - hist[k], 1)])
    w.writerow(["Spolu", round(sum(hist.values()), 1), 100.0, round(tot, 1), 100.0, round(tot - sum(hist.values()), 1)])
print("table written", {k: round(v, 1) for k, v in cur.items()})
