# SPDX-License-Identifier: GPL-3.0-only
"""Network-independent checks for fresh ArcGIS acquisition and campaign progress."""
import importlib.util
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import terrain_batch as batch  # noqa: E402
from terrain_sources import GROUPS, sites  # noqa: E402
from hon_summary import check_hony, summarize_hony  # noqa: E402


def response(features, more=False):
    return json.dumps({"type": "FeatureCollection", "features": features,
                       "exceededTransferLimit": more}).encode()


class TerrainTests(unittest.TestCase):
    def test_partial_sources_are_verified_again_on_readback(self):
        import terrain_partial as partial

        with tempfile.TemporaryDirectory() as tmp, patch.object(partial, "WORK", Path(tmp)):
            root = Path(tmp) / "bez_vupop" / "t_example"
            original = Path(tmp) / "_tests" / root.name / "preliminary_sources.json"
            raw = root / "data/raw"
            original.parent.mkdir(parents=True)
            raw.mkdir(parents=True)
            stamp = "2026-01-01T00:00:00+00:00"
            digest = hashlib.sha256(b"data").hexdigest()
            profiles = {str(i): dict(sha256=digest, written_utc=stamp) for i in range(34)}
            original.write_text(json.dumps(profiles))
            counts = {name: 0 for name in GROUPS["geology"]}
            (root / "data/source_qa.json").write_text(json.dumps(counts))
            for name in counts:
                row = dict(features=0, sha256=digest, downloaded_utc=stamp)
                profiles[name + ".geojson"] = row
                (raw / (name + ".geojson.source.json")).write_text(json.dumps(row))
            for name in profiles:
                (raw / name).write_bytes(b"data")
            bundle = dict(mode=partial.MODE, skipped=GROUPS["vupop"], sources=profiles)
            (root / "sources.json").write_text(json.dumps(bundle))
            partial.verify_inputs(root, 0)
            with self.assertRaisesRegex(ValueError, "Stale"):
                partial.verify_inputs(root, 2_000_000_000)
            (raw / "1").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                partial.verify_inputs(root, 0)

    def test_partial_acquisition_never_starts_soil_or_full_batch(self):
        import terrain_partial as partial

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            campaign = root / "_tests" / "campaign.json"
            with patch.object(partial, "CAMPAIGN", campaign), patch.object(partial, "WORK", root), \
                    patch.object(partial.subprocess, "run") as run:
                self.assertEqual(partial.acquire(["t_example"]), 0)
                self.assertEqual(json.loads(campaign.read_text())["sites"], ["t_example"])
                calls = [(Path(c.args[0][1]).name, *c.args[0][2:]) for c in run.call_args_list]
                self.assertEqual([cmd for cmd in calls if cmd[0] == "terrain_sources.py"],
                                 [("terrain_sources.py", "geology", "--once")])
                self.assertFalse(any("vupop" in cmd or cmd[0] == "terrain_batch.py" for cmd in calls))

    def test_partial_catalog_is_separate_from_full_run(self):
        from partial_catalog import MUSES_KEYS, VZFU_KEYS, REUSED, NEW, SKIPPED, SUPPORTED
        from terrain_preview import NAMES
        import run_checks as qa

        self.assertEqual(REUSED, NAMES)
        self.assertEqual((len(NEW), len(SUPPORTED), len(SKIPPED)), (25, 29, 10))
        self.assertEqual(len(MUSES_KEYS + VZFU_KEYS), len(NEW))
        self.assertEqual(set(SUPPORTED) | set(SKIPPED), set(qa.CATALOG))
        self.assertTrue(set(REUSED).isdisjoint(NEW))
        self.assertFalse(any("BPEJ" in name or "erozia" in name for name in SUPPORTED))
        self.assertFalse(set(MUSES_KEYS) & {"4a", "4b", "4c"})
        self.assertFalse(set(VZFU_KEYS) & {"A2", "A5a", "A5b", "A8a", "A8b", "C2a", "VYS"})

    def test_no_hony_or_only_remnants(self):
        empty = summarize_hony([])
        self.assertEqual((empty.count, empty.maximum, empty.remnant_note()), (0, 0, ""))
        self.assertNotIn("najväčší", empty.description())
        small = summarize_hony([("Z 1", 1.25)])
        self.assertEqual(small.description(), empty.description())
        self.assertEqual((small.remnant_count, small.remnant_area), (1, 1.25))
        self.assertTrue(small.remnant_note().startswith("Z 1 – izolované"))

    def test_remnants_are_distinct_from_fields(self):
        data = summarize_hony([("Z 1", 1), ("Hon 1", 10), ("Z 2", 3), ("Hon 2", 32.5)])
        self.assertEqual((data.count, data.maximum, data.area), (2, 32.5, 42.5))
        self.assertEqual((data.remnant_count, data.remnant_area), (2, 4))
        self.assertIn("32,5 ha", data.description())
        self.assertIn("Z 1 – 2", data.remnant_note())
        for row in (("x", 1), ("Z 2", -1), ("Hon 1", float("nan"))):
            with self.assertRaises(ValueError):
                summarize_hony([row])

    def test_field_area_changes_cannot_cancel_out_in_the_audit(self):
        fields = [("Hon 1", 10.251), ("Hon 2", 28.378), ("Z 1", 3.004)]
        table = [("Hon 2", 28.38), ("Z 1", 3), ("Hon 1", 10.25)]
        self.assertEqual(check_hony(fields, table).count, 2)
        with self.assertRaises(ValueError):
            check_hony(fields, [("Hon 1", 10.24), ("Hon 2", 28.38), ("Z 1", 3.01)])
        with self.assertRaises(ValueError):
            check_hony(fields, table[:-1])
        with self.assertRaises(ValueError):
            check_hony(fields * 2, table * 2)

    def test_exactly_71_distinct_areas(self):
        order = sites()
        self.assertEqual(len(order), 71)
        self.assertEqual(len({batch.metadata(site)["kod"] for site in order}), 71)
        self.assertEqual(len(GROUPS["vupop"]), 3)
        self.assertEqual(len(GROUPS["geology"]), 7)
        self.assertEqual(len(set(GROUPS["vupop"] + GROUPS["geology"])), 10)

    def test_missing_stale_and_concurrent_inputs_are_not_ready(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(batch, "WORK", Path(tmp)):
            site = Path(tmp) / "t_example"
            (site / "tabulky").mkdir(parents=True)
            (site / "tabulky/obvod_vymery.csv").touch()
            for group in batch.GROUPS:
                if group != "vupop":
                    (site / (group + ".ready")).touch()
            self.assertEqual(batch.pending(site.name, 0), ["vupop"])
            (site / "vupop.ready").touch()
            self.assertFalse(batch.pending(site.name, 0))
            (site / "preview.busy").touch()
            self.assertEqual(batch.pending(site.name, 0), ["preview"])
            self.assertIn("geology", batch.pending(site.name, 10**12))


class ArcGISTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        config = SimpleNamespace(EXT=(1, 2, 3, 4), RAW=str(self.root))
        spec = importlib.util.spec_from_file_location("fetch_test", ROOT / "scripts/fetch.py")
        self.module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"site_cfg": config}):
            spec.loader.exec_module(self.module)
        self.feature = {"type": "Feature", "properties": {"id": 1},
                        "geometry": {"type": "Point", "coordinates": [2, 3]}}

    def download(self):
        self.module.arcgis("https://example.invalid/test", 2, "demo", page=2)

    def test_valid_empty_response_is_recorded(self):
        with patch.object(self.module, "get", return_value=response([])) as get:
            self.download()
            self.download()
            self.assertEqual(get.call_count, 1)
            (self.root / "demo.geojson").write_text("truncated", encoding="utf-8")
            self.download()
            self.assertEqual(get.call_count, 2)
        meta = json.loads((self.root / "demo.geojson.source.json").read_text())
        self.assertEqual(meta["features"], 0)

    def test_short_pages_with_transfer_flag_are_merged(self):
        pages = [response([self.feature], True), response([dict(self.feature, id=2)])]
        with patch.object(self.module, "get", side_effect=pages):
            self.download()
        data = json.loads((self.root / "demo.geojson").read_text())
        self.assertEqual(len(data["features"]), 2)

    def test_failure_does_not_publish_partial_content(self):
        page = response([self.feature], True)
        for replies in ([page, page], [page, response([], True)],
                        [b'{"error":"unsupported offset"}', page], [b'{"features":null}']):
            with patch.object(self.module, "get", side_effect=replies):
                with self.assertRaises((ValueError, RuntimeError)):
                    self.download()
            self.assertFalse((self.root / "demo.geojson.source.json").exists())
            self.assertFalse((self.root / "demo.geojson").exists())

    def test_partial_overpass_error_tries_another_live_server(self):
        partial = b'{"elements":[],"remark":"runtime error: timed out"}'
        valid = b'{"elements":[{"id":123}]}'
        with patch.object(self.module, "get", side_effect=[partial, valid]):
            self.assertEqual(self.module.overpass_query("test", rounds=1), valid)
