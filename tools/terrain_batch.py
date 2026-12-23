# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Resumable terrain verification, using python-qgis in a dedicated checkout.

  python tools/terrain_batch.py --prepare --watch   # new clean work/ or resume
  python tools/terrain_batch.py --status            # inspect without running QGIS
  python tools/terrain_batch.py --only t_mojs       # prepared site, retry failures

All work products, logs and manual edits are retained. Data from before the start
of the campaign cannot qualify as a fresh source. Providers retry independently.
"""
import argparse
import csv
from datetime import datetime
import os
import shutil
import sqlite3
import subprocess
import sys
import time

import yaml
from terrain_sources import REPO, WORK, sites
from terrain_audit import fingerprint, inputs, outputs, read_json
import run_checks as qa

OUT = WORK / "_tests"
CAMPAIGN = OUT / "campaign.json"
GROUPS = ("osm", "wms", "terrain", "history", "vupop", "geology")
METRICS = ("area_ha", "vm1_ha", "current_ha", "proposed_ha", "kc", "kn", "max_hon_ha", "biocentres",
           "n_hony", "n_remnants", "manual_review", "unknown_history_ha",
           "ppv_missing_m2", "ppv_outside_m2", "ppv_overlap_m2",
           "history_missing_m2", "history_outside_m2", "history_overlap_m2")


def metadata(site):
    path = REPO / "sites" / (site + ".yaml")
    text = path.read_text(encoding="utf-8-sig")
    config = yaml.safe_load(text)
    if (path.parent / config["pracovny_priecinok"]).resolve() != (WORK / site).resolve():
        raise ValueError(f"{site}: work folder outside the campaign")
    return dict(ku=config["ku"]["nazov"], kod=str(config["ku"]["kod"]),
                celok=text.splitlines()[0].partition(" \u2013 ")[2].rstrip("."),
                limit=float((config.get("vzfu") or {}).get("hon_max_ha", 60)))


def pending(site, since):
    root = WORK / site
    required = {"boundary": root / "tabulky/obvod_vymery.csv",
                **{group: root / (group + ".ready") for group in GROUPS}}
    missing = [key for key, path in required.items() if not path.is_file() or path.stat().st_mtime < since]
    if (root / "preview.busy").is_file():
        missing.append("preview")
    return missing


def progress(order, meta, since, results, active=None):
    rows = []
    for site in order:
        missing = pending(site, since)
        stats = results.get(site, {})
        preview = WORK / site / "preview.json"
        preliminary = read_json(preview) if preview.is_file() else {}
        status = "running" if site == active else stats.get("status", "waiting" if missing else "ready")
        row = dict(site=site, **meta[site], status=status, pending=" ".join(missing),
                   exit=stats.get("exit"), duration_min=stats.get("duration_min"),
                   n_pdf=stats.get("n_pdf", 0), expected=len(qa.CATALOG),
                   preliminary_sheets=len(preliminary.get("completed", [])),
                   preliminary_errors=" | ".join(preliminary.get("errors", [])),
                   errors=" | ".join(stats.get("errors", [])), finished=stats.get("finished"))
        row.update({name: stats.get("metrics", {}).get(name) for name in METRICS})
        rows.append(row)
    path = OUT / "stats.csv"
    try:
        with path.with_suffix(".tmp").open("w", newline="", encoding="utf-8-sig") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]), delimiter=";")
            writer.writeheader()
            writer.writerows(rows)
        path.with_suffix(".tmp").replace(path)
    except PermissionError:
        print("Cannot update stats.csv while it is open for editing", flush=True)
    return rows


def run_site(site, meta, since):
    root = WORK / site
    dst = OUT / site
    dst.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    stats = dict(site=site, meta=meta, started=qa.now(), errors=[], n_pdf=0,
                 exit=1, fingerprint=fingerprint(site), status="failed")
    try:
        sources = inputs(site, meta["kod"], since)
        qa.write_json(dst / "sources.json", sources)
        before = set((root / "log").glob("run_*.json"))
        previous = qa.snapshot(root / "mapy")
        required = ["ppv_qa.json", "history_qa.json", "network_qa.json", "project_qa.json",
                    "kes.json", "VM1_bilancia_sucasne_vyuzitie.csv",
                    "VZFU_hony.csv", "VZFU_bilancia_druhov.csv", "VZFU_bilancia_SZO.csv"]
        stamps = {root / "tabulky" / name: qa.stamp(root / "tabulky" / name) for name in required}
        env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONUTF8="1", KP_SITE=site, OPENBLAS_NUM_THREADS="1",
                   QT_QPA_PLATFORM="offscreen")
        # Previous independent stages include GRASS and Bpv. The normal runner re-imports
        # service responses, then executes all dependent stages, including both map sets.
        cmd = [sys.executable, "run.py", "--site", site, "--steps", "priprava", "vm1", "historia",
               "muses", "vzfu", "mapy", "projekt"]
        with (dst / "stdout.txt").open("a", encoding="utf-8") as log:
            print(stats["started"], *cmd, file=log, flush=True)
            result = subprocess.call(cmd, cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT)
        stats["process_exit"] = result
        maps = qa.verify_maps(root / "mapy", previous)
        stats.update(maps=maps, n_pdf=len(maps["complete"]), missing_sheets=len(maps["incomplete"]))
        reports = set((root / "log").glob("run_*.json")) - before
        if len(reports) != 1:
            raise RuntimeError(f"Expected one fresh run report, found {len(reports)}")
        report = reports.pop()
        run = read_json(report)
        stats.update(log=run["log"], report=str(report), scripts=run["scripts"])
        if result or run["status"] != "passed" or maps["incomplete"]:
            stats["errors"].extend(run["errors"] or [f"run failed, exit={result}, {stats['n_pdf']} complete sheets"])
        else:
            for path, stamp in stamps.items():
                if not path.is_file() or qa.stamp(path) == stamp:
                    raise ValueError(f"Missing or unchanged: {path.name}")
            metrics, errors = outputs(root, meta["limit"])
            stats.update(metrics=metrics, errors=errors)
            if fingerprint(site) != stats["fingerprint"]:
                stats["errors"].append("Processing code or configuration changed during this run")
        stats["data_txt"] = {"bpv_offset.txt": (root / "data/bpv_offset.txt").read_text(encoding="ascii")}
        shutil.copytree(root / "tabulky", dst / "tabulky", dirs_exist_ok=True)
    except (OSError, ValueError, RuntimeError, sqlite3.Error, KeyError, TypeError, IndexError) as exc:
        stats["errors"].append(f"{type(exc).__name__}: {exc}")
    if not stats["errors"] and stats["n_pdf"] == len(qa.CATALOG):
        stats.update(status="passed", exit=0)
    stats.update(finished=qa.now(), duration_min=round((time.monotonic() - started) / 60, 2))
    qa.write_json(dst / "stats.json", stats)
    return stats


def start_workers():
    workers = {}
    groups = {name: ["terrain_collect.py", name, "--watch"] for name in ("boundaries", "osm", "wms")}
    groups.update({name: ["terrain_sources.py", name] for name in ("vupop", "geology")})
    groups["precompute"] = ["terrain_precompute.py", "--watch"]
    for name, args in groups.items():
        cmd = [sys.executable, str(REPO / "tools" / args[0]), *args[1:]]
        with (OUT / (name + ".log")).open("a", encoding="utf-8") as log:
            workers[name] = subprocess.Popen(cmd, cwd=REPO, stdout=log, stderr=subprocess.STDOUT)
    return workers


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    order = sites()
    parser.add_argument("--only", nargs="+", choices=order)
    parser.add_argument("--prepare", action="store_true", help="Start acquisition workers for the full list")
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--min-free-gb", type=int, default=20)
    args = parser.parse_args()
    if args.prepare and (args.status or not args.watch or args.only):
        parser.error("--prepare needs --watch and the full set of sites")
    selected = args.only or order
    meta = {site: metadata(site) for site in order}
    OUT.mkdir(parents=True, exist_ok=True)
    if not CAMPAIGN.is_file():
        if not args.prepare or any((WORK / site / "data").exists() for site in order):
            parser.error("Use --prepare --watch in a clean, dedicated work tree to obtain fresh data")
        qa.write_json(CAMPAIGN, {"started_utc": qa.now(), "sites": order})
    campaign = read_json(CAMPAIGN)
    since = datetime.fromisoformat(campaign["started_utc"]).timestamp()
    if order != campaign["sites"]:
        raise ValueError("Site order differs from the original campaign")
    results = {}
    for site in order:
        stats_path = OUT / site / "stats.json"
        if not stats_path.is_file() or stats_path.stat().st_mtime < since:
            continue
        data = read_json(stats_path)
        if data.get("status") == "passed":
            if (data.get("fingerprint") != fingerprint(site) or pending(site, since)
                    or qa.verify_maps(WORK / site / "mapy", {})["incomplete"]):
                data["status"] = "stale"
                data["errors"] = ["Code, configuration, inputs or outputs changed"]
        results[site] = data
    if args.status:
        from collections import Counter
        rows = progress(order, meta, since, results)
        print(Counter(r["status"] for r in rows))
        print({k: sum(k not in r["pending"].split() for r in rows) for k in ("boundary", *GROUPS)})
        return 0
    workers = start_workers() if args.prepare else {}
    finished = {site for site, data in results.items() if data["status"] == "passed"}
    last = None
    while not (WORK / "PAUSE_batch").exists():
        rows = progress(order, meta, since, results)
        current = tuple(sum(k not in r["pending"].split() for r in rows) for k in ("boundary", *GROUPS))
        if last != current:
            print(qa.now(), dict(zip(("boundary", *GROUPS), current)), flush=True)
            last = current
        for site in selected:
            if site in finished or pending(site, since):
                continue
            if (WORK / "PAUSE_batch").exists() or shutil.disk_usage(WORK).free < args.min_free_gb * 2**30:
                return 2
            print(qa.now(), "START", site, flush=True)
            progress(order, meta, since, results, site)
            result = results[site] = run_site(site, meta[site], since)
            finished.add(site)
            progress(order, meta, since, results)
            print(qa.now(), site, result["status"], result["n_pdf"], result["errors"], flush=True)
        if not args.watch or all(s in finished for s in selected):
            break
        for name, worker in workers.items():
            if worker.poll() not in (0, None):
                print("Worker stopped:", name, worker.returncode, flush=True)
                return 2
        time.sleep(30)
    return int(any(results.get(s, {}).get("status") != "passed" for s in selected))


if __name__ == "__main__":
    raise SystemExit(main())
