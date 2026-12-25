# SPDX-License-Identifier: GPL-3.0-only
"""GKÚ cadastral zoning archive for temporary INSPIRE outages."""
import hashlib
import json
import math
import re
import tempfile
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from zipfile import BadZipFile, ZipFile

URL = "https://opendata.skgeodesy.sk/static/ZBGIS/usj/ah_gpkg_0.zip"
MEMBER = "USJ_hranice_0.gpkg"
FILENAME = "ah_gpkg_0.zip"
SOURCE = {
    "name": "ZBGIS – Administratívne hranice, základná úroveň",
    "url": URL,
    "license": "CC BY 4.0",
    "license_url": "https://creativecommons.org/licenses/by/4.0/",
    "attribution": "GKÚ Bratislava, ZBGIS – Administratívne hranice",
}


def _verified(archive: Path, manifest: Path) -> dict | None:
    if not archive.is_file() or not manifest.is_file():
        return None
    try:
        info = json.loads(manifest.read_text(encoding="utf-8"))
        if (not isinstance(info, dict) or info.get("url") != URL
                or not datetime.fromisoformat(info["downloaded_utc"]).tzinfo):
            return None
    except (ValueError, KeyError, TypeError):
        return None
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != info.get("sha256"):
            return None
    return info


def _intersects(a, b):
    return a[0] <= b[2] and a[1] <= b[3] and a[2] >= b[0] and a[3] >= b[1]


def _bounds(geometry):
    xmin, xmax, ymin, ymax = geometry.GetEnvelope()
    return xmin, ymin, xmax, ymax


def _read(archive: Path, code: str | None, bbox: tuple | None) -> list[dict]:
    try:
        from osgeo import gdal
    except ImportError as exc:
        raise RuntimeError("Na čítanie hraníc GKÚ je potrebný GDAL z inštalácie QGIS.") from exc

    with ZipFile(archive) as source:
        if source.namelist() != [MEMBER]:
            raise ValueError(f"V archíve GKÚ sa očakáva jediný súbor {MEMBER}.")
    uri = f"/vsizip/{archive.as_posix()}/{MEMBER}"
    ds = gdal.OpenEx(uri, gdal.OF_VECTOR | gdal.OF_READONLY, allowed_drivers=["GPKG"])
    if ds is None:
        raise ValueError(f"Nepodarilo sa otvoriť {MEMBER} v archíve GKÚ.")
    try:
        return _features(ds.GetLayerByName("ku_0"), code, bbox)
    finally:
        # Windows locks the ZIP until GDAL closes it, including on validation errors.
        if hasattr(ds, "Close"):
            ds.Close()
        ds = None


def _features(layer, code: str | None, bbox: tuple | None) -> list[dict]:
    from osgeo import ogr, osr

    if layer is None or any(layer.FindFieldIndex(field, 1) < 0 for field in ("IDN5", "NM5", "DOW")):
        raise ValueError("Chýba vrstva ku_0 alebo atribút IDN5, NM5 či DOW v údajoch GKÚ.")
    crs = layer.GetSpatialRef()
    expected = osr.SpatialReference()
    expected.ImportFromEPSG(5514)
    if crs is None or not crs.IsSame(expected):
        raise ValueError("Vrstva ku_0 GKÚ nemá súradnicový systém EPSG:5514.")

    if code is not None:
        layer.SetAttributeFilter(f"IDN5 = {int(code)}")
    else:
        geographic = osr.SpatialReference()
        geographic.ImportFromEPSG(4326)
        geographic.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        transform = osr.CoordinateTransformation(crs, geographic)
    features = []
    for row in layer:
        shape = row.GetGeometryRef()
        if shape is None or shape.IsEmpty():
            raise ValueError(f"V údajoch GKÚ chýba geometria pre kód {row['IDN5']}.")
        # Match the WFS geographic envelope query, including polygons whose
        # envelope touches the request but whose geometry lies outside it.
        if bbox is not None and not _intersects(transform.TransformBounds(*_bounds(shape), 21), bbox):
            continue
        geometry = shape.Clone()
        geometry.FlattenTo2D()
        if bbox is not None:
            projected = geometry.Clone()
            if projected.Transform(transform) != ogr.OGRERR_NONE:
                raise ValueError(f"Nepodarilo sa prepočítať hranicu GKÚ pre kód {row['IDN5']}.")
            if not _intersects(_bounds(projected), bbox):
                continue
        key = str(row["IDN5"])
        label = row["NM5"]
        if (not re.fullmatch(r"[0-9]{6}", key) or not label or (code is not None and key != code)
                or geometry.GetGeometryType() not in (ogr.wkbPolygon, ogr.wkbMultiPolygon)
                or not geometry.IsValid() or geometry.GetArea() <= 0):
            raise ValueError(f"Neplatná hranica alebo identifikácia katastrálneho územia GKÚ – {key}.")
        try:
            day = date(*row.GetFieldAsDateTime("DOW")[:3]).isoformat()
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Neplatný dátum údajov GKÚ pre kód {key}.") from exc
        features.append({
            "type": "Feature",
            "geometry": json.loads(geometry.ExportToJson()),
            "properties": {"nationalCadastalZoningReference": key, "label": label, "source_date": day},
        })
    return features


def _load(cache: Path, get: Callable, code: str | None, bbox: tuple | None) -> tuple[list[dict], dict]:
    archive = cache / FILENAME
    manifest = cache / (FILENAME + ".source.json")
    info = _verified(archive, manifest)
    if info:
        return _read(archive, code, bbox), info
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        staged = Path(tmp) / FILENAME
        payload = get(URL, tries=2, timeout=180)
        staged.write_bytes(payload)
        with ZipFile(staged) as source:
            if source.namelist() != [MEMBER] or source.testzip() is not None:
                raise ValueError("Archív hraníc GKÚ je neúplný alebo má neočakávaný obsah.")
        features = _read(staged, code, bbox)
        info = {"url": URL, "sha256": hashlib.sha256(payload).hexdigest(),
                "downloaded_utc": datetime.now(UTC).isoformat()}
        record = Path(tmp) / manifest.name
        record.write_text(json.dumps(info, indent=2), encoding="utf-8")
        staged.replace(archive)
        record.replace(manifest)
        return features, info


def get_zones(raw: Path, get: Callable, *, code: str | None = None, bbox: tuple | None = None) -> dict:
    """Return EPSG:5514 zones for one six-digit code or (west, south, east, north) in EPSG:4326."""
    if (code is None) == (bbox is None):
        raise ValueError("Zadajte buď kód katastrálneho územia, alebo rozsah územia.")
    if code is not None and (not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code)):
        raise ValueError("Kód katastrálneho územia musí mať šesť číslic.")
    if bbox is not None and (not isinstance(bbox, (tuple, list)) or len(bbox) != 4
                             or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in bbox)
                             or not (-180 <= bbox[0] < bbox[2] <= 180 and -90 <= bbox[1] < bbox[3] <= 90)):
        raise ValueError("Neplatný rozsah územia v EPSG:4326. Poradie je západ, juh, východ, sever.")
    cache = Path(raw).resolve().parents[2] / "_cache" / "zbgis"
    try:
        features, info = _load(cache, get, code, bbox)
    except (BadZipFile, OSError, RuntimeError) as exc:
        raise RuntimeError(f"Nepodarilo sa získať alebo načítať administratívne hranice GKÚ. {exc}") from exc
    if not features:
        area = f"pre kód {code}" if code else "v zadanom rozsahu"
        raise ValueError(f"V údajoch GKÚ sa nenašlo katastrálne územie {area}.")
    codes = {feature["properties"]["nationalCadastalZoningReference"] for feature in features}
    if len(codes) != len(features):
        raise ValueError("Údaje GKÚ obsahujú duplicitný kód katastrálneho územia.")
    source = {**SOURCE, "archive_sha256": info["sha256"], "downloaded_utc": info["downloaded_utc"]}
    if code is not None:
        source["date"] = features[0]["properties"]["source_date"]
    return {
        "type": "FeatureCollection", "features": features, "source": source,
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::5514"}},
    }
