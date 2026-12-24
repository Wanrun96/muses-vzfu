# SPDX-License-Identifier: GPL-3.0-only
"""Export only the independently supportable sheets and an explicitly partial project."""
import csv
from pathlib import Path
import shutil
import traceback

from site_cfg import REPO, WITHOUT_VUPOP, ROOT, SITE
import run_checks as qa
from partial_catalog import MUSES_KEYS, VZFU_KEYS, REUSED, NEW, SUPPORTED


def include_preview(original, target, site):
    """Reuse only four verified sheets of the same acquisition, preserving timestamps."""
    with (original.parent / "_tests/preview_exports.csv").open(encoding="utf-8-sig", newline="") as stream:
        index = {r["sheet"]: r for r in csv.DictReader(stream, delimiter=";") if r["site"] == site}
    if set(index) != set(REUSED) or any(row["error"] for row in index.values()):
        raise ValueError("Missing or incomplete campaign previews")
    for name in REUSED:
        paths = qa.output_paths(original / "mapy", name)
        row = index[name]
        for src, dst in zip(paths, qa.output_paths(target, name)):
            dst.parent.mkdir(exist_ok=True, parents=True)
            shutil.copy2(src, dst)
        pdf, png, _ = qa.output_paths(target, name)
        if qa.digest(pdf) != row["pdf_sha256"] or qa.digest(png) != row["png_sha256"]:
            raise ValueError(f"{name}: verified preview changed")


def main():
    if not WITHOUT_VUPOP:
        raise ValueError("Run via tools/terrain_partial.py")
    import maps_all
    import maps_vzfu
    import layout
    import publish_project

    site = SITE["_slug"]
    root = Path(ROOT)
    target = root / "mapy"
    previous = qa.snapshot(target)
    include_preview(Path(REPO) / "work" / site, target, site)
    errors = []
    for module, keys in ((maps_all, MUSES_KEYS), (maps_vzfu, VZFU_KEYS)):
        for key in keys:
            print(qa.now(), "SHEET", key, flush=True)
            try:
                module.MAPS[key]()
            except Exception:
                traceback.print_exc()
                errors.append(key)
            finally:
                layout.clear_sheet_overrides()
    fresh = {p: stamp for name in NEW for p in qa.output_paths(target, name)
             if (stamp := previous.get(p)) is not None}
    checks = qa.verify_maps(target, fresh)
    missing = {key: checks["incomplete"][key] for key in SUPPORTED if key in checks["incomplete"]}
    if errors or missing or set(checks["complete"]) != set(SUPPORTED):
        raise RuntimeError(f"Partial export failed {errors}, missing {missing}")
    publish_project.report(*publish_project.publish())


if __name__ == "__main__":
    main()
