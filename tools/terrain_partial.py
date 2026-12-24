# SPDX-License-Identifier: GPL-3.0-only
"""Run the 71-site campaign without VÚPOP in work/bez_vupop.

Use python-qgis. Only the optional acquire stage contacts services.
Each site runs in a separate process. Failed jobs are recorded, not retried in a loop.
"""
import argparse
from datetime import datetime
import gc
import os
from pathlib import Path
import runpy
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import closing

from terrain_sources import sites, REPO, WORK, GROUPS
from terrain_audit import inputs, read_json
from terrain_batch import metadata, pending, CAMPAIGN
import run_checks as qa

BASE = WORK / "bez_vupop"
SCRIPTS = REPO / "scripts"
STAGES = ("base", "design", "maps")
MODE = "without-vupop"
ACQUISITION = (("terrain_collect.py", "boundaries"), ("terrain_collect.py", "osm"),
               ("terrain_collect.py", "wms"), ("terrain_sources.py", "geology", "--once"),
               ("terrain_precompute.py",), ("terrain_inspect.py",), ("terrain_preview.py",))


def acquire(order):
    """Prepare a fresh isolated campaign. Never start the VÚPOP worker or full batch."""
    CAMPAIGN.parent.mkdir(parents=True, exist_ok=True)
    if not CAMPAIGN.is_file():
        if any((WORK / site / "data").exists() for site in order):
            raise ValueError("A new campaign requires a clean terrain workspace")
        qa.write_json(CAMPAIGN, {"started_utc": qa.now(), "sites": order})
    if read_json(CAMPAIGN)["sites"] != order:
        raise ValueError("Campaign order changed")
    for script, *args in ACQUISITION:
        subprocess.run([sys.executable, str(REPO / "tools" / script), *args], cwd=REPO, check=True)
    return 0


def prepare(site, root):
    source = WORK / site
    campaign = read_json(CAMPAIGN)
    since = datetime.fromisoformat(campaign["started_utc"]).timestamp()
    missing = set(pending(site, since)) - {"vupop"}
    if missing or site not in campaign["sites"] or read_json(source / "preview.json")["status"] != "passed":
        raise RuntimeError(f"Unverified site or missing inputs: {missing}")
    profiles = inputs(site, metadata(site)["kod"], since, required=GROUPS["geology"])
    record_path = WORK / "_tests" / site / "preliminary_sources.json"
    if not record_path.exists():
        record_path.parent.mkdir(parents=True, exist_ok=True)
        qa.write_json(record_path, {k: v for k, v in profiles.items() if "written_utc" in v})
    recorded = read_json(record_path)
    if len(recorded) != 34 or any(profiles[key]["sha256"] != item["sha256"] for key, item in recorded.items()):
        raise ValueError("Inputs differ from verified campaign")
    original = source / "data"
    data = root / "data"
    db = original / f"{site}.gpkg"
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        tables = {r[0] for r in conn.execute("SELECT table_name FROM gpkg_contents")}
        if tables.intersection({"vm1", "vm1_raw", "hony", "ppv", *GROUPS["vupop"]}):
            raise ValueError("Requires the clean cadastral/OSM preview database")
    if (data / "posudene.gpkg").exists():
        raise ValueError("Preserve manually reviewed layers in a separate folder")
    # Keep every editable file and all project sources separate from the full campaign.
    data.mkdir(exist_ok=True)
    for name in (db.name, "zbgis_wms.gpkg", "obvod_z_ku.gpkg", "bpv_offset.txt"):
        shutil.copy2(original / name, data / name)
    shutil.copytree(original / "raster", data / "raster", dirs_exist_ok=True)
    raw = data / "raw"
    names = [*profiles, "wms-ps_ProtectedSite.geojson",
             *(f"{n}.geojson.source.json" for n in GROUPS["geology"])]
    for name in names:
        dest = raw / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original / "raw" / name, dest)
    for name, row in profiles.items():
        if qa.digest(raw / name) != row["sha256"]:
            raise ValueError("Input changed during copy: " + name)
    tab = root / "tabulky"
    tab.mkdir(exist_ok=True)
    shutil.copy2(source / "tabulky/obvod_vymery.csv", tab / "obvod_vymery.csv")
    qa.write_json(root / "sources.json", dict(mode=MODE, skipped=GROUPS["vupop"], sources=profiles))


def run_scripts(names):
    for name in names:
        print(qa.now(), name, flush=True)
        runpy.run_path(str(SCRIPTS / name), run_name="__main__")
        gc.collect()


def execute(site, stage):
    root = BASE / site
    if os.environ.get("KP_SITE") != site or os.environ.get("KP_TERRAIN_MODE") != MODE:
        raise RuntimeError("Run via terrain_partial.py")
    if stage == "base":
        prepare(site, root)
        run_scripts(["prep1.py", "build_vm1.py", "step1_layers.py", "build_hist.py"])
        tab = root / "tabulky"
        for name in ("vm1", "history"):
            if read_json(tab / (name + "_qa.json"))["passed"] is not True:
                raise ValueError(f"{name} audit failed")
    elif stage == "design":
        run_scripts(["build_design.py", "step5_ihlic.py", "step3_kes.py", "step3_ev.py", "build_vzfu.py"])
    elif stage == "maps":
        run_scripts(["publish_partial.py"])


def result(site, stage):
    path = BASE / site / (stage + ".json")
    return read_json(path) if path.is_file() else {}


def verify_inputs(root, since):
    """Recheck the 34 base inputs and seven geological files in the exported site."""
    bundle = read_json(root / "sources.json")
    if bundle["mode"] != MODE or set(bundle["skipped"]) != set(GROUPS["vupop"]):
        raise ValueError("Wrong set of excluded data sources")
    profiles = bundle["sources"]
    original = read_json(WORK / "_tests" / root.name / "preliminary_sources.json")
    geology = {name + ".geojson" for name in GROUPS["geology"]}
    if len(original) != 34 or set(profiles) != set(original) | geology or set(original) & geology:
        raise ValueError("Wrong set of inputs")
    counts = read_json(root / "data/source_qa.json")
    raw = root / "data/raw"
    for name, row in profiles.items():
        if name in geology:
            written = row["downloaded_utc"]
            if counts[Path(name).stem] != row["features"] or row != read_json(raw / (name + ".source.json")):
                raise ValueError("Inconsistent geology source: " + name)
        else:
            written = row["written_utc"]
            if row["sha256"] != original[name]["sha256"]:
                raise ValueError("Different campaign source: " + name)
        if datetime.fromisoformat(written).timestamp() < since or qa.digest(raw / name) != row["sha256"]:
            raise ValueError("Stale or changed source: " + name)


def run_site(site, stage):
    root = BASE / site
    root.mkdir(exist_ok=True)
    record = dict(site=site, mode=MODE, stage=stage, started=qa.now(), status="running")
    path = root / (stage + ".json")
    print(record["started"], site, stage, "START", flush=True)
    qa.write_json(path, record)
    with (root / (stage + ".log")).open("a", encoding="utf-8") as log:
        print(record["started"], stage, file=log, flush=True)
        code = subprocess.call(
            [sys.executable, str(Path(__file__).resolve()), "--worker", site, "--stage", stage],
            cwd=SCRIPTS, stdout=log, stderr=subprocess.STDOUT,
            env=dict(os.environ, KP_SITE=site, KP_TERRAIN_MODE=MODE, PYTHONUNBUFFERED="1",
                     PYTHONUTF8="1", OPENBLAS_NUM_THREADS="1", QT_QPA_PLATFORM="offscreen"))
    record.update(finished=qa.now(), exit=code, status="passed" if code == 0 else "failed")
    qa.write_json(path, record)
    print(record["finished"], site, stage, record["status"], code, flush=True)
    return code


def main():
    order = sites()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("acquire", *STAGES), required=True)
    parser.add_argument("--worker", choices=order, help=argparse.SUPPRESS)
    parser.add_argument("--only", nargs="+", choices=order)
    parser.add_argument("--redo", action="store_true", help="Repeat a completed stage of the selected sites")
    parser.add_argument("--follow", action="store_true", help="Follow an active preceding stage")
    args = parser.parse_args()
    stage = args.stage
    if stage == "acquire":
        if args.worker or args.only or args.redo or args.follow:
            parser.error("Use --stage acquire by itself on a dedicated campaign")
        return acquire(order)
    if args.worker:
        execute(args.worker, stage)
        return 0
    if args.redo and not args.only:
        parser.error("--redo requires --only")
    BASE.mkdir(parents=True, exist_ok=True)
    errors = 0
    for site in args.only or order:
        if result(site, stage).get("status") == "passed" and not args.redo:
            continue
        required = STAGES[:STAGES.index(stage)]
        if args.follow:
            limit = time.monotonic() + 3600
            while time.monotonic() < limit and required:
                status = [result(site, p).get("status") for p in required]
                if "failed" in status or all(item == "passed" for item in status):
                    break
                if (BASE / ("PAUSE_" + stage)).exists():
                    return 2
                time.sleep(5)
        if any(result(site, p).get("status") != "passed" for p in required):
            print(site, "missing prerequisite", flush=True)
            errors += 1
            continue
        if (BASE / ("PAUSE_" + stage)).exists() or shutil.disk_usage(WORK).free < 20 * 2**30:
            return 2
        if args.redo:
            later = STAGES[STAGES.index(stage) + 1:]
            if any(result(site, p).get("status") == "running" for p in (stage, *later)):
                raise RuntimeError(f"{site}: cannot redo while a dependent stage is active")
            for name in (*later, "audit"):
                record = result(site, name)
                if record:
                    record["status"] = "stale"
                    qa.write_json(BASE / site / (name + ".json"), record)
        errors += int(run_site(site, stage) != 0)
    print("FINISHED", stage, "failures", errors, flush=True)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
