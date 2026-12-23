# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Download data for the obvod from public Slovak GIS services (VÚPOP, ŠGÚDŠ): BPEJ, erosion, LPIS, geology, IG/HG
import json, os, re, sys, urllib.request, urllib.parse, time, ssl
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

# Overpass API: hlavný server a zrkadlá; ďalšie sa skúsi, keď predchádzajúci zlyhá (napr. 502/429).
# Vlastný server: premenná prostredia OVERPASS_URL.
OVERPASS = [u for u in [os.environ.get("OVERPASS_URL"),
                        "https://overpass-api.de/api/interpreter",
                        "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
                        "https://overpass.private.coffee/api/interpreter",
                        "https://overpass.kumi.systems/api/interpreter"] if u]


def overpass_query(ql, timeout=600, rounds=4):
    """Výsledok dotazu Overpass QL (bytes) z prvého servera, ktorý odpovie."""
    body = urllib.parse.urlencode({"data": ql}).encode()
    for attempt in range(rounds):
        for url in OVERPASS:
            host = urllib.parse.urlsplit(url).hostname
            try:
                data = get(url, data=body, tries=1, timeout=timeout)
            except RuntimeError:
                print("  Overpass nedostupný:", host)
                continue
            try:
                result = json.loads(data)
            except ValueError:  # niektoré zrkadlá vrátia 200 s HTML namiesto dát
                msg = re.findall(rb"<strong[^>]*>(.*?)</strong>\s*:?\s*(.*?)</p>", data, re.S)
                print("  Overpass neplatná odpoveď:", host, b" ".join(b" ".join(m) for m in msg)[:300] or data[:150])
                continue
            # A timeout may leave an "elements" array with only part of the requested data.
            if isinstance(result, dict) and isinstance(result.get("elements"), list):
                remark = str(result.get("remark", "")).lower()
                if "runtime error" not in remark and "timed out" not in remark:
                    return data
                print("  Overpass:", host, remark[:200])
        if attempt + 1 < rounds:
            time.sleep(min(480, 60 * 2 ** attempt))
    raise RuntimeError("Overpass: žiadny server neodpovedal")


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
    # ŠGÚDŠ býva celé dni nedostupné: jeden test pred 7 vrstvami namiesto 7 × 4 pokusov s časovým limitom
    try:
        get(G + "?f=json", tries=1, timeout=12)
        geology_up = True
    except Exception as e:
        geology_up = False
        print("WARNING: ŠGÚDŠ (%s) neodpovedá – geologické vrstvy sa preskočia: %s" % (G, e))
    for base, lyr, name, buf in jobs:
        if sel and name not in sel: continue
        if base.startswith(G) and not geology_up:
            print("FAIL", name, "ŠGÚDŠ nedostupné"); continue
        try:
            arcgis(base, lyr, name, buf)
        except Exception as e:
            print("FAIL", name, e)
