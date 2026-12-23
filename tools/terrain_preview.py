# SPDX-License-Identifier: GPL-3.0-only
"""Test four independent sheets while the official soil and geology services recover.

Run in a dedicated campaign with python-qgis. Only these four sheets can use
cadastral, OSM and DMR inputs alone. These checks do not count as a full run.
"""
import argparse
import os
import shutil
import subprocess
import sys
import time

from terrain_sources import WORK, REPO, sites
import run_checks as qa

NAMES = ("B_UM_1_sirsie_vztahy", "VZFU/A_UM_1_sirsie_vztahy",
         "VZFU/A_UM_3a_digitalny_model_reliefu", "VZFU/A_UM_3b_expozicia_reliefu")


def awaiting_sources(root):
    return not all((root / (name + ".ready")).exists() for name in ("geology", "vupop"))


def check(site):
    root = WORK / site
    env = dict(os.environ, PYTHONUNBUFFERED="1", KP_SITE=site, PYTHONUTF8="1", OPENBLAS_NUM_THREADS="1",
               QT_QPA_PLATFORM="offscreen")
    previous = qa.snapshot(root / "mapy")
    summary = dict(site=site, started=qa.now(), completed=[], status="failed", errors=[])
    commands = [
        ["prep_base.py"], ["maps_all.py", "1"], ["maps_vzfu.py", "A1", "A3a", "A3b"],
        ["publish_project.py", "--preview"],
    ]
    with (root / "preview.log").open("a", encoding="utf-8") as log:
        for command in commands:
            print(qa.now(), *command, file=log, flush=True)
            result = subprocess.call([sys.executable, *command], cwd=REPO / "scripts",
                                     env=env, stdout=log, stderr=subprocess.STDOUT)
            if result:
                summary["errors"].append(f"{command[0]}: {result}")
                break
    sheets = qa.verify_maps(root / "mapy", previous)
    summary["completed"] = [s for s in NAMES if s in sheets["complete"]]
    summary["errors"].extend(f"{s}: {sheets['incomplete'][s]}" for s in NAMES if s in sheets["incomplete"])
    if not summary["errors"]:
        summary["status"] = "passed"
    summary["finished"] = qa.now()
    qa.write_json(root / "preview.json", summary)
    print(qa.now(), site, summary["status"], len(summary["completed"]), summary["errors"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    order = sites()
    while not (WORK / "PAUSE_preview").exists():
        pending = []
        for site in order:
            root = WORK / site
            if (root / "preview.json").exists() or not awaiting_sources(root):
                continue
            if (WORK / "PAUSE_preview").exists() or shutil.disk_usage(WORK).free < 20 * 2**30:
                return 2
            if not all((root / (key + ".ready")).is_file() for key in ("osm", "terrain", "history")):
                pending.append(site)
                continue
            if (root / "data/source_qa.json").exists():
                continue
            lock = root / "preview.busy"
            with lock.open("x") as stream:
                stream.write(qa.now())
            try:
                if awaiting_sources(root):
                    print(qa.now(), "START", site, flush=True)
                    check(site)
            finally:
                lock.unlink(missing_ok=True)
        if not args.watch or not pending:
            return 0
        time.sleep(45)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
