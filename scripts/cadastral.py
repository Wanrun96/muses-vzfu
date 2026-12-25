# SPDX-License-Identifier: GPL-3.0-only
"""Load an INSPIRE cadastral area or the surrounding zones, with verified local recovery."""
import json
import re
import unicodedata
import urllib.parse
from pathlib import Path

from run_checks import write_json
from source_catalog import WFS_UNAVAILABLE, ServiceUnavailable

WFS = "https://inspirews.skgeodesy.sk/geoserver/cp/ows"
REFERENCE = "nationalCadastalZoningReference"  # spelling in the INSPIRE CP service
UNAVAILABLE = WFS_UNAVAILABLE


def _name(value):
    decomposed = unicodedata.normalize("NFD", str(value).strip().casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def validate(data, ku=None):
    if not isinstance(data, dict) or data.get("type") != "FeatureCollection":
        raise ValueError("Kataster neposkytol platný súbor GeoJSON.")
    features = data.get("features")
    if not isinstance(features, list) or not features:
        if ku and features == []:
            raise ValueError(f"Kataster nenašiel územie s kódom {ku['kod']}. Skontrolujte kód.")
        raise ValueError("V odpovedi katastra chýbajú hranice území.")
    if any(str(data.get(field, len(features))) != str(len(features))
           for field in ("numberReturned", "numberMatched", "totalFeatures")):
        raise ValueError("Kataster vrátil neúplný zoznam území.")
    crs = ((data.get("crs") or {}).get("properties") or {}).get("name", "")
    if not re.search(r"EPSG:+5514$", crs, re.IGNORECASE):
        raise ValueError("Hranice katastra nemajú súradnicový systém EPSG:5514.")
    for item in features:
        geom = item.get("geometry") or {}
        props = item.get("properties") or {}
        code = str(props.get(REFERENCE, ""))
        if (geom.get("type") not in {"Polygon", "MultiPolygon"} or not geom.get("coordinates")
                or not re.fullmatch(r"[0-9]{6}", code) or not props.get("label")):
            raise ValueError("Neúplná geometria, kód alebo názov katastrálneho územia.")
        if ku and (code != str(ku["kod"]) or _name(props["label"]) != _name(ku["nazov"])):
            raise ValueError(f"Pre kód {ku['kod']} sa načítalo územie {props['label']} ({code}). "
                             "Skontrolujte názov a kód územia.")
    return data


def _decode(raw, ku):
    try:
        return validate(json.loads(raw), ku)
    except (json.JSONDecodeError, UnicodeError, TypeError, AttributeError) as exc:
        raise ValueError("Nečitateľná odpoveď katastra. Skúste to znova.") from exc


def load_zones(raw: Path, get, *, ku=None, bbox=None):
    """Reuse a verified working copy. Fail over only on a temporary transport error."""
    if (ku is None) == (bbox is None):
        raise ValueError("Zadajte územie alebo rozsah.")
    name = "ku_hranica.geojson" if ku else "katastre.geojson"
    path = raw / name
    if path.is_file():
        data = _decode(path.read_bytes(), ku)
        print(f"[kataster] Používam uložené hranice – {name}.", flush=True)
        return data

    query = {"service": "WFS", "version": "2.0.0", "request": "GetFeature",
             "typeNames": "cp:CP.CadastralZoning", "outputFormat": "application/json", "srsName": "EPSG:5514"}
    if ku:
        if not re.fullmatch(r"[0-9]{6}", str(ku["kod"])):
            raise ValueError("Kód katastrálneho územia musí mať šesť číslic.")
        query["cql_filter"] = f"{REFERENCE}='{ku['kod']}'"
    else:
        query["bbox"] = ",".join(f"{coord:.6f}" for coord in bbox) + ",EPSG:4326"
    print("[kataster] Overujem hranice v službe INSPIRE ÚGKK.", flush=True)
    try:
        response = get(WFS + "?" + urllib.parse.urlencode(query), tries=2, timeout=30 if ku else 120)
        data = _decode(response, ku)
    except ServiceUnavailable as exc:
        print(f"INSPIRE WFS – {exc}", flush=True)
        if ku:
            from input_cache import restore_inputs

            restored = restore_inputs(raw.parents[1], ku)
            if restored:
                print(f"[kataster] ÚGKK neodpovedá. Používam overené podklady z {restored}.", flush=True)
                return _decode(path.read_bytes(), ku)
        from zbgis_zones import get_zones

        print("[kataster] ÚGKK neodpovedá. Overujem hranice v archíve ZBGIS (približne 40 MB).", flush=True)
        try:
            data = validate(get_zones(raw, get, code=str(ku["kod"]) if ku else None, bbox=bbox), ku)
        except RuntimeError as error:
            if not isinstance(error, ServiceUnavailable) and not isinstance(error.__cause__, ServiceUnavailable):
                raise
            print(error)
            raise ServiceUnavailable("Kataster ÚGKK aj archív ZBGIS sú nedostupné. Skúste to neskôr.") from error
        response = json.dumps(data, ensure_ascii=False).encode("utf-8")
    # Keep the original response bytes and timestamps. Never cache an error page or an empty result.
    temp = path.with_suffix(".geojson.part")
    temp.write_bytes(response)
    temp.replace(path)
    return data


def read_zones(raw, get, **kwargs):
    """Present short actionable errors to the dock. Keep service details in the run log."""
    try:
        data = load_zones(Path(raw), get, **kwargs)
    except ServiceUnavailable as exc:
        print(str(exc), flush=True)
        raise SystemExit(UNAVAILABLE) from exc
    except (ValueError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from exc
    if kwargs.get("ku"):
        save_boundary_source(Path(raw), data)
    elif isinstance(data.get("source"), dict):
        print("[kataster] Okolité katastre pochádzajú z archívu ZBGIS · GKÚ Bratislava.", flush=True)
    return data


def save_boundary_source(raw, data):
    """Make attribution available even when only the boundary preview is requested."""
    feature = data["features"][0]["properties"]
    source = data.get("source")
    if isinstance(source, dict) and "archive_sha256" in source:
        detail = dict(source)
        label = f"ZBGIS · GKÚ Bratislava · údaje k {feature['source_date']}"
    else:
        date = str(data.get("timeStamp") or "")[:10]
        detail = {"name": "INSPIRE CP · ÚGKK SR", "url": WFS, "timestamp": data.get("timeStamp")}
        label = "INSPIRE CP · ÚGKK SR" + (f" · odpoveď {date}" if date else "")
        valid = feature.get("validFrom")
        if isinstance(valid, str) and valid:
            detail["valid_from"] = valid
            label += f" · platí od {valid[:10]}"
    path = raw.parent / "hranica_zdroj.json"
    record = {"kod": str(feature[REFERENCE]), "label": label, "source": detail}
    if not path.is_file() or path.read_text(encoding="utf-8") != json.dumps(record, ensure_ascii=False, indent=2):
        write_json(path, record)
    print(f"[kataster] Zdroj hranice – {label}", flush=True)


def overview_source(raw):
    """Credit the actual layer in both overview sheets, including mixed sources."""
    zones = Path(raw) / "katastre.geojson"
    if zones.is_file() and (json.loads(zones.read_bytes()).get("source") or {}).get("archive_sha256"):
        return "GKÚ Bratislava (ZBGIS – Administratívne hranice, CC BY 4.0)"
    return "ÚGKK SR (INSPIRE CP – katastrálne územia, ZBGIS)"


def source_notes(root):
    """Keep provenance with a portable project, including after soil completion."""
    notes = []
    raw = root / "data/raw"
    for name, title in (("ku_hranica", "Hranica katastrálneho územia"), ("katastre", "Okolité katastre")):
        path = raw / (name + ".geojson")
        if not path.is_file():
            continue
        data = json.loads(path.read_bytes())
        source = data.get("source")
        if isinstance(source, dict) and "archive_sha256" in source:
            dates = sorted({f["properties"]["source_date"] for f in data["features"]})
            notes.append(f"{title} · [GKÚ Bratislava, ZBGIS – Administratívne hranice]"
                         "(https://www.gku.sk/gku/produkty-sluzby/na-stiahnutie/zbgis.html) "
                         "([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). "
                         f"Dátum údajov {', '.join(dates)}. Výber z vrstvy ku_0 v EPSG:5514.")
        elif data.get("timeStamp"):
            dates = {f["properties"].get("validFrom") for f in data["features"]
                     if isinstance(f["properties"].get("validFrom"), str)}
            valid = f" Platí od {next(iter(dates))[:10]}." if len(dates) == 1 else ""
            notes.append(f"{title} · INSPIRE CP, ÚGKK SR · odpoveď {data['timeStamp'][:10]}.{valid}")
    if (root / "data/archiv_podkladov.json").is_file():
        notes.append("Pôvod a kontrolné súčty uložených podkladov sú v súbore data/archiv_podkladov.json.")
    return notes
