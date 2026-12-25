# SPDX-License-Identifier: GPL-3.0-only
"""Portable input cache tests with small offline fixtures."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import input_cache as cache

KU = {"kod": "874132", "nazov": "Ždiar"}


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


class InputCacheTests(unittest.TestCase):
    def project(self, name):
        root = self.parent / name
        (root / "data/raw").mkdir(parents=True)
        (root / "nastavenia").mkdir()
        config = root / "nastavenia" / f"{name}.yaml"
        config.write_text(yaml.safe_dump({"ku": KU, "pracovny_priecinok": ".."}), encoding="utf-8")
        return root

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.parent = Path(temp.name)
        self.source = self.project("ku_874132")
        self.target = self.project("ku_874132_2")
        self.raw = self.source / "data/raw"
        self.manifest = self.source / "data" / cache.MANIFEST
        self.boundary = self.raw / "ku_hranica.geojson"
        for name in cache.REQUIRED:
            path = self.raw / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
        for name in cache.GROUPS["geology"]:
            filename = f"{name}.geojson"
            write(self.raw / filename, {"type": "FeatureCollection", "features": []})
            write(self.raw / (filename + ".source.json"), {
                "sha256": cache.digest(self.raw / filename), "url": cache.LAYERS[name][0],
                "bbox": [1, 2, 3, 4], "features": 0, "downloaded_utc": "2026-01-01T00:00:00Z",
            })
        write(self.boundary, {
            "type": "FeatureCollection", "timeStamp": "2026-01-01T00:00:00Z",
            "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::5514"}},
            "features": [{
                "type": "Feature", "properties": {"nationalCadastalZoningReference": "874132", "label": "Ždiar"},
                "geometry": {"type": "MultiPolygon", "coordinates": [[[[0, 0], [1, 0], [1, 1], [0, 0]]]]},
            }],
        })

    def assert_rejected(self):
        self.assertIsNone(cache.restore_inputs(self.target, KU))
        self.assertFalse(any((self.target / "data/raw").iterdir()))
        self.assertFalse((self.target / "data" / cache.MANIFEST).exists())

    def test_roundtrip_preserves_provenance_and_excludes_all_other_files(self):
        for key in cache.OPTIONAL | {"bpej.geojson", "lpis.geojson", "img/hist_kontrola.png", "local.py"}:
            (self.raw / key).parent.mkdir(exist_ok=True)
            (self.raw / key).write_bytes(b"auxiliary")
        cache.document_inputs(self.source, KU)
        archive = json.loads(self.manifest.read_bytes())
        archive["note"] = "Original note"
        archive["files"]["osm.json"]["cached_utc"] = "2026-01-02T00:00:00Z"
        write(self.manifest, archive)
        original = self.manifest.read_bytes()
        cache.document_inputs(self.source, KU)
        self.assertEqual(self.manifest.read_bytes(), original)
        self.assertEqual(cache.restore_inputs(self.target, KU), self.source.name)
        dst = self.target / "data/raw"
        self.assertEqual({p.relative_to(dst).as_posix() for p in dst.rglob("*") if p.is_file()},
                         cache.REQUIRED | cache.OPTIONAL)
        cache.document_inputs(self.target, KU)
        self.assertEqual(json.loads((dst.parent / cache.MANIFEST).read_bytes()),
                         {**archive, "restored_from": self.source.name})

    def test_zbgis_reuse_preserves_archive_attribution_and_record_date(self):
        from zbgis_zones import SOURCE

        response = json.loads(self.boundary.read_bytes())
        response.pop("timeStamp")
        response["source"] = {**SOURCE, "date": "2026-06-30", "archive_sha256": "1" * 64}
        response["features"][0]["properties"]["source_date"] = "2026-06-30"
        write(self.boundary, response)
        cache.document_inputs(self.source, KU)
        self.assertEqual(cache.restore_inputs(self.target, KU), self.source.name)
        archive = json.loads((self.target / "data" / cache.MANIFEST).read_bytes())
        self.assertEqual(archive["boundary_service"], SOURCE["attribution"])
        self.assertEqual(archive["boundary_timestamp"], "2026-06-30")

    def test_no_custom_boundary_or_wrong_identity(self):
        cache.document_inputs(self.source, KU)
        config = self.source / "nastavenia/ku_874132.yaml"
        for changes in ({"obvod_shp": "obvod.gpkg"}, {"ku": {**KU, "nazov": "Modra"}},
                        {"ku": {**KU, "kod": "123456"}}, {"pracovny_priecinok": "../other"}):
            write(config, {"ku": KU, "pracovny_priecinok": "..", **changes})
            self.assert_rejected()

    def test_untrusted_files_and_changed_data(self):
        cache.document_inputs(self.source, KU)
        archive = json.loads(self.manifest.read_bytes())
        for path in ("../outside", "bpej.geojson", "wms/extra.tif"):
            write(self.manifest, {**archive, "files": {**archive["files"], path: {"sha256": "0" * 64}}})
            self.assert_rejected()
        write(self.manifest, archive)
        (self.raw / "osm.json").write_bytes(b"changed")
        self.assert_rejected()

    def test_boundary_validation_even_if_digest_matches(self):
        cache.document_inputs(self.source, KU)
        archive = json.loads(self.manifest.read_bytes())
        original = self.boundary.read_bytes()
        for kind in ("code", "geometry", "crs"):
            response = json.loads(original)
            if kind == "code":
                response["features"][0]["properties"]["nationalCadastalZoningReference"] = "000001"
            elif kind == "geometry":
                response["features"][0]["geometry"]["coordinates"] = []
            else:
                response["crs"]["properties"]["name"] = "EPSG:4326"
            write(self.boundary, response)
            archive["files"][self.boundary.name]["sha256"] = cache.digest(self.boundary)
            write(self.manifest, archive)
            self.assert_rejected()

    def test_no_overwrite_and_rollback_on_rename_error(self):
        cache.document_inputs(self.source, KU)
        with patch.object(Path, "rename", side_effect=OSError("cannot publish")):
            self.assert_rejected()
        existing = self.target / "data/raw/osm.json"
        existing.write_bytes(b"original")
        self.assertIsNone(cache.restore_inputs(self.target, KU))
        self.assertEqual(existing.read_bytes(), b"original")

    def test_missing_boundary_and_linked_data(self):
        cache.document_inputs(self.target, KU)
        self.assertFalse((self.target / "data" / cache.MANIFEST).exists())
        cache.document_inputs(self.source, KU)
        os.link(self.raw / "dmr.tif", self.parent / "other.tif")
        self.assert_rejected()
