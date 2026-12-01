# B_UM-7: historical land use 1876 – 1884 from the III. military survey (ÚGKK WMS hm_III_vm -> hm3.jpg, 2 m/px)
# 1. hist_detect.py recognises the map signs (open circles = les, small bush-like signs = lúky a pasienky, solid blocks = domy)
#    and writes their density classes to data/raster/hist_trieda.tif (5 m cells, boundaries follow the extent of the signs)
# 2. main stream traced along the double line of the III. VM (not copied from the present stream network) and hamlets
#    read by eye: pixel coordinates of the 1600 px control image hist_kontrola.png in sites/*.yaml (historia.tok_px, historia.domy_px)
# 3. the rest of the obvod (blank parcels with dash-dot field boundaries) = orná pôda
import csv
from osgeo import gdal, ogr
from common import *

obv = next(gpkg_layer("obvod").getFeatures()).geometry()
ds = gdal.Open(os.path.join(RAST, "hist_trieda.tif")); b = ds.GetRasterBand(1)
src = ogr.GetDriverByName("Memory").CreateDataSource("m"); lyr = src.CreateLayer("h", ds.GetSpatialRef(), ogr.wkbPolygon)
lyr.CreateField(ogr.FieldDefn("v", ogr.OFTInteger)); gdal.Polygonize(b, None, lyr, 0)
G = {1: [], 2: [], 3: []}
for f in lyr:
    v = f.GetField("v")
    if v in G: G[v].append(QgsGeometry.fromWkt(f.GetGeometryRef().ExportToWkt()))
U = lambda gs: QgsGeometry.unaryUnion(gs) if gs else QgsGeometry()
les = U(G[1]).simplify(4).buffer(0, 2); luky = U(G[2]).simplify(4).buffer(0, 2); zast = U(G[3]).simplify(4).buffer(0, 2)

# main stream – centreline read from the double line of the III. VM (pixels of the 1600 px control image hist_kontrola.png)
X0, Y1, S = BBOX[0], BBOX[3], (BBOX[2] - BBOX[0]) / 1600
BV = cfg("historia.tok_px") or []
bv = QgsGeometry.fromPolylineXY([QgsPointXY(X0 + x * S, Y1 - y * S) for x, y in BV]).buffer(5, 4) if len(BV) > 1 else QgsGeometry()   # channel ~10 m

# hamlets – houses read by eye on the III. VM (small squares are not separated by hist_detect.py)
HOUSES = cfg("historia.domy_px") or []
if HOUSES:
    hz = QgsGeometry.unaryUnion([QgsGeometry.fromPointXY(QgsPointXY(X0 + x * S, Y1 - y * S)).buffer(30, 8) for x, y in HOUSES])
    zast = zast.combine(hz) if not zast.isEmpty() else hz
if not BV:
    # no traced channel: present streams wider than 1 m (VM 1) are taken as the historical water network
    bv = QgsGeometry.unaryUnion([f.geometry() for f in gpkg_layer("vm1").getFeatures() if f["kod"] in (9, 10)])
hv = QgsVectorLayer("MultiPolygon?crs=EPSG:5514&field=kat:string&field=vymera_ha:double", "hist_vyuzitie", "memory")
done = QgsGeometry()
def add(kat, g):
    global done
    if g.isEmpty(): return
    g = g.intersection(obv)
    if not done.isEmpty(): g = g.difference(done)
    if g.isEmpty() or g.area() < 100: return
    f = QgsFeature(hv.fields()); f.setGeometry(g); f.setAttributes([kat, g.area() / 1e4]); hv.dataProvider().addFeatures([f])
    done = g if done.isEmpty() else done.combine(g)
add("vodné toky", bv)
add("zastavané plochy (domy, dvory)", zast)
add("les", les)
add("lúky a pasienky", luky)
add("orná pôda", obv)
save(hv, "hist_vyuzitie")
A = {}
for f in hv.getFeatures(): A[f["kat"]] = A.get(f["kat"], 0) + f["vymera_ha"]
print({k: round(v, 1) for k, v in A.items()}, "sum", round(sum(A.values()), 2))

cur = {}
for f in gpkg_layer("vm1").getFeatures():
    k = f["kod"]
    grp = ("orná pôda" if k == 1 else "lúky, pasienky, TTP" if k == 2 else "les, NDV" if k in (5, 6, 7) else
           "vody, mokrade" if k in (8, 9, 10) else "ostatné (zastavané, cesty, sady)")
    cur[grp] = cur.get(grp, 0) + f.geometry().area() / 1e4
hist = {"orná pôda": A.get("orná pôda", 0), "lúky, pasienky, TTP": A.get("lúky a pasienky", 0), "les, NDV": A.get("les", 0),
        "vody, mokrade": A.get("vodné toky", 0), "ostatné (zastavané, cesty, sady)": A.get("zastavané plochy (domy, dvory)", 0)}
tot = sum(cur.values())
with open(os.path.join(TAB, "B_UM7_historicke_vs_sucasne.csv"), "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh, delimiter=";")
    w.writerow(["kategória", "1876 – 1884 (ha)", "1876 – 1884 (%)", "súčasnosť (ha)", "súčasnosť (%)", "zmena (ha)"])
    for k in ["orná pôda", "lúky, pasienky, TTP", "les, NDV", "vody, mokrade", "ostatné (zastavané, cesty, sady)"]:
        w.writerow([k, round(hist[k], 1), round(100 * hist[k] / tot, 1), round(cur.get(k, 0), 1), round(100 * cur.get(k, 0) / tot, 1),
                    round(cur.get(k, 0) - hist[k], 1)])
    w.writerow(["Spolu", round(sum(hist.values()), 1), 100.0, round(tot, 1), 100.0, round(tot - sum(hist.values()), 1)])
print("table written", {k: round(v, 1) for k, v in cur.items()})
