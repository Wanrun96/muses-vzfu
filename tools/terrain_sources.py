# SPDX-License-Identifier: GPL-3.0-only
"""Acquire fresh ArcGIS datasets as soon as the respective provider recovers.

Run with python-qgis. Only use this in a dedicated terrain workspace. All
sites share a single retry loop per service, never a request storm per site.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

REPO = Path(__file__).resolve().parents[1]
WORK = REPO / "work"
sys.path.insert(0, str(REPO / "scripts"))
from source_catalog import GROUPS, LAYERS  # noqa: E402


def sites():
    order = (REPO / "sites/t_order.txt").read_text(encoding="utf-8-sig").split()
    if len(set(order)) != 71 or len(order) != 71 or not all(
        x.startswith("t_") and x.replace("_", "").isalnum() and (REPO / "sites" / (x + ".yaml")).is_file()
        for x in order
    ):
        raise ValueError("Invalid site list")
    return order


def probe(url):
    request = urllib.request.Request(url + "?f=json", headers={"User-Agent": "muses-vzfu-terrain"})
    with urllib.request.urlopen(request, timeout=20) as response:
        meta = json.load(response)
    if not meta.get("fields") or meta.get("error"):
        raise ValueError("Provider did not return layer metadata")


def verified_source(path):
    try:
        meta = json.loads(Path(str(path) + ".source.json").read_text(encoding="utf-8"))
        return meta["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    except (OSError, KeyError, ValueError):
        return False


def run(provider, wait, once=False):
    layers = GROUPS[provider]
    url = LAYERS[layers[0]][0]
    order = sites()
    while not (WORK / ("PAUSE_" + provider)).exists():
        pending = [s for s in order if not (WORK / s / (provider + ".ready")).exists()]
        if not pending:
            print("COMPLETE", provider, len(order), flush=True)
            return 0
        try:
            probe(url)
        except (OSError, ValueError) as exc:
            print(time.strftime("%Y-%m-%d %H:%M:%S"), provider, "waiting", str(exc)[:160],
                  "pending", len(pending), flush=True)
            if once:
                return 1
            time.sleep(wait)
            continue
        failures = 0
        for site in pending:
            if (WORK / ("PAUSE_" + provider)).exists():
                return 2
            root = WORK / site
            if not (root / "tabulky/obvod_vymery.csv").is_file():
                continue
            print(time.strftime("%H:%M:%S"), provider, site, flush=True)
            with (root / (provider + ".log")).open("a", encoding="utf-8") as log:
                code = subprocess.call(
                    [sys.executable, str(REPO / "scripts/fetch.py"), *layers], cwd=REPO,
                    env=dict(os.environ, KP_SITE=site, PYTHONUTF8="1", PYTHONUNBUFFERED="1"),
                    stdout=log, stderr=subprocess.STDOUT,
                )
            if code == 0 and all(verified_source(root / "data/raw" / (name + ".geojson")) for name in layers):
                (root / (provider + ".ready")).write_text(time.strftime("%Y-%m-%d %H:%M:%S"))
                failures = 0
            else:
                failures += 1
                print(time.strftime("%H:%M:%S"), "FAILED", site, provider, flush=True)
                if failures >= 2:
                    break
        if once:
            return int(any(not (WORK / s / (provider + ".ready")).exists() for s in order))
        if any(not (WORK / s / (provider + ".ready")).exists() for s in order):
            time.sleep(wait if failures else 20)
    return 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=GROUPS)
    parser.add_argument("--retry-seconds", type=int, default=300)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    raise SystemExit(run(args.provider, max(60, args.retry_seconds), args.once))
