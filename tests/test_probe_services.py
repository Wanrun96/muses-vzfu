# SPDX-License-Identifier: GPL-3.0-only
"""Network-free tests of the availability checks used before retrying a download."""
import io
import os
import subprocess
import sys
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
with patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
    import probe_services as probe


class ServiceProbeTests(unittest.TestCase):
    def run_probe(self, code, *responses):
        requests = []

        def fake_open(request, timeout):
            requests.append((request, timeout))
            if len(requests) > len(responses):
                raise TimeoutError
            reply = responses[len(requests) - 1]
            if isinstance(reply, Exception):
                raise reply
            return io.BytesIO(reply)

        out = io.StringIO()
        with patch.object(probe.urllib.request, "urlopen", fake_open), redirect_stdout(out):
            status = probe.main([code])
        self.assertEqual(len(out.getvalue().splitlines()), 1)
        self.assertTrue(all(0 < t <= 4 for _, t in requests))
        return status, [r for r, _ in requests]

    def test_arcgis_requires_each_layer_without_downloading_features(self):
        for code, count in (("42", 3), ("47", 7)):
            replies = [b'{"count":0}'] * count
            status, requests = self.run_probe(code, *replies)
            self.assertEqual(status, 0)
            self.assertEqual(len({r.full_url for r in requests}), count)
            for req in requests:
                self.assertTrue(req.full_url.endswith("/query"))
                self.assertEqual(parse_qs(req.data.decode()), {
                    "f": ["json"], "where": ["1=0"], "returnCountOnly": ["true"], "returnGeometry": ["false"]})
            for bad in (b'{"error":{"code":503},"count":0}', b'{"count":false}', b"<html/>", TimeoutError()):
                self.assertEqual(self.run_probe(code, *replies[:-1], bad)[0], 1)

    def test_cadastre_accepts_only_expected_schema_or_archive_member(self):
        schema = (b'<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">'
                  b'<xsd:element name="CP.CadastralZoning"/></xsd:schema>')
        status, requests = self.run_probe("43", schema)
        self.assertEqual((status, len(requests)), (0, 1))
        self.assertIn("DescribeFeatureType", requests[0].full_url)
        member = probe.MEMBER.encode()
        header = b"PK\x03\x04" + bytes(22) + len(member).to_bytes(2, "little") + bytes(2) + member
        status, requests = self.run_probe("43", TimeoutError(), header + b"x" * probe.MAX_BYTES)
        self.assertEqual(status, 0)
        self.assertEqual(requests[1].get_header("Range"), f"bytes=0-{len(header) - 1}")
        self.assertEqual(self.run_probe("43", b"<ExceptionReport/>", header[:-1] + b"!")[0], 1)

    def test_wcs_and_wms_only_fetch_metadata(self):
        wcs = (b'<CoverageDescriptions xmlns="wcs"><CoverageDescription>'
               b'<CoverageId>el__EL.GridCoverage</CoverageId><Envelope axisLabels="E N"/>'
               b'</CoverageDescription></CoverageDescriptions>')
        wms = (b'<WMT_MS_Capabilities><Capability><Request><GetMap/></Request>'
               b'<Layer><Name>1</Name></Layer></Capability></WMT_MS_Capabilities>')
        for code, xml, method in (("44", wcs, "DescribeCoverage"), ("45", wms, "GetCapabilities")):
            status, requests = self.run_probe(code, xml)
            self.assertEqual(status, 0)
            self.assertIn(method, requests[0].full_url)
            self.assertNotIn("GetMap", requests[0].full_url)
            for invalid in (b"<ExceptionReport/>", b"<html>maintenance</html>", xml + b" " * probe.MAX_BYTES):
                self.assertEqual(self.run_probe(code, invalid)[0], 1)
        self.assertEqual(self.run_probe("44", wcs.replace(b"E N", b""))[0], 1)
        self.assertEqual(self.run_probe("45", wms.replace(b"<GetMap/>", b""))[0], 1)

    def test_overpass_uses_mirrors_and_rejects_runtime_errors(self):
        valid = b'{"elements":[{"type":"count","tags":{"total":"1"}}]}'
        partial = b'{"remark":"runtime error",' + valid[1:]
        with patch.dict(os.environ, OVERPASS_URL="https://example.invalid/interpreter"):
            status, requests = self.run_probe("46", partial, valid)
            self.assertEqual((status, len(requests)), (0, 2))
            self.assertIn("example.invalid", requests[0].full_url)
            self.assertIn("out count", parse_qs(requests[1].data.decode())["data"][0])
            self.assertEqual(self.run_probe("46", b'{"elements":[]}', partial)[0], 1)

    def test_overall_deadline_does_not_wait_for_a_stalled_lookup(self):
        release = threading.Event()
        try:
            with patch.object(probe, "TIME_LIMIT", 0.02), patch.object(probe, "_wms", lambda: release.wait(5)):
                self.assertFalse(probe._ready("45"))
        finally:
            release.set()

    def test_height_grid_accepts_tiff_or_gku_archive(self):
        status, requests = self.run_probe("48", TimeoutError(), b"PK\x03\x04")
        self.assertEqual(status, 0)
        self.assertEqual([r.get_header("Range") for r in requests], ["bytes=0-3"] * 2)
        self.assertEqual(self.run_probe("48", b"II*\x00")[0], 0)
        self.assertEqual(self.run_probe("48", b"<html>", TimeoutError())[0], 1)

    def test_cli_no_site_or_project_required(self):
        for args, expected in (([], 2), (["99"], 2), (["42", "43"], 2)):
            result = subprocess.run([sys.executable, "-s", "-B", str(SCRIPTS / "probe_services.py"), *args],
                                    env=dict(os.environ, KP_SITE=""), timeout=10, capture_output=True)
            self.assertEqual(result.returncode, expected, result.stderr)
            self.assertEqual(len(result.stdout.decode("utf-8").splitlines()), 1)
