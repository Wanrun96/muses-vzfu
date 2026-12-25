# SPDX-License-Identifier: GPL-3.0-only
"""Verify and reuse only source downloads from another portable run of the same cadastral area."""
import json
import math
import os
import re
import shutil
import stat
import tempfile
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from unicodedata import normalize

import yaml
from run_checks import digest
from source_catalog import GROUPS, LAYERS

MANIFEST = "archiv_podkladov.json"
SERVICE = "INSPIRE CP (ÚGKK SR)"
# Names produced by fetch_wms.py. Importing that executable would start a download.
_MASKS = (
    "uzitkova_zelen", "les", "kroviny", "travnaty_krovinaty", "luka", "sad_zahrada", "orna", "stromoradie",
    "strom", "mociar", "vodna_plocha", "plocha_toku", "vodny_tok", "hradza", "sidla", "budova", "polna_cesta",
    "ulica", "cesta123", "el_vedenie", "skladka_mat", "parkovisko", "skladisko", "silo", "cesta2_lab",
)
REQUIRED = {
    "ku_hranica.geojson", "katastre.geojson", "osm_intravilan.json", "osm.json",
    "osm_protected.json", "dmr.tif", "img/orto.jpg", "img/zmsr.jpg", "img/hm3.jpg",
    *(f"wms/{mask}.tif" for mask in _MASKS),
    *(f"{name}.geojson{suffix}" for name in GROUPS["geology"] for suffix in ("", ".source.json")),
}
OPTIONAL = {"osm_ele.json", "dvrm05_gtx/Slovakia_ETRS89h_to_Baltic1957.gtx"}
_INVALID = (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError, yaml.YAMLError)


def _plain(path: Path, directory: bool = False) -> bool:
    info = path.lstat()
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return False
    if directory:
        return stat.S_ISDIR(info.st_mode)
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size > 0


def _identity(ku: dict) -> tuple[str, str]:
    return str(ku["kod"]), normalize("NFC", ku["nazov"].strip()).casefold()


def _portable(root: Path, ku: dict) -> bool:
    code, name = _identity(ku)
    if not name or not re.fullmatch(r"[0-9]{6}", code) or not re.fullmatch(rf"ku_{code}(?:_[0-9]+)?", root.name):
        return False
    config = root / "nastavenia" / f"{root.name}.yaml"
    if not all(_plain(p, True) for p in (root, config.parent, root / "data", root / "data/raw")):
        return False
    if not _plain(config):
        return False
    settings = yaml.safe_load(config.read_text(encoding="utf-8-sig"))
    return (_identity(settings["ku"]) == (code, name) and settings.get("pracovny_priecinok") == ".."
            and not settings.get("obvod_shp") and not settings.get("rozsah")
            and not settings.get("intravilan_budovy") and settings.get("intravilan_min_ha", 2) == 2)


def _boundary(raw: Path, ku: dict) -> tuple[str, str]:
    response = json.loads((raw / "ku_hranica.geojson").read_bytes())
    feature, = response["features"]
    props, geometry = feature["properties"], feature["geometry"]
    code, name = _identity(ku)
    if (response["type"] != "FeatureCollection" or feature["type"] != "Feature"
            or response["crs"]["properties"]["name"] not in ("EPSG:5514", "urn:ogc:def:crs:EPSG::5514")
            or str(props["nationalCadastalZoningReference"]) != code
            or normalize("NFC", props["label"].strip()).casefold() != name
            or geometry["type"] not in ("Polygon", "MultiPolygon")):
        raise ValueError("Unexpected cadastral boundary")
    polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    if not polygons or not all(polygons):
        raise ValueError("Empty cadastral boundary")
    for polygon in polygons:
        for ring in polygon:
            if (len(ring) < 4 or ring[0] != ring[-1]
                    or not all(math.isfinite(pt[0]) and math.isfinite(pt[1]) for pt in ring)
                    or not sum(a[0] * b[1] - b[0] * a[1] for a, b in pairwise(ring))):
                raise ValueError("Invalid cadastral polygon")
    source = response.get("source")
    if source:
        from zbgis_zones import SOURCE

        if (source.get("url") != SOURCE["url"] or source["date"] != props["source_date"]
                or not re.fullmatch(r"[a-f0-9]{64}", source["archive_sha256"])):
            raise ValueError("Unexpected ZBGIS boundary source")
        return SOURCE["attribution"], source["date"]
    return SERVICE, response["timeStamp"]


def _files(raw: Path, names: set[str]) -> dict:
    records = {}
    for name in sorted(names):
        path = raw / name
        if not _plain(path.parent, True) or not _plain(path):
            raise ValueError("Expected a regular local input")
        mtime = path.stat().st_mtime
        records[name] = {"sha256": digest(path), "mtime": mtime,
                         "cached_utc": datetime.fromtimestamp(mtime, UTC).isoformat()}
    for name in GROUPS["geology"]:
        filename = f"{name}.geojson"
        source = json.loads((raw / (filename + ".source.json")).read_bytes())
        if source["url"] != LAYERS[name][0] or source["sha256"] != records[filename]["sha256"]:
            raise ValueError(f"Unverified geological input: {name}")
        records[filename].update({k: source[k] for k in ("url", "bbox", "features", "downloaded_utc")})
    return records


def _matches(archive: dict, ku: dict, boundary: tuple[str, str], files: dict) -> bool:
    return (_identity(archive["ku"]) == _identity(ku)
            and (archive["boundary_service"], archive["boundary_timestamp"]) == boundary
            and set(archive["files"]) == set(files)
            and all(archive["files"][name]["sha256"] == item["sha256"] for name, item in files.items()))


def document_inputs(root: Path, ku: dict) -> None:
    """Record a complete successful download. The optional cache never blocks calculation."""
    data = root / "data"
    raw, manifest = data / "raw", data / MANIFEST
    try:
        if not _portable(root, ku) or not _plain(raw / "ku_hranica.geojson"):
            return
        boundary = _boundary(raw, ku)
        files = _files(raw, REQUIRED | {k for k in OPTIONAL if os.path.lexists(raw / k)})
        if os.path.lexists(manifest) and (
                not _plain(manifest) or _matches(json.loads(manifest.read_bytes()), ku, boundary, files)):
            return
        archive = {"ku": ku, "note": "Overené vstupné podklady pre odvodený obvod katastrálneho územia.",
                   "boundary_service": boundary[0], "boundary_timestamp": boundary[1], "files": files}
        with tempfile.TemporaryDirectory(dir=data) as tmp:
            staged = Path(tmp) / MANIFEST
            staged.write_text(json.dumps(archive, ensure_ascii=False, indent=2), encoding="utf-8")
            staged.replace(manifest)
    except _INVALID:
        return


def _restore(source: Path, data: Path, ku: dict) -> bool:
    src = source / "data"
    if not _portable(source, ku) or not _plain(src / MANIFEST):
        return False
    archive = json.loads((src / MANIFEST).read_bytes())
    names = set(archive["files"])
    if not REQUIRED <= names <= REQUIRED | OPTIONAL or _identity(archive["ku"]) != _identity(ku):
        return False
    with tempfile.TemporaryDirectory(dir=data, prefix=".podklady-") as tmp:
        staged = Path(tmp) / "raw"
        for name in sorted(names):
            original = src / "raw" / name
            if not _plain(original.parent, True) or not _plain(original):
                return False
            target = staged / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(original, target)
        if not _matches(archive, ku, _boundary(staged, ku), _files(staged, names)):
            return False
        archive["restored_from"] = source.name
        manifest, raw = data / MANIFEST, data / "raw"
        # Exclusive creation also serializes two restore attempts for this project.
        payload = json.dumps(archive, ensure_ascii=False, indent=2).encode("utf-8")
        file = manifest.open("xb")
        try:
            with file:
                file.write(payload)
            raw.rmdir()  # succeeds only if still empty, needed on Windows
            staged.rename(raw)
        except OSError:
            manifest.unlink()
            raw.mkdir(exist_ok=True)
            raise
    return True


def restore_inputs(root: Path, ku: dict) -> str | None:
    """On WFS transport failure, try verified sibling inputs, newest project number first."""
    try:
        if (not _portable(root, ku) or any((root / "data/raw").iterdir())
                or os.path.lexists(root / "data" / MANIFEST)):
            return None
        code = _identity(ku)[0]
        candidates = [p for p in root.parent.iterdir()
                      if p != root and re.fullmatch(rf"ku_{code}(?:_[0-9]+)?", p.name)]
        for sibling in sorted(candidates, key=lambda p: (len(p.name), p.name), reverse=True):
            try:
                if _restore(sibling, root / "data", ku):
                    return sibling.name
            except _INVALID:
                continue
    except _INVALID:
        return None
    return None
