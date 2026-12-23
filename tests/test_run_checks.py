# SPDX-License-Identifier: GPL-3.0-only
"""Run contracts without a QGIS installation or a service connection."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import run_checks as qa  # noqa: E402
from source_catalog import read_collection  # noqa: E402


class RunChecksTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_map_catalog_and_current_exports(self):
        self.assertEqual(len(set(qa.CATALOG)), 39)
        self.assertEqual(sum(name.startswith("VZFU/") for name in qa.CATALOG), 26)
        initial = qa.snapshot(self.root)
        for name in qa.CATALOG:
            paths = qa.output_paths(self.root, name)
            for path in paths:
                path.parent.mkdir(parents=True, exist_ok=True)
            pdf, png, report = paths
            pdf.write_bytes(b"%PDF-1.6\n%%EOF\n")
            png.write_bytes(b"\x89PNG\r\n\x1a\n")
            qa.write_json(report, {"validation": "passed"})
        self.assertEqual(qa.verify_maps(self.root, initial)["incomplete"], {})
        previous = qa.snapshot(self.root)
        self.assertEqual(len(qa.verify_maps(self.root, previous)["incomplete"]), 39)
        pdf.unlink()
        self.assertEqual(len(qa.verify_maps(self.root, initial)["complete"]), 38)
        pdf.write_bytes(b"partial")
        png.write_bytes(b"partial")
        qa.write_json(report, {"validation": "failed"})
        self.assertEqual(len(qa.verify_maps(self.root, initial)["incomplete"][qa.CATALOG[-1]]), 3)

    def test_backup_copies_user_edits_and_tables(self):
        path = self.root / "site.gpkg"
        table = self.root / "tabulky" / "manual.csv"
        table.parent.mkdir()
        table.write_text("custom", encoding="utf-8")
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE obvod(id INTEGER)")
            self.assertIsNone(qa.backup_proposal(self.root, path, "before"))
            db.execute("CREATE TABLE hony(kod TEXT)")
            db.execute("INSERT INTO hony VALUES ('manual')")
            db.commit()
            dest = Path(qa.backup_proposal(self.root, path, "after"))
            db.execute("DELETE FROM hony")
            db.commit()
        with closing(sqlite3.connect(dest / path.name)) as saved:
            self.assertEqual(saved.execute("SELECT kod FROM hony").fetchone()[0], "manual")
        self.assertEqual((dest / "tabulky" / table.name).read_text(encoding="utf-8"), "custom")

    def test_empty_collection_requires_valid_response(self):
        path = self.root / "source.geojson"
        with self.assertRaises(FileNotFoundError):
            read_collection(path)
        collection = {"type": "FeatureCollection", "features": []}
        qa.write_json(path, collection)
        self.assertEqual(read_collection(path), [])
        for bad in ({"error": "down"}, {"features": []}, dict(collection, exceededTransferLimit=True),
                    dict(collection, features=[{"geometry": None}])):
            qa.write_json(path, bad)
            with self.assertRaises(ValueError):
                read_collection(path)

    def test_source_checksum_is_rechecked(self):
        raw = self.root / "data" / "raw"
        raw.mkdir(parents=True)
        layer = raw / "layer.geojson"
        layer.write_text("{}", encoding="utf-8")
        meta = {"sha256": qa.digest(layer)}
        (raw / "layer.geojson.source.json").write_text(json.dumps(meta), encoding="utf-8")
        self.assertEqual(qa.input_manifest(self.root), {layer.name: meta})
        layer.write_text("broken", encoding="utf-8")
        with self.assertRaises(ValueError):
            qa.input_manifest(self.root)
