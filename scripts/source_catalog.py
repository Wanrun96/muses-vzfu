# SPDX-License-Identifier: GPL-3.0-only
"""ArcGIS services shared by the downloader, importer and batch audit."""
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

LAYERS = {name: (f"{base}/{layer}", buffer) for base, layer, name, buffer in jobs}
GROUPS = {key: [name for name, (url, _) in LAYERS.items() if url.startswith(prefix)]
          for key, prefix in (("vupop", V), ("geology", G))}


def read_collection(path):
    """Distinguish a valid spatial query with zero results from a failed service."""
    import json
    with path.open(encoding="utf-8") as file:
        data = json.load(file)
    if (not isinstance(data, dict) or data.get("type") != "FeatureCollection"
            or not isinstance(data.get("features"), list) or "error" in data
            or data.get("exceededTransferLimit") or (data.get("properties") or {}).get("exceededTransferLimit")):
        raise ValueError(f"{path.name}: incomplete GeoJSON")
    for feature in data["features"]:
        if not isinstance(feature, dict) or not feature.get("geometry"):
            raise ValueError(f"{path.name}: missing geometry")
    return data["features"]
