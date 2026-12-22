# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Download data for the obvod from public Slovak GIS services (VÚPOP, ŠGÚDŠ): BPEJ, erosion, LPIS, geology, IG/HG
import json, os, sys, urllib.request, urllib.parse, time, ssl
sys.path.insert(0, os.path.dirname(__file__))
from site_cfg import RAW, EXT
ctx = ssl.create_default_context()

# obvod extent (EPSG:5514)
X0, Y0, X1, Y1 = EXT or (0, 0, 0, 0)     # EXT is None only before step 'obvod_ku'
def bbox(buf):
    return (X0 - buf, Y0 - buf, X1 + buf, Y1 + buf)

def get(url, data=None, tries=4, timeout=120):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": "muses-vzfu-student-project"})
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                return r.read()
        except Exception as e:
            print("  retry", i, e); time.sleep(3)
    raise RuntimeError(url)

# Overpass is often overloaded (429 / 502 / 504, or 200 with a "runtime error" remark): several mirrors, long back-off
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
            "https://overpass.private.coffee/api/interpreter"]

def overpass_query(ql, rounds=4, timeout=600):
    body = urllib.parse.urlencode({"data": ql}).encode()
    for i in range(rounds):
        for url in OVERPASS:
            try:
                data = get(url, data=body, tries=1, timeout=timeout)
                rem = json.loads(data).get("remark", "")
                if "runtime error" in rem or "timed out" in rem:
                    raise RuntimeError(rem[:200])
                return data
            except Exception as e:
                print("  overpass", url.split("/")[2], "round", i, e)
        time.sleep(60 * (i + 1))
    raise RuntimeError("Overpass: all mirrors failed")

def arcgis(base, layer, name, buf=500, where="1=1", sr=5514, page=1000):
    out = os.path.join(RAW, name + ".geojson")
    if os.path.exists(out):
        print("skip", name); return
    b = bbox(buf)
    feats = []; off = 0
    while True:
        p = {"where": where, "geometry": "%f,%f,%f,%f" % b, "geometryType": "esriGeometryEnvelope",
             "inSR": sr, "outSR": sr, "spatialRel": "esriSpatialRelIntersects", "outFields": "*",
             "returnGeometry": "true", "f": "geojson", "resultOffset": off, "resultRecordCount": page}
        url = base + "/%d/query" % layer
        raw = get(url, data=urllib.parse.urlencode(p).encode())
        d = json.loads(raw)
        if "error" in d:
            # some services do not support pagination
            p.pop("resultOffset"); p.pop("resultRecordCount")
            d = json.loads(get(url, data=urllib.parse.urlencode(p).encode()))
            if "error" in d:
                print("ERROR", name, d["error"]); return
            feats = d["features"]; break
        f = d.get("features", [])
        feats += f
        if len(f) < page and not d.get("properties", {}).get("exceededTransferLimit") and not d.get("exceededTransferLimit"):
            break
        off += len(f)
        if not f: break
    d = {"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "EPSG:5514"}}, "features": feats}
    json.dump(d, open(out, "w", encoding="utf8"))
    print(name, len(feats))

V = "https://portal.vupop.sk/arcgis/rest/services/"
G = "https://ags.geology.sk/arcgis/rest/services/"
jobs = [
    (V + "BPEJ/BPEJ_parametre_pro/MapServer", 0, "bpej", 500),
    (V + "Degradacia/Degradacia/MapServer", 8, "veterna_erozia", 500),
    (V + "LPIS/LPIS_aktualny_a_lokality/MapServer", 0, "lpis", 500),
    (G + "MapovyPortal/geologickaMapaSR_50_sjtsk/MapServer", 3, "geologia50", 1500),
    (G + "MapovyPortal/geologickaMapaSR_50_sjtsk/MapServer", 2, "geologia50_linie", 1500),
    (G + "WebServices/IGR50/MapServer", 0, "igr50", 1500),
    (G + "WebServices/HG50/MapServer", 3, "hg50_vrchny", 1500),
    (G + "Atlasy/Atlas_Krajiny/MapServer", 1, "kvarter", 1500),
    (G + "Atlasy/Atlas_Krajiny/MapServer", 2, "hgr", 3000),
    (G + "Atlasy/Atlas_Krajiny/MapServer", 3, "ig_rajon_atlas", 1500),
]
if __name__ == "__main__":
    sel = sys.argv[1:]
    for base, lyr, name, buf in jobs:
        if sel and name not in sel: continue
        try:
            arcgis(base, lyr, name, buf)
        except Exception as e:
            print("FAIL", name, e)
