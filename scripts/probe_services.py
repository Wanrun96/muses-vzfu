# SPDX-License-Identifier: GPL-3.0-only
"""Short, site-independent availability check for the plugin's retry timer."""
import http.client
import json
import os
import sys
import threading
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from source_catalog import DVRM05_PROJ_URL, DVRM05_URL, GROUPS, LAYERS
from zbgis_zones import MEMBER, URL as ARCHIVE


NAMES = {"42": "VÚPOP", "43": "Kataster ÚGKK", "44": "DMR (WCS)", "45": "ZBGIS (WMS)",
         "46": "OSM Overpass", "47": "ŠGÚDŠ", "48": "DVRM05"}
WFS = "https://inspirews.skgeodesy.sk/geoserver/cp/ows"
WCS = "https://inspirews.skgeodesy.sk/geoserver/el/ows"
WMS = "https://zbgisws.skgeodesy.sk/zbgis_veg_wms_featureinfo/service.svc/get"
OVERPASS = ("https://overpass-api.de/api/interpreter",
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
            "https://overpass.private.coffee/api/interpreter",
            "https://overpass.kumi.systems/api/interpreter")
MAX_BYTES = 128 * 1024
TIME_LIMIT = 15
UNAVAILABLE = (OSError, http.client.HTTPException, ValueError, ET.ParseError, RecursionError)


def _read(url, params=None, *, post=False, prefix=0, timeout=4):
    headers = {"User-Agent": "muses-vzfu-student-project", "Accept-Encoding": "identity"}
    if prefix:
        headers["Range"] = f"bytes=0-{prefix - 1}"
    query = urllib.parse.urlencode(params or {})
    if query and not post:
        url += "?" + query
    request = urllib.request.Request(url, data=query.encode() if post else None, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        # Bound reads even when an archive server ignores the Range request.
        data = response.read(prefix or MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Oversized metadata")
    return data


def _arcgis(group):
    # Query the same layer endpoints as fetch.py, without requesting any features.
    params = {"f": "json", "where": "1=0", "returnCountOnly": "true", "returnGeometry": "false"}
    for name in GROUPS[group]:
        data = json.loads(_read(LAYERS[name][0] + "/query", params, post=True))
        if (not isinstance(data, dict) or "error" in data
                or type(data.get("count")) is not int or data["count"] != 0):
            return False
    return bool(GROUPS[group])


def _cadastre():
    try:
        schema = ET.fromstring(_read(WFS, {"service": "WFS", "version": "2.0.0",
                                           "request": "DescribeFeatureType", "typeNames": "cp:CP.CadastralZoning"}))
        if (schema.tag.rsplit("}", 1)[-1] == "schema"
                and schema.find(".//{*}element[@name='CP.CadastralZoning']") is not None):
            return True
    except UNAVAILABLE:
        pass
    # Check only the first ZIP local header and its exact GeoPackage member name.
    member = MEMBER.encode("utf-8")
    header = _read(ARCHIVE, prefix=30 + len(member))
    return (header.startswith(b"PK\x03\x04") and int.from_bytes(header[26:28], "little") == len(member)
            and header[30:] == member)


def _dmr():
    coverage = "el__EL.GridCoverage"
    root = ET.fromstring(_read(WCS, {"service": "WCS", "version": "2.0.1",
                                     "request": "DescribeCoverage", "coverageId": coverage}))
    return any(item.findtext("{*}CoverageId", "").strip() == coverage
               and any(len(node.get("axisLabels", "").split()) >= 2 for node in item.iter())
               for item in root.findall(".//{*}CoverageDescription"))


def _wms():
    # Representative GetCapabilities probe for the shared ZBGIS server, never GetMap.
    root = ET.fromstring(_read(WMS, {"SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetCapabilities"}))
    return (root.tag.rsplit("}", 1)[-1] in ("WMS_Capabilities", "WMT_MS_Capabilities")
            and root.find("{*}Capability/{*}Request/{*}GetMap") is not None
            and root.find(".//{*}Layer/{*}Name") is not None)


def _overpass():
    for url in (os.environ.get("OVERPASS_URL"), *OVERPASS):
        if not url or not url.lower().startswith(("https://", "http://")):
            continue
        try:
            result = json.loads(_read(url, {"data": "[out:json][timeout:2];node(1);out count;"},
                                      post=True, timeout=3))
        except UNAVAILABLE:
            continue
        if not isinstance(result, dict) or result.get("remark") or "error" in result:
            continue
        rows = result.get("elements")
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            continue
        tags = rows[0].get("tags")
        if rows[0].get("type") == "count" and isinstance(tags, dict) and str(tags.get("total")) in ("0", "1"):
            return True
    return False


def _dvrm05():
    for url, signatures in ((DVRM05_PROJ_URL, (b"II*\x00", b"MM\x00*")), (DVRM05_URL, (b"PK\x03\x04",))):
        try:
            if _read(url, prefix=4) in signatures:
                return True
        except UNAVAILABLE:
            continue
    return False


def _ready(code):
    checks = {"42": lambda: _arcgis("vupop"), "43": _cadastre, "44": _dmr,
              "45": _wms, "46": _overpass, "47": lambda: _arcgis("geology"), "48": _dvrm05}
    done = threading.Event()

    def check():
        try:
            if checks[code]():
                done.set()
        except UNAVAILABLE:
            pass

    # Socket timeouts alone do not bound DNS lookups, redirects or slow trickles.
    worker = threading.Thread(target=check, daemon=True)
    worker.start()
    worker.join(TIME_LIMIT)
    return done.is_set()


def main(args):
    if len(args) != 1 or args[0] not in NAMES:
        print("Zadajte jeden kód služby od 42 do 48.")
        return 2
    code = args[0]
    ready = _ready(code)
    print(NAMES[code], "odpovedá." if ready else "zatiaľ nie je k dispozícii.")
    return 0 if ready else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
