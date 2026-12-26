# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# B_UM-7: historické využitie krajiny v období 1876 až 1884 podľa III. vojenského mapovania.
# Vstup: hist_trieda.tif s bunkou 10 m; ručne odčítané toky a sídla v historia.tok_px a historia.domy_px.
# Ak je väčšina obvodu nečitateľná, zvyšok bez značiek nemožno považovať za ornú pôdu.
import csv
import json
from osgeo import gdal, ogr
from common import *
from build_helpers import add_feature, intersection_area, layer_geometry, union_geometries, validate_partition
from raster_io import check_history_grid
from history_review import reviewed_areas

obv = QgsGeometry.unaryUnion([f.geometry() for f in gpkg_layer("obvod").getFeatures()]).makeValid()
ds = gdal.Open(os.path.join(RAST, "hist_trieda.tif")); b = ds.GetRasterBand(1)
print("History NoData cells outside the boundary", check_history_grid(ds, GPKG))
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

# Decide on the clipped area, not the rectangular scan with its WMS margins.
hatched_m2 = intersection_area(necit.makeValid(), obv)
mostly_unreadable = hatched_m2 > obv.area() / 2
if not mostly_unreadable and bv.isEmpty():
    # Present-day channels are not historical observations. Keep them out of
    # the arable remainder without overwriting signs visible on the old map.
    necit = union_geometries([necit] + [f.geometry() for f in gpkg_layer("vm1").getFeatures() if f["kod"] == 10])
NEROZP = "nerozpoznané"
hv = QgsVectorLayer("MultiPolygon?crs=EPSG:5514&field=kat:string&field=vymera_ha:double", "hist_vyuzitie", "memory")
done = QgsGeometry()
def add(kat, g):
    global done
    if g.isEmpty(): return
    # makeValid: simplify().buffer() and the unions leave invalid rings; GEOS then returns an empty
    # difference and the arable remainder disappeared (12/2026: 15 of 71 sites, 0 ha arable)
    g = g.makeValid().intersection(obv)
    if not done.isEmpty(): g = g.difference(done.makeValid())
    g = layer_geometry(g, QgsWkbTypes.PolygonGeometry)
    if g.isEmpty():
        return
    add_feature(hv, g, [kat, g.area() / 1e4])
    done = g if done.isEmpty() else done.combine(g).makeValid()
# Explicit interpretations take precedence. Keep them separate from today's VM 1.
reviewed, trace = reviewed_areas(os.path.join(ROOT, "data"), obv)
for category, footprint in reviewed.items():
    add(category, footprint)
add("vodné toky", bv)
add("zastavané plochy (domy, dvory)", zast)
add("les", les)
add("lúky a pasienky", luky)
add(NEROZP, obv if mostly_unreadable else necit)
if not mostly_unreadable:
    add("orná pôda", obv)
save(hv, "hist_vyuzitie")
qa_path = os.path.join(TAB, "history_qa.json")
qa = validate_partition(gpkg_layer("hist_vyuzitie"), obv, qa_path)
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
        NEROZP: A.get(NEROZP, 0)}
tot = sum(cur.values())
hist_total = sum(hist.values())
unknown_pct = 100 * hist[NEROZP] / hist_total
comparable = hist[NEROZP] * 1e4 <= qa["tolerance_m2"]
qa.update(hatched_ha=hatched_m2 / 1e4, unknown_ha=hist[NEROZP], unknown_percent=unknown_pct,
          arable_by_remainder=not mostly_unreadable, comparison_supported=comparable,
          review_required=not comparable, areas_ha=A)
if trace:
    qa["reviewed_features"] = trace
    qa["reviewed_ha"] = sum(item["area_m2"] for item in trace) / 1e4
    qa["arable_by_remainder"] = A.get("orná pôda", 0) > sum(
        item["area_m2"] for item in trace if item["category"] == "orná pôda") / 1e4 + .0001
with open(qa_path, "w", encoding="utf-8") as fh:
    json.dump(qa, fh, indent=2)
warning = ""
if not comparable:
    warning = ("Nerozpoznané %s %% obvodu. Zmeny výmer za celý obvod nemožno spoľahlivo vyčísliť."
               % fnum(unknown_pct))
    print("WARNING:", warning)
with open(os.path.join(TAB, "B_UM7_historicke_vs_sucasne.csv"), "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh, delimiter=";")
    w.writerow(["kategória", "1876 – 1884 (ha)", "1876 – 1884 (%)", "súčasnosť (ha)", "súčasnosť (%)", "zmena (ha)", "poznámka"])
    for k, past in hist.items():
        present = cur.get(k, 0)
        # A missing detection is not evidence that the category was absent.
        old = [round(past, 1), round(100 * past / hist_total, 1)] if comparable or past else ["", ""]
        now = [round(present, 1), round(100 * present / tot, 1)] if k != NEROZP else ["", ""]
        change = round(present - past, 1) if comparable and k != NEROZP else ""
        note = ""
        if k == NEROZP:
            note = warning
        elif k == "orná pôda" and past and qa["arable_by_remainder"]:
            note = "Odhad zo zvyšnej plochy bez značiek."
        elif not comparable:
            note = "Iba rozpoznaná plocha, overiť na origináli." if past else "Historický údaj chýba."
        manual_key = {"les, NDV": "les", "lúky, pasienky, TTP": "lúky a pasienky",
                      "vody, mokrade": "vodné toky", "ostatné (zastavané, cesty, sady)": "zastavané plochy (domy, dvory)"}.get(k, k)
        if manual_key in reviewed:
            note = (note + " Ručne vymedzené plochy v ha " + fnum(reviewed[manual_key].area()/1e4, 2)
                    + ". Zdroje sú v history_qa.json.").strip()
        w.writerow([k, *old, *now, change, note])
    w.writerow(["Spolu", round(hist_total, 1), 100.0, round(tot, 1), 100.0,
                round(tot - hist_total, 1) if comparable else "", warning])
print("table written", {k: round(v, 1) for k, v in cur.items()})
