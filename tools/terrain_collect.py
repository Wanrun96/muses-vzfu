# SPDX-License-Identifier: GPL-3.0-only
"""Download the boundary, OSM and ZBGIS for terrain sites in an isolated work tree."""
import argparse
import os
import shutil
import subprocess
import sys
import time

from terrain_sources import REPO, WORK, sites

GROUPS = ("boundaries", "osm", "wms")


def ready(site, group):
    root = WORK / site
    if group == "boundaries":
        return (root / "tabulky/obvod_vymery.csv").is_file() and (root / "data" / (site + ".gpkg")).is_file()
    return (root / (group + ".ready")).is_file()


def download(site, group):
    root = WORK / site
    root.mkdir(exist_ok=True, parents=True)
    env = dict(os.environ, KP_SITE=site, PYTHONUNBUFFERED="1", PYTHONUTF8="1",
               OPENBLAS_NUM_THREADS="1", QT_QPA_PLATFORM="offscreen")
    steps = {
        "boundaries": [["run.py", "--site", site, "--steps", "obvod_ku", "obvod"]],
        "wms": [["scripts/fetch_wms.py"], ["scripts/getimg.py"]],
        "osm": [["scripts/fetch2.py"], ["scripts/osm_protected.py"]],
    }
    with (root / (group + ".log")).open("a", encoding="utf-8") as log:
        for args in steps[group]:
            print(time.strftime("%Y-%m-%d %H:%M:%S"), site, *args, file=log, flush=True)
            result = subprocess.call([sys.executable, *args], env=env, cwd=REPO,
                                     stdout=log, stderr=subprocess.STDOUT)
            if result:
                return False
    if group != "boundaries":
        (root / (group + ".ready")).write_text(time.strftime("%Y-%m-%d %H:%M:%S"))
    return ready(site, group)


def collect(group, watch):
    order = sites()
    retry = {}
    while True:
        pending = [site for site in order if not ready(site, group)]
        if not pending:
            print("COMPLETE", group, len(order), flush=True)
            return 0
        for site in pending:
            if (WORK / ("PAUSE_" + group)).exists() or shutil.disk_usage(WORK).free < 20 * 2**30:
                return 2
            if (group != "boundaries" and not ready(site, "boundaries")) or time.time() < retry.get(site, 0):
                continue
            print(time.strftime("%H:%M:%S"), group, site, flush=True)
            ok = download(site, group)
            print(time.strftime("%H:%M:%S"), site, "ready" if ok else "FAILED", flush=True)
            if not ok:
                retry[site] = time.time() + 300
        if not watch:
            return int(not all(ready(site, group) for site in order))
        time.sleep(15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=GROUPS)
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    raise SystemExit(collect(args.group, args.watch))
