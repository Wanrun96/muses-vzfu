# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Download data for the obvod from public Slovak GIS services (VÚPOP, ŠGÚDŠ): BPEJ, erosion, LPIS, geology, IG/HG
import errno
import hashlib
import http.client
import json
import os
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
from site_cfg import EXT, RAW
from source_catalog import (
    GEOLOGY_UNAVAILABLE,
    NETWORK_UNAVAILABLE,
    OSM_UNAVAILABLE,
    VUPOP_UNAVAILABLE,
    G,
    ServiceUnavailable,
    V,
    jobs,
    read_collection,
    stop_for_service,
)

ctx = ssl.create_default_context()


def _unavailable(exc):
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in (408, 429, 500, 502, 503, 504)
    if isinstance(exc, urllib.error.URLError):
        exc = exc.reason
        if isinstance(exc, str):
            return exc.strip().casefold() in {"timed out", "connection timed out", "connection refused"}
    if isinstance(exc, socket.gaierror):
        return exc.errno in (socket.EAI_AGAIN, 11002)
    return isinstance(exc, (TimeoutError, ConnectionError, http.client.IncompleteRead)) or (
        isinstance(exc, OSError) and exc.errno in (
            errno.ENETDOWN, errno.ENETUNREACH, errno.EHOSTUNREACH, errno.ETIMEDOUT, errno.ENETRESET,
            10050, 10051, 10052, 10053, 10054, 10060, 10061, 10065,
        )
    )


# obvod extent (EPSG:5514)
X0, Y0, X1, Y1 = EXT or (0, 0, 0, 0)     # EXT is None only before step 'obvod_ku'


def bbox(buf):
    return (X0 - buf, Y0 - buf, X1 + buf, Y1 + buf)


def get(url, data=None, tries=4, timeout=120):
    quick = url.startswith(V) and os.environ.get("KP_ALLOW_VUPOP_FALLBACK") == "1"
    permanent = None
    if quick:
        tries = min(tries, 2)
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": "muses-vzfu-student-project"})
            with urllib.request.urlopen(req, timeout=min(timeout, 10) if quick else timeout, context=ctx) as r:
                # urllib applies the connect timeout to subsequent body reads too.
                if quick:
                    sock = getattr(getattr(getattr(r, "fp", None), "raw", None), "_sock", None)
                    if sock is not None:
                        sock.settimeout(timeout)
                return r.read()
        except Exception as exc:
            unavailable = _unavailable(exc)
            if not unavailable:
                permanent = exc
            if i + 1 == tries or (quick and not unavailable):
                if permanent is not None:
                    raise RuntimeError(f"{url}: {permanent}") from permanent
                raise ServiceUnavailable(f"{url}: {exc}") from exc
            print("  retry", i + 1, exc, flush=True)
            time.sleep(1 if quick else 3)
    raise RuntimeError(url)


def save_bytes(path, data):
    """An interrupted download must never be visible under the final filename."""
    path = Path(path)
    temp = path.with_name(path.name + ".part")
    temp.write_bytes(data)
    temp.replace(path)


def cached_tile(directory, url, download, decode):
    """Resume a WMS mosaic. Key each tile by service, layer, extent, format and size."""
    path = Path(directory) / (hashlib.sha256(url.encode()).hexdigest() + ".tile")
    if path.is_file():
        return decode(path.read_bytes())
    data = download(url, timeout=300)
    tile = decode(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    save_bytes(path, data)
    return tile


def clear_tiles(directory):
    """Remove only our staging tiles, after the complete mosaic has been saved."""
    for path in Path(directory).glob("*.tile"):
        if re.fullmatch(r"[a-f0-9]{64}\.tile", path.name):
            path.unlink()
    if directory.is_dir() and not any(directory.iterdir()):
        directory.rmdir()


# Overpass API: hlavný server a zrkadlá; ďalšie sa skúsi, keď predchádzajúci zlyhá (napr. 502/429).
# Vlastný server: premenná prostredia OVERPASS_URL.
OVERPASS = [u for u in [os.environ.get("OVERPASS_URL"),
                        "https://overpass-api.de/api/interpreter",
                        "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
                        "https://overpass.private.coffee/api/interpreter",
                        "https://overpass.kumi.systems/api/interpreter"] if u]


def _check_overpass(data, *, live=False):
    """Reject partial results, including Overpass timeout pages returned as HTTP 200."""
    try:
        result = json.loads(data)
    except ValueError as exc:
        text = data[:4096].decode("utf-8", "replace")
        if not live or "runtime error" not in text.lower():
            raise ValueError(f"Overpass: neplatný formát odpovede: {text[:150]}") from exc
        result = {"remark": text}
    if isinstance(result, dict) and result.get("remark"):
        remark = str(result["remark"])
        invalid = re.search(r"\b(?:parse|syntax|static) error\b|invalid (?:query|timeout)", remark, re.IGNORECASE)
        busy = re.search(r"\btimed out\b|\btimeout\b|server is probably too busy|rate_limited", remark, re.IGNORECASE)
        if live and not invalid and busy:
            raise ServiceUnavailable(f"Overpass: {remark[:300]}")
        raise ValueError(f"Overpass: {remark[:300]}")
    if (not isinstance(result, dict) or not isinstance(result.get("elements"), list)
            or "error" in result or any(not isinstance(item, dict) or "id" not in item
                                        for item in result["elements"])):
        raise ValueError("Overpass: neúplná odpoveď alebo chýbajúci zoznam prvkov.")
    return result["elements"]


def overpass_query(ql, timeout=600, rounds=1):
    """Výsledok dotazu Overpass QL (bytes) z prvého servera, ktorý odpovie."""
    body = urllib.parse.urlencode({"data": ql}).encode()
    permanent = outage = None
    for attempt in range(rounds):
        for url in OVERPASS:
            host = urllib.parse.urlsplit(url).hostname
            try:
                data = get(url, data=body, tries=1, timeout=timeout)
                _check_overpass(data, live=True)
                return data
            except ServiceUnavailable as exc:
                outage = exc
                print("  Overpass nedostupný:", host, exc, flush=True)
            except (RuntimeError, ValueError) as exc:
                permanent = exc
                print("  Overpass:", host, exc, flush=True)
        if attempt + 1 < rounds:
            time.sleep(min(480, 60 * 2 ** attempt))
    if permanent is not None:
        raise RuntimeError(f"Overpass: {permanent}") from permanent
    if outage is not None:
        raise outage
    raise RuntimeError("Overpass: žiadny server neodpovedal")


def osm_elements(path, ql, *, timeout=600, optional=False, read_back=True):
    path = Path(path)
    if path.is_file():
        return _check_overpass(path.read_bytes())
    try:
        data = overpass_query(ql, timeout=timeout)
    except ServiceUnavailable as exc:
        if optional:
            raise
        stop_for_service(OSM_UNAVAILABLE, f"OpenStreetMap (Overpass) neodpovedá. Chýba {path.name}.", exc)
    save_bytes(path, data)
    print(path.name, "bytes", len(data))
    if read_back:
        return _check_overpass(data)


def _validate_page(data, name):
    if (not isinstance(data, dict) or data.get("type") != "FeatureCollection"
            or not isinstance(data.get("features"), list)
            or (data.get("properties") is not None and not isinstance(data["properties"], dict))):
        raise ValueError(f"{name}: invalid GeoJSON FeatureCollection")
    for feature in data["features"]:
        if (not isinstance(feature, dict) or feature.get("type") != "Feature"
                or not isinstance(feature.get("geometry"), dict)):
            raise ValueError(f"{name}: invalid feature or missing geometry")
        geometry = feature["geometry"]
        kind = geometry.get("type")
        parts = geometry.get("geometries" if kind == "GeometryCollection" else "coordinates")
        if not kind or not isinstance(parts, list) or not parts:
            raise ValueError(f"{name}: invalid geometry")
    return data["features"]


def arcgis(base, layer, name, buf=500, where="1=1", sr=5514, page=1000, *, offline=False):
    out = os.path.join(RAW, name + ".geojson")
    if EXT is None:
        raise RuntimeError("Boundary must be prepared before requesting layers")
    b = bbox(buf)
    meta = Path(out + ".source.json")
    corrupt = False
    if os.path.isfile(out) and meta.is_file():
        try:
            source = json.loads(meta.read_text(encoding="utf-8"))
        except ValueError:
            source = {}
        if isinstance(source, dict) and source.get("bbox") == list(b) and source.get("url") == f"{base}/{layer}":
            corrupt = source.get("sha256") != hashlib.sha256(Path(out).read_bytes()).hexdigest()
            if not corrupt:
                if source.get("features") != len(read_collection(Path(out))):
                    raise ValueError(f"{name}: cached feature count mismatch")
                print("verified", name)
                return
    if offline:
        if corrupt:
            raise ValueError(f"{name}: cached checksum mismatch")
        raise ServiceUnavailable(f"{urllib.parse.urlsplit(base).hostname} unavailable, no verified cache")
    feats = []
    off = 0
    pages = set()
    while True:
        p = {"where": where, "geometry": ",".join(f"{n:f}" for n in b), "geometryType": "esriGeometryEnvelope",
             "inSR": sr, "outSR": sr, "spatialRel": "esriSpatialRelIntersects", "outFields": "*",
             "returnGeometry": "true", "f": "geojson", "resultOffset": off, "resultRecordCount": page}
        url = f"{base}/{layer:d}/query"
        try:
            raw = get(url, data=urllib.parse.urlencode(p).encode())
        except ServiceUnavailable as exc:
            if corrupt:
                raise ValueError(f"{name}: cached checksum mismatch, replacement unavailable") from exc
            raise
        d = json.loads(raw)
        if isinstance(d, dict) and "error" in d:
            error = d["error"]
            if isinstance(error, dict) and error.get("code") in (408, 429, 502, 503, 504):
                raise ServiceUnavailable(f"{name}: {error}")
            # some services do not support pagination
            p.pop("resultOffset")
            p.pop("resultRecordCount")
            try:
                d = json.loads(get(url, data=urllib.parse.urlencode(p).encode()))
            except ServiceUnavailable as exc:
                raise RuntimeError(f"{name}: {d['error']}, unpaged retry failed: {exc}") from exc
            if isinstance(d, dict) and "error" in d:
                raise RuntimeError(f"{name}: {d['error']}")
            feats = _validate_page(d, name)
            if d.get("exceededTransferLimit") or (d.get("properties") or {}).get("exceededTransferLimit"):
                raise RuntimeError(f"Truncated non-paged response: {name}")
            break
        f = _validate_page(d, name)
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
    data = json.dumps(d, ensure_ascii=False).encode("utf-8")
    Path(out + ".part").write_bytes(data)
    os.replace(out + ".part", out)
    record = {"url": f"{base}/{layer}", "bbox": b, "features": len(feats),
              "sha256": hashlib.sha256(data).hexdigest(),
              "downloaded_utc": datetime.now(UTC).isoformat()}
    temp = meta.with_suffix(".tmp")
    temp.write_text(json.dumps(record, indent=2), encoding="utf-8")
    temp.replace(meta)
    print(name, len(feats))


def main(argv):
    selected = set(argv) or {job[2] for job in jobs}
    unknown = selected.difference(job[2] for job in jobs)
    if unknown:
        raise SystemExit("Unknown layer(s): " + ", ".join(sorted(unknown)))
    failed, unavailable, down = [], [], set()
    required = None
    for base, lyr, name, buf in jobs:
        if name not in selected:
            continue
        service = urllib.parse.urlsplit(base).hostname
        try:
            arcgis(base, lyr, name, buf, offline=service in down)
        except ServiceUnavailable as exc:
            down.add(service)
            if base.startswith(V) and os.environ.get("KP_ALLOW_VUPOP_FALLBACK") == "1":
                print("VÚPOP", name, exc, flush=True)
                unavailable.append(name)
            elif not base.startswith(V):
                required = GEOLOGY_UNAVAILABLE if base.startswith(G) else NETWORK_UNAVAILABLE
                print("FAIL", name, exc, flush=True)
                unavailable.append(name)
            else:
                print("FAIL", name, exc, flush=True)
                failed.append(name)
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            print("FAIL", name, exc)
            failed.append(name)
    if failed:
        print("Missing or incomplete source layers: " + ", ".join(failed + unavailable), file=sys.stderr)
        return 1
    if required:
        print("Chýbajú povinné vrstvy: " + ", ".join(unavailable), flush=True)
        return required
    if unavailable:
        print("VÚPOP je nedostupný. Chýbajú vrstvy " + ", ".join(unavailable)
              + ". Ostatné požadované zdroje sú overené.", flush=True)
        return VUPOP_UNAVAILABLE
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
