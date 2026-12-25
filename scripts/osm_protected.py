# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Chránené územia z OSM do wms-ps_ProtectedSite.geojson v S-JTSK.
import json
from pathlib import Path
from common import *
from fetch import save_bytes
from osm_geometry import osm_area
d = json.loads((Path(RAW) / "osm_protected.json").read_bytes())["elements"]
tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), CRS, QgsProject.instance())
out = {"type": "FeatureCollection", "features": []}
for e in d:
    t = e.get("tags", {})
    g = osm_area(e, tr)
    if g.isEmpty(): print("no polygon", t.get("name")); continue
    title = t.get("protection_title") or ("Územie európskeho významu" if t.get("ref", "").startswith("SKUEV") else
                                          "Chránené vtáčie územie" if t.get("ref", "").startswith("SKCHVU") else "")
    name = t.get("name", "")
    if t.get("ref") and t["ref"] not in name: name = "%s %s" % (t["ref"], name)
    out["features"].append({"type": "Feature", "properties": {"SITENAME": name, "kategoria": title, "osm_id": "%s/%s" % (e["type"], e["id"])},
                            "geometry": json.loads(g.asJson())})
    print(name, title, round(g.area() / 1e4, 1))
out["crs"] = {"type": "name", "properties": {"name": "EPSG:5514"}}
target = Path(RAW) / "wms-ps_ProtectedSite.geojson"
content = json.dumps(out).encode("utf-8")
if not target.is_file() or target.read_bytes() != content:
    save_bytes(target, content)
