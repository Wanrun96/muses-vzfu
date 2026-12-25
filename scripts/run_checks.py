# SPDX-License-Identifier: GPL-3.0-only
"""Run-level QA independent of PyQGIS, including output freshness and safe backups."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3

CATALOG = tuple(Path(__file__).with_name("map_catalog.txt").read_text(encoding="utf-8").splitlines())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def stamp(path):
    try:
        info = path.stat()
        return info.st_mtime_ns, info.st_size, info.st_ino
    except FileNotFoundError:
        return None


def output_paths(root, name):
    return [root / (name + ".pdf"), root / "nahlad" / (name + ".png"),
            root / (name + ".layout.json")]


def snapshot(root):
    return {path: stamp(path) for name in CATALOG for path in output_paths(root, name)}


def portable_exports(root, sheets):
    """Publish report paths relative to the calculation, independent of the export PC."""
    for name in sheets:
        pdf, png, report = output_paths(Path("mapy"), name)
        path = root / report
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        export = data.setdefault("export", {})
        paths = {"pdf_path": pdf.as_posix(), "png_path": png.as_posix()}
        if any(export.get(k) != v for k, v in paths.items()):
            export.update(paths)
            write_json(path, data)


def verify_maps(root, previous, catalog=CATALOG):
    complete, incomplete = [], {}
    for name in catalog:
        pdf, png, report = output_paths(root, name)
        issues = []
        for path in (pdf, png, report):
            now = stamp(path)
            if not now or not now[1]:
                issues.append("missing " + path.name)
            elif now == previous.get(path):
                issues.append("stale " + path.name)
        if not issues:
            try:
                with pdf.open("rb") as stream:
                    if stream.read(5) != b"%PDF-":
                        issues.append("invalid PDF")
                with png.open("rb") as stream:
                    if stream.read(8) != b"\x89PNG\r\n\x1a\n":
                        issues.append("invalid PNG")
                quality = json.loads(report.read_text(encoding="utf-8"))
                if not isinstance(quality, dict) or quality.get("validation") != "passed":
                    issues.append("layout validation did not pass")
            except (OSError, ValueError) as exc:
                issues.append(str(exc))
        if issues:
            incomplete[name] = issues
        else:
            complete.append(name)
    return dict(expected=len(catalog), complete=complete, incomplete=incomplete)


def archive_omitted_maps(root, run_id, omitted):
    """Keep earlier full-run sheets out of a partial delivery, preserving their originals."""
    maps = root / "mapy"
    archive = root / "backups" / run_id / "mapy"
    for name in omitted:
        for path in output_paths(maps, name):
            if not path.is_file():
                continue
            target = archive / path.relative_to(maps)
            if (not path.resolve().is_relative_to(root.resolve()) or
                    not target.resolve().is_relative_to(root.resolve()) or target.exists()):
                raise ValueError(f"Cannot safely archive {path}")
            target.parent.mkdir(parents=True, exist_ok=True)
            path.rename(target)


def backup_proposal(root, gpkg, run_id):
    """Snapshot an existing design including pending SQLite WAL data before recomputation."""
    if not gpkg.is_file():
        return None
    with closing(sqlite3.connect(gpkg.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)) as src:
        existing = src.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND "
            "name IN ('biocentra','biokoridory','interakcne','hony','hist_vyuzitie','opatrenia','ppv','vm1')"
        ).fetchone()
        if existing is None:
            return None
        dst = root / "backups" / run_id
        dst.mkdir(parents=True, exist_ok=False)
        with closing(sqlite3.connect(dst / gpkg.name)) as target:
            src.backup(target)
            if target.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("Backup integrity check failed")
    if (root / "tabulky").is_dir():
        shutil.copytree(root / "tabulky", dst / "tabulky")
    return str(dst)


def input_manifest(root, without_vupop=False):
    from source_catalog import GROUPS

    raw = root / "data" / "raw"
    records = {}
    for path in sorted(raw.glob("*.geojson.source.json")):
        if without_vupop and path.name.removesuffix(".geojson.source.json") in GROUPS["vupop"]:
            continue
        record = json.loads(path.read_text(encoding="utf-8"))
        source = raw / path.name.removesuffix(".source.json")
        if digest(source) != record.get("sha256"):
            raise ValueError(f"{source.name}: checksum mismatch")
        records[source.name] = record
    return records


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def now():
    return datetime.now(timezone.utc).isoformat()
