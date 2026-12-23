# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Download data for the obvod from public Slovak GIS services (VÚPOP, ŠGÚDŠ): BPEJ, erosion, LPIS, geology, IG/HG
import json, os, re, sys, urllib.request, urllib.parse, time, ssl
sys.path.insert(0, os.path.dirname(__file__))
from site_cfg import RAW, EXT
from source_catalog import jobs
from pathlib import Path
from datetime import datetime, timezone
import hashlib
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
    if EXT is None:
        raise RuntimeError("Boundary must be prepared before requesting layers")
    b = bbox(buf)
    meta = Path(out + ".source.json")
    if os.path.isfile(out) and meta.is_file():
        try:
            source = json.loads(meta.read_text(encoding="utf-8"))
        except ValueError:
            source = {}
        if (source.get("bbox") == list(b) and source.get("url") == f"{base}/{layer}"
                and source.get("sha256") == hashlib.sha256(Path(out).read_bytes()).hexdigest()):
            print("verified", name)
            return
    feats = []; off = 0
    pages = set()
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
                raise RuntimeError(f"{name}: {d['error']}")
            if d.get("exceededTransferLimit") or (d.get("properties") or {}).get("exceededTransferLimit"):
                raise RuntimeError(f"Truncated non-paged response: {name}")
            feats = d["features"]; break
        f = d.get("features")
        if not isinstance(f, list):
            raise ValueError(f"{name}: missing feature array")
        digest = hashlib.sha256(raw).digest()
        if f and digest in pages:
            raise RuntimeError("Repeated ArcGIS page: " + name)
        pages.add(digest)
        feats += f
        if len(f) < page and not (d.get("properties") or {}).get("exceededTransferLimit") and not d.get("exceededTransferLimit"):
            break
        off += len(f)
        if not f:
            raise RuntimeError("Empty ArcGIS page flagged as incomplete: " + name)
    d = {"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "EPSG:5514"}}, "features": feats}
    if not isinstance(feats, list) or any(not f.get("geometry") for f in feats):
        raise ValueError(f"{name}: missing geometries")
    data = json.dumps(d, ensure_ascii=False).encode("utf-8")
    Path(out + ".part").write_bytes(data)
    os.replace(out + ".part", out)
    record = dict(url=f"{base}/{layer}", bbox=b, features=len(feats),
                  sha256=hashlib.sha256(data).hexdigest(),
                  downloaded_utc=datetime.now(timezone.utc).isoformat())
    temp = meta.with_suffix(".tmp")
    temp.write_text(json.dumps(record, indent=2), encoding="utf-8")
    temp.replace(meta)
    print(name, len(feats))

if __name__ == "__main__":
    selected = set(sys.argv[1:]) or {job[2] for job in jobs}
    unknown = selected.difference(job[2] for job in jobs)
    if unknown:
        raise SystemExit("Unknown layer(s): " + ", ".join(sorted(unknown)))
    failed, down = [], set()
    for base, lyr, name, buf in jobs:
        if name not in selected:
            continue
        service = urllib.parse.urlsplit(base).hostname
        if service in down:
            failed.append(name)
            print("FAIL", name, service, "unavailable")
            continue
        try:
            arcgis(base, lyr, name, buf)
        except Exception as exc:
            print("FAIL", name, exc)
            failed.append(name)
            if isinstance(exc, RuntimeError) and str(exc).startswith("https://"):
                down.add(service)
    if failed:
        raise SystemExit("Missing or incomplete source layers: " + ", ".join(failed))
