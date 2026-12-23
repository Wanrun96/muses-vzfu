# SPDX-License-Identifier: GPL-3.0-only
"""Run independent, non-destructive preparation while waiting for ArcGIS."""
import argparse
import os
import subprocess
import sys
import time

from terrain_sources import REPO, WORK, sites


def run_step(site, group, commands):
    root = WORK / site
    env = dict(os.environ, KP_SITE=site, PYTHONUTF8="1", PYTHONUNBUFFERED="1",
               OPENBLAS_NUM_THREADS="1", QT_QPA_PLATFORM="offscreen")
    print(time.strftime("%H:%M:%S"), site, group, flush=True)
    with (root / f"{group}.log").open("a", encoding="utf-8") as output:
        for command in commands:
            result = subprocess.call([sys.executable, *command], cwd=REPO, env=env,
                                     stdout=output, stderr=subprocess.STDOUT)
            if result:
                print("FAILED", site, command, result, flush=True)
                return False
    (root / f"{group}.ready").write_text(time.strftime("%Y-%m-%d %H:%M:%S"))
    print(time.strftime("%H:%M:%S"), site, group, "ready", flush=True)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true")
    args = parser.parse_args()
    order = sites()
    stages = {"terrain": ("osm", [["scripts/prep2.py"], ["run.py", "--site", None, "--steps", "bpv", "ls"]]),
              "history": ("wms", [["scripts/hist_detect.py"]])}
    failed = set()
    while not (WORK / "PAUSE_precompute").exists():
        pending = 0
        for site in order:
            root = WORK / site
            for group, (depends, commands) in stages.items():
                if (root / f"{group}.ready").exists() or (site, group) in failed:
                    continue
                pending += 1
                if not (root / f"{depends}.ready").exists():
                    continue
                if (WORK / "PAUSE_precompute").exists():
                    return 2
                cmd = [[x if x is not None else site for x in line] for line in commands]
                if not run_step(site, group, cmd):
                    failed.add((site, group))
        if not pending or not args.watch:
            break
        time.sleep(20)
    print("Precompute stopped, failed:", sorted(failed), flush=True)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
