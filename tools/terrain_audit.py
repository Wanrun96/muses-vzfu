# SPDX-License-Identifier: GPL-3.0-only
"""Validate fresh inputs, saved layers, areas and the current map export."""
from contextlib import closing
import csv
from datetime import datetime, timezone
import json
import math
import sqlite3

from terrain_sources import REPO, WORK
import run_checks as qa
from hon_summary import check_hony
from source_catalog import GROUPS, LAYERS, read_collection


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def inputs(site, code, since, *, required=LAYERS):
    """The ten ArcGIS layers must be verifiable responses for this very boundary."""
    from osgeo import ogr
    root = WORK / site
    raw = root / "data/raw"
    profiles = qa.input_manifest(root)
    if set(profiles) != {name + ".geojson" for name in required}:
        raise ValueError(f"{site}: incomplete ArcGIS source records")
    ds = ogr.Open(str(root / "data/obvod_z_ku.gpkg"))
    if ds is None or ds.GetLayerCount() != 1:
        raise ValueError(f"{site}: cannot read boundary")
    layer = ds.GetLayer(0)
    if layer.GetSpatialRef().GetAuthorityCode(None) != "5514" or not layer.GetFeatureCount():
        raise ValueError(f"{site}: empty boundary or wrong CRS")
    x0, x1, y0, y1 = layer.GetExtent()
    for name in required:
        url, distance = LAYERS[name]
        key = name + ".geojson"
        meta = profiles[key]
        bounds = [math.floor(x0) - distance, math.floor(y0) - distance,
                  math.ceil(x1) + distance, math.ceil(y1) + distance]
        if (meta["url"] != url or meta["bbox"] != bounds or
                datetime.fromisoformat(meta["downloaded_utc"]).timestamp() < since or
                meta["features"] != len(read_collection(raw / key))):
            raise ValueError(f"{name}: wrong source, outdated, truncated or wrong extent")
    ku = read_collection(raw / "ku_hranica.geojson")
    if not ku or any(str(f["properties"]["nationalCadastalZoningReference"]) != code for f in ku):
        raise ValueError(f"{site}: cadastral reference mismatch")
    files = [raw / f for f in ("ku_hranica.geojson", "osm_intravilan.json", "dmr.tif",
                                "katastre.geojson", "osm.json", "osm_protected.json",
                                "img/hm3.jpg", "img/zmsr.jpg", "img/orto.jpg")]
    masks = sorted((raw / "wms").glob("*.tif"))
    if len(masks) != 25:
        raise ValueError(f"{site}: expected 25 ZBGIS masks, found {len(masks)}")
    files.extend(masks)
    for path in files:
        stat = path.stat()
        if stat.st_mtime < since or not stat.st_size:
            raise ValueError(f"Stale or empty input: {path}")
        profiles[path.relative_to(raw).as_posix()] = {
            "sha256": qa.digest(path),
            "written_utc": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
        }
    return profiles


def rows(tab, name):
    with (tab / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.reader(stream, delimiter=";"))


def outputs(root, limit, *, without_vupop=False):
    """Read back current values from disk. Vector and raster areas have different tolerances."""
    tab = root / "tabulky"
    metrics = {}
    issues = []
    for name in ("ppv", "history"):
        data = read_json(tab / (name + "_qa.json"))
        if data.get("passed") is not True:
            issues.append(name + " failed")
        if data["boundary_m2"] <= 0 or data["features"] <= 0:
            issues.append(name + " empty")
        for key in ("missing_m2", "overlap_m2", "outside_m2"):
            metrics[name + "_" + key] = round(data[key], 5)
            if not 0 <= data[key] <= 1:
                issues.append(f"{name}: {key} {data[key]}")
        area = data["boundary_m2"] / 10000
        if abs(metrics.get("area_ha", area) - area) > 0.0001:
            issues.append("different project boundaries")
        metrics["area_ha"] = round(area, 5)
    kes = read_json(tab / "kes.json")
    project = read_json(tab / "project_qa.json")
    if without_vupop:
        from partial_catalog import SKIPPED, SUPPORTED, REUSED
        if (project.get("mode") != "without-vupop" or set(project.get("skipped", {})) != set(SKIPPED)
                or set(project.get("reused", [])) != set(REUSED)):
            issues.append("Incorrect partial project declaration")
        allowed = {p.relative_to(root).as_posix() for name in SUPPORTED for p in qa.output_paths(root / "mapy", name)}
        if set(project["outputs"]) != allowed | {root.name + ".qgz", "sprava.md"}:
            issues.append("Unexpected output catalog")
        if set(read_json(root / "data/source_qa.json")) != set(GROUPS["geology"]):
            issues.append("Incorrect source list")
    elif project.get("mode", "full") != "full":
        issues.append("Partial project is not a full export")
    metrics["manual_review"] = len(project["issues"])
    metrics["unknown_history_ha"] = round(project["unknown_history_ha"], 3)
    if any(qa.digest(root / path) != checksum for path, checksum in project["outputs"].items()):
        issues.append("Output checksum mismatch")
    for key in ("kc", "kn"):
        metrics[key] = round(kes[key], 5)
        if not 0 <= kes[key] <= 5:
            issues.append(key + " outside 0-5")
    vm = rows(tab, "VM1_bilancia_sucasne_vyuzitie.csv")
    balance = rows(tab, "VZFU_bilancia_druhov_pracovna.csv" if without_vupop else "VZFU_bilancia_druhov.csv")
    metrics["vm1_ha"] = float(vm[-1][2])
    metrics["current_ha"] = float(balance[-1][1])
    metrics["proposed_ha"] = float(balance[-1][3])
    for key, value in (("VM1", metrics["vm1_ha"]), ("VZFU", metrics["current_ha"]), ("KES", kes["p"])):
        if not math.isclose(value, area, rel_tol=0.01, abs_tol=0.05):
            issues.append(f"{key}: area differs from the project by >1%")
    if not math.isclose(metrics["current_ha"], metrics["proposed_ha"], abs_tol=0.1):
        issues.append("VZFU balance mismatch")
    if any(float(row[3]) < -0.01 for row in balance[1:]):
        issues.append("negative proposed area")
    db_path = root / "data" / (root.name + ".gpkg")
    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            issues.append("GeoPackage failed integrity check")
        stored = dict(db.execute("SELECT table_name, srs_id FROM gpkg_geometry_columns"))
        required = GROUPS["geology"] if without_vupop else LAYERS
        for key in (*required, "obvod", "vm1", "hist_vyuzitie", "ppv", "hony", "szo", "biocentra",
                    "biokoridory", "interakcne", "opatrenia", "cesty_navrh"):
            if stored.get(key) != 5514:
                issues.append(f"{key}: missing layer or wrong CRS")
        fields = check_hony(db.execute("SELECT kod, vymera_ha FROM hony"),
                            ((r[0], float(r[1])) for r in rows(tab, "VZFU_hony.csv")[1:]))
        metrics.update(max_hon_ha=fields.maximum, n_hony=fields.count, n_remnants=fields.remnant_count)
        if without_vupop:
            if set(stored).intersection({"bpej_obvod", "nepolnohosp", *GROUPS["vupop"]}):
                issues.append("Unexpected soil or LPIS layer")
            if db.execute("SELECT COUNT(*) FROM hony WHERE tpk IS NOT NULL OR vod_eroz IS NOT NULL "
                          "OR funkcia IS NOT 'neurčená'").fetchone()[0]:
                issues.append("Unexpected classification in draft fields")
            if db.execute("SELECT COUNT(*) FROM opatrenia WHERE kod='OP 6'").fetchone()[0] or db.execute(
                    "SELECT COUNT(*) FROM interakcne WHERE stav='navrhovaný vetrolam'").fetchone()[0]:
                issues.append("Unexpected OP 6 or windbreak proposal")
            if any(row[2] or row[3] or row[4] != "neurčená" for row in rows(tab, "VZFU_hony.csv")[1:]):
                issues.append("Unexpected classification in draft table")
            metrics["szo_ha"] = db.execute("SELECT COALESCE(SUM(vymera_bil_ha),0) FROM szo").fetchone()[0]
            if abs(metrics["szo_ha"] - float(rows(tab, "VZFU_bilancia_SZO.csv")[-1][5])) > 0.00501:
                issues.append("SZO areas differ between saved layer and CSV")
            access = read_json(tab / "network_qa.json")["access"]
            if len(access) != fields.count + fields.remnant_count:
                issues.append("Missing road access checks")
            metrics["access_review"] = sum(1 for entry in access if entry["code"].startswith("Hon ")
                                           and entry["contact_m"] < 150)
            metrics["vm1_other_pct"] = round(100 * float(vm[-2][2]) / metrics["vm1_ha"], 2)
        if metrics["max_hon_ha"] > limit:
            issues.append(f"hon > {limit} ha")
        metrics["biocentres"] = db.execute("SELECT COUNT(*) FROM biocentra").fetchone()[0]
    return metrics, issues


def fingerprint(site):
    """Invalidate a cached pass when the processing code or the YAML changes."""
    import hashlib
    digest = hashlib.sha256()
    for path in [REPO / "run.py", REPO / "sites" / (site + ".yaml"), REPO / "scripts/map_catalog.txt",
                 *sorted((REPO / "scripts").rglob("*.py"))]:
        digest.update(path.relative_to(REPO).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()
