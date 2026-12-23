# SPDX-License-Identifier: GPL-3.0-only
"""Read back local QGIS projects, PDF pages and PNG previews using an independent renderer.

Run with a Python environment containing Pillow and PyMuPDF. No PyQGIS is needed.
"""
import argparse
import csv
from datetime import datetime
import json
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

from PIL import Image
import pymupdf

from terrain_sources import WORK, sites
from terrain_preview import NAMES
import run_checks as qa

PAPER_MM = {"A4": (210, 297), "A3": (297, 420), "A2": (420, 594),
            "A1": (594, 841), "A0": (841, 1189)}


def project_layers(root, project, start):
    if project.stat().st_mtime < start:
        raise ValueError("project predates run")
    with zipfile.ZipFile(project) as archive:
        if archive.testzip() is not None:
            raise ValueError("bad project ZIP")
        qgs, = [name for name in archive.namelist() if name.endswith(".qgs")]
        xml = ET.fromstring(archive.read(qgs))
    layers = xml.findall("./projectlayers/maplayer")
    if not layers:
        raise ValueError("empty project")
    for layer in layers:
        src = layer.findtext("datasource", "").split("|", 1)[0]
        path = (root / src).resolve()
        if Path(src).is_absolute() or not path.is_relative_to(root.resolve()) or not path.is_file():
            raise ValueError(f"unresolved or non-portable source {src}")
    return len(layers)


def page(root, name, start):
    pdf, png, report = qa.output_paths(root / "mapy", name)
    if any(p.stat().st_mtime < start for p in (pdf, png, report)):
        raise ValueError("stale output")
    info = json.loads(report.read_text(encoding="utf-8"))
    if (info["validation"] != "passed" or info["territory_clipped"] or not info["checks"]
            or any(value != "passed" for value in info["checks"].values())):
        raise ValueError("layout checks failed")
    with pymupdf.open(pdf) as doc:
        if len(doc) != 1 or doc.is_repaired or not doc.is_pdf:
            raise ValueError("not a single intact PDF page")
        sheet = doc[0]
        width, height = sheet.rect.width, sheet.rect.height
        dims = PAPER_MM[info["page_format"]]
        if (any(abs(pt * 25.4 / 72 - mm) > 1 for pt, mm in zip(sorted([width, height]), dims))
                or (width > height) != (info["orientation"] == "landscape")):
            raise ValueError("PDF dimensions differ from layout")
        if sheet.get_pixmap(dpi=24).is_unicolor:
            raise ValueError("empty PDF page")
    with Image.open(png) as preview:
        if preview.format != "PNG" or abs(preview.width / preview.height - width / height) > 0.005:
            raise ValueError("invalid preview format or aspect ratio")
        preview.verify()
    with Image.open(png) as preview:
        low, high = preview.convert("L").getextrema()
        if low == high:
            raise ValueError("empty PNG")
    return dict(paper=info["page_format"], orientation=info["orientation"],
                scale=info["scale"], warnings=" | ".join(info["warnings"]),
                pdf_sha256=qa.digest(pdf), png_sha256=qa.digest(png))


def audit(site, preview):
    root = WORK / site
    report = root / "preview.json" if preview else WORK / "_tests" / site / "stats.json"
    project = root / ("podklady.qgz" if preview else site + ".qgz")
    names = NAMES if preview else qa.CATALOG
    errors = (OSError, RuntimeError, KeyError, ValueError, TypeError, ET.ParseError, zipfile.BadZipFile)
    try:
        meta = json.loads(report.read_text(encoding="utf-8"))
        if meta["site"] != site or meta["status"] != "passed":
            raise ValueError("no successful run")
        start = datetime.fromisoformat(meta["started"]).timestamp()
        if any((root / (key + ".ready")).stat().st_mtime > start for key in ("osm", "terrain", "history")):
            raise ValueError("sources updated since export")
        count = project_layers(root, project, start)
    except errors as exc:
        yield dict(site=site, sheet="", error=str(exc))
        return
    for name in names:
        row = dict(site=site, sheet=name, layers=count, error="")
        try:
            row.update(page(root, name, start))
        except errors as exc:
            row["error"] = str(exc)
        yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true", help="Only check the four preliminary sheets")
    parser.add_argument("--only", nargs="+", choices=sites())
    args = parser.parse_args()
    order = args.only or sites()
    out = "preview_exports" if args.preview else "exports"
    destination = WORK / "_tests" / (out + ("_subset" if args.only else "") + ".csv")
    fields = ["site", "sheet", "layers", "paper", "orientation", "scale",
              "pdf_sha256", "png_sha256", "warnings", "error"]
    destination.parent.mkdir(exist_ok=True, parents=True)
    total = failed = 0
    with destination.with_suffix(".tmp").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, delimiter=";")
        writer.writeheader()
        for site in order:
            rows = list(audit(site, args.preview))
            writer.writerows(rows)
            stream.flush()
            issues = [row["error"] for row in rows if row["error"]]
            total += len(rows) - len(issues)
            failed += len(issues)
            print(site, "verified", len(rows) - len(issues), "errors", issues, flush=True)
    destination.with_suffix(".tmp").replace(destination)
    print("verified sheets", total, "errors", failed)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
