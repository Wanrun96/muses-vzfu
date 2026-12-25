# SPDX-License-Identifier: GPL-3.0-only
"""Exercise WFS transport errors, missing areas, validation and the archive choice."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import cadastral
from source_catalog import ServiceUnavailable

KU = {"kod": "874132", "nazov": "Ždiar"}


def response():
    return {
        "type": "FeatureCollection",
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::5514"}},
        "timeStamp": "2026-12-23T01:08:42Z",
        "features": [{
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]},
            "properties": {"label": KU["nazov"], "nationalCadastalZoningReference": KU["kod"]},
        }],
    }


class CadastralTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "ku_874132"
        self.raw = self.root / "data/raw"
        self.raw.mkdir(parents=True)
        self.path = self.raw / "ku_hranica.geojson"
        quiet = redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def test_exact_wfs_request_and_verified_local_hit(self):
        body = json.dumps(response(), ensure_ascii=False).encode()
        get = Mock(return_value=body)
        self.assertEqual(cadastral.load_zones(self.raw, get, ku=KU), response())
        params = parse_qs(urlsplit(get.call_args.args[0]).query)
        self.assertEqual(params["cql_filter"], ["nationalCadastalZoningReference='874132'"])
        self.assertEqual(self.path.read_bytes(), body)
        self.assertEqual(cadastral.load_zones(self.raw, get, ku=dict(KU, nazov="ZDIAR")), response())
        get.assert_called_once()
        with self.assertRaises(ValueError):
            cadastral.load_zones(self.raw, get, ku=dict(KU, nazov="Poprad"))
        self.assertIn("2026-12-23", cadastral.source_notes(self.root)[0])
        self.assertIn("INSPIRE", cadastral.overview_source(self.raw))

    def test_feature_validity_is_distinct_from_wfs_response_date(self):
        body = response()
        body["features"][0]["properties"]["validFrom"] = "2026-09-30T16:00:00Z"
        cadastral.read_zones(self.raw, Mock(return_value=json.dumps(body).encode()), ku=KU)
        label = json.loads((self.root / "data/hranica_zdroj.json").read_bytes())["label"]
        for line in (label, cadastral.source_notes(self.root)[0]):
            self.assertIn("odpoveď 2026-12-23", line)
            self.assertIn("platí od 2026-09-30", line.lower())

    def test_do_not_accept_invalid_or_truncated_response_as_something_else(self):
        wrong = response()
        wrong["features"][0]["properties"][cadastral.REFERENCE] = "123456"
        wrong_geometry = response()
        wrong_geometry["features"][0]["geometry"] = None
        values = (dict(response(), features=[]), dict(response(), numberMatched=2),
                  dict(response(), crs={}), wrong, wrong_geometry)
        with patch("zbgis_zones.get_zones") as fallback:
            for body in [b"503 maintenance", b"{}", *(json.dumps(v).encode() for v in values)]:
                with self.assertRaises(ValueError):
                    cadastral.load_zones(self.raw, Mock(return_value=body), ku=KU)
                self.assertFalse(self.path.exists())
            fallback.assert_not_called()

    def test_temporary_outage_raises_specific_status_and_does_not_cache_failure(self):
        get = Mock(side_effect=ServiceUnavailable("503"))
        with patch("zbgis_zones.get_zones", side_effect=ServiceUnavailable("503")) as fallback, self.assertRaises(SystemExit) as stopped:
            cadastral.read_zones(self.raw, get, ku=KU)
        self.assertEqual(stopped.exception.code, 43)
        fallback.assert_called_once()
        self.assertEqual(list(self.raw.iterdir()), [])

    def test_sibling_cache_precedes_archive(self):
        def restored(root, ku):
            self.assertEqual((root, ku), (self.root, KU))
            self.path.write_bytes(json.dumps(response()).encode())
            return "ku_874132_2"

        with patch("input_cache.restore_inputs", side_effect=restored), patch("zbgis_zones.get_zones") as fallback:
            data = cadastral.load_zones(self.raw, Mock(side_effect=ServiceUnavailable()), ku=KU)
        self.assertEqual(response(), data)
        fallback.assert_not_called()

    def test_archive_covers_code_and_adjacent_zones_and_logs_attribution(self):
        get = Mock(side_effect=ServiceUnavailable("503"))
        bbox = (20.05, 49.15, 20.45, 49.38)
        archived = response()
        archived["features"][0]["properties"]["source_date"] = "2026-06-30"
        archived["source"] = {"archive_sha256": "test", "attribution": "GKÚ", "license": "CC BY 4.0"}
        with patch("zbgis_zones.get_zones", return_value=archived) as fallback:
            self.assertEqual(cadastral.read_zones(self.raw, get, ku=KU), archived)
            fallback.assert_called_once_with(self.raw, get, code=KU["kod"], bbox=None)
            self.assertIn("2026-06-30", json.loads((self.root / "data/hranica_zdroj.json").read_bytes())["label"])
            self.assertEqual(cadastral.read_zones(self.raw, get, bbox=bbox), archived)
            fallback.assert_called_with(self.raw, get, code=None, bbox=bbox)
        self.assertIn("EPSG:4326", parse_qs(urlsplit(get.call_args.args[0]).query)["bbox"][0])
        self.assertTrue((self.raw / "katastre.geojson").is_file())
        notes = cadastral.source_notes(self.root)
        self.assertEqual(len(notes), 2)
        self.assertIn("CC BY 4.0", cadastral.overview_source(self.raw))
        self.assertNotIn("INSPIRE", cadastral.overview_source(self.raw))
        self.assertTrue(all("2026-06-30" in note and "GKÚ" in note for note in notes))
