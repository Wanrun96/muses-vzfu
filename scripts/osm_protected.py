# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Chránené územia z OSM do wms-ps_ProtectedSite.geojson v S-JTSK.
import json
from common import *
d = json.load(open(os.path.join(RAW, "osm_protected.json"), encoding="utf8"))["elements"]
tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), CRS, QgsProject.instance())
def line(pts): return QgsGeometry.fromPolylineXY([tr.transform(QgsPointXY(p["lon"], p["lat"])) for p in pts])
out = {"type": "FeatureCollection", "features": []}
for e in d:
    t = e.get("tags", {})
    if e["type"] == "way":
        ls = [line(e["geometry"])]
    else:
        ls = [line(m["geometry"]) for m in e.get("members", []) if m["type"] == "way" and m.get("role", "outer") in ("outer", "") and "geometry" in m]
    g = QgsGeometry.polygonize(ls)
    if g.isEmpty(): print("no polygon", t.get("name")); continue
    g = QgsGeometry.unaryUnion([QgsGeometry(p.clone()) for p in g.constGet()]) if g.constGet().numGeometries() else g
    title = t.get("protection_title") or ("Územie európskeho významu" if t.get("ref", "").startswith("SKUEV") else
                                          "Chránené vtáčie územie" if t.get("ref", "").startswith("SKCHVU") else "")
    name = t.get("name", "")
    if t.get("ref") and t["ref"] not in name: name = "%s %s" % (t["ref"], name)
    out["features"].append({"type": "Feature", "properties": {"SITENAME": name, "kategoria": title, "osm_id": "%s/%s" % (e["type"], e["id"])},
                            "geometry": json.loads(g.asJson())})
    print(name, title, round(g.area() / 1e4, 1))
out["crs"] = {"type": "name", "properties": {"name": "EPSG:5514"}}
json.dump(out, open(os.path.join(RAW, "wms-ps_ProtectedSite.geojson"), "w", encoding="utf8"))
