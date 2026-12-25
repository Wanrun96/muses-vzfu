# SPDX-License-Identifier: GPL-3.0-only
"""Network-free tests of the ArcGIS download outcome reported to the runner."""
import importlib.util
import io
import json
import os
import ssl
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parents[1]
VALID = b'{"type":"FeatureCollection","features":[]}'


class VupopFetchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raw = Path(tmp.name)
        spec = importlib.util.spec_from_file_location("fetch_outage_test", ROOT / "scripts/fetch.py")
        self.fetch = importlib.util.module_from_spec(spec)
        config = SimpleNamespace(EXT=(1, 2, 3, 4), RAW=str(self.raw))
        with patch.dict(sys.modules, {"site_cfg": config}), patch.object(sys, "path", sys.path.copy()):
            spec.loader.exec_module(self.fetch)

    def download(self, *responses, enabled=True, selection=("bpej", "geologia50")):
        self.stream = io.StringIO()
        replies = [io.BytesIO(data) if isinstance(data, bytes) else data for data in responses]
        with patch.dict(os.environ, KP_ALLOW_VUPOP_FALLBACK="1" if enabled else "0"), \
                patch.object(self.fetch.urllib.request, "urlopen", side_effect=replies) as request, \
                patch.object(self.fetch.time, "sleep"), redirect_stdout(self.stream), redirect_stderr(self.stream):
            self.request = request
            return self.fetch.main(selection)

    def test_only_network_outage_allows_fallback_after_geology_download(self):
        timeout = URLError(TimeoutError("timed out"))
        self.assertEqual(self.download(timeout, timeout, VALID), 42)
        self.assertEqual([call.kwargs["timeout"] for call in self.request.call_args_list], [10, 10, 120])
        self.assertTrue((self.raw / "geologia50.geojson.source.json").is_file())
        self.assertFalse((self.raw / "bpej.geojson").exists())
        self.assertIn("VÚPOP", self.stream.getvalue())
        self.assertIn("timed out", self.stream.getvalue())

    def test_timeout_retry_allows_a_slow_body(self):
        response = io.BytesIO(VALID)
        sock = Mock()
        response.fp = SimpleNamespace(raw=SimpleNamespace(_sock=sock))
        self.assertEqual(self.download(TimeoutError(), response, VALID), 0)
        sock.settimeout.assert_called_once_with(120)
        self.assertEqual(self.download(), 0)
        self.request.assert_not_called()

    def test_verified_cache_used_even_after_first_service_outage(self):
        self.assertEqual(self.download(VALID, VALID, selection=("lpis", "geologia50")), 0)
        unavailable = HTTPError("https://portal.vupop.sk", 503, "Unavailable", {}, None)
        self.assertEqual(self.download(unavailable, unavailable, selection=("bpej", "lpis", "geologia50")), 42)
        self.assertEqual(self.request.call_count, 2)
        self.assertIn("verified lpis", self.stream.getvalue())
        self.assertIn("verified geologia50", self.stream.getvalue())
        (self.raw / "geologia50.geojson").write_bytes(b"corrupted")
        self.assertEqual(self.download(unavailable, unavailable, *([TimeoutError()] * 4)), 1)

    def test_mixed_failures_or_strict_mode_never_fall_back(self):
        self.assertEqual(self.download(TimeoutError(), TimeoutError(), b"broken geology"), 1)
        self.assertEqual(self.download(*([TimeoutError()] * 4), VALID, enabled=False), 1)
        self.assertEqual(self.download(ConnectionError(), ConnectionError(), selection=("bpej",)), 42)

    def test_string_urlerror_and_non_vupop_retries(self):
        timeout = URLError("timed out")
        http_error = HTTPError("https://ags.geology.sk", 403, "Forbidden", {}, None)
        self.assertEqual(self.download(timeout, timeout, http_error, http_error, http_error, VALID), 42)
        self.assertEqual([call.kwargs["timeout"] for call in self.request.call_args_list],
                         [10, 10, 120, 120, 120, 120])

    def test_invalid_queries_responses_certificates_and_disk_errors_are_fatal(self):
        for error in (
            HTTPError("https://portal.vupop.sk", 400, "Bad query", {}, None),
            URLError(ssl.SSLCertVerificationError("invalid certificate")),
            b"invalid json", b'{"features":[]}', b'{"type":"FeatureCollection","features":[{}]}',
            b'{"type":"FeatureCollection","features":[],"properties":["bad"]}',
            b'{"type":"FeatureCollection","features":[{"type":"Feature","geometry":{"type":"Point"}}]}',
            b'{"type":"FeatureCollection","features":[],"exceededTransferLimit":true}',
        ):
            with self.subTest(error=error):
                self.assertEqual(self.download(error, selection=("bpej",)), 1)
        bad_query = json.dumps({"error": {"code": 400, "message": "Bad request"}}).encode()
        self.assertEqual(self.download(bad_query, bad_query, selection=("bpej",)), 1)
        self.assertEqual(self.download(bad_query, TimeoutError(), TimeoutError(), selection=("bpej",)), 1)
        with patch.object(Path, "write_bytes", side_effect=PermissionError("read-only")):
            self.assertEqual(self.download(VALID, selection=("bpej",)), 1)
        self.assertIn("read-only", self.stream.getvalue())
        self.assertFalse((self.raw / "bpej.geojson").exists())
