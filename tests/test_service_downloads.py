# SPDX-License-Identifier: GPL-3.0-only
"""Network-free regressions for service exit codes and interrupted downloads."""
import http.client
import importlib.util
import io
import os
import socket
import ssl
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
GDAL = importlib.util.find_spec("osgeo") is not None
QGIS = importlib.util.find_spec("qgis") is not None
PIL = importlib.util.find_spec("PIL") is not None


def image(width, height, alpha=255):
    from PIL import Image

    stream = io.BytesIO()
    Image.new("RGBA", (width, height), (50, 100, 150, alpha)).save(stream, format="PNG")
    return stream.getvalue()


class ServiceDownloads(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "site"
        self.raw = self.root / "data/raw"
        self.raw.mkdir(parents=True)
        extent = (1, 1, 6, 3)
        self.config = SimpleNamespace(EXT=extent, BBOX=extent, DMR_EXT=extent, RAW=str(self.raw),
                                      ZBGIS_GPKG=str(self.root / "data/zbgis.gpkg"), qgis_paths=Mock(),
                                      RAST=str(self.root / "data/raster"), ROOT=str(self.root), cfg=Mock(return_value=None))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(io.StringIO()))
        self.enterContext(patch.object(sys, "path", [str(SCRIPTS), *sys.path]))
        self.enterContext(patch.dict(sys.modules, {"site_cfg": self.config}))
        self.fetch = self.load("fetch")
        self.down = self.fetch.ServiceUnavailable("HTTP 503")
        self.enterContext(patch.object(self.fetch.urllib.request, "urlopen", side_effect=AssertionError("network")))
        self.enterContext(patch.object(self.fetch.time, "sleep"))

    @staticmethod
    def load(name):
        spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module

    def stopped(self, code, function, *args):
        with self.assertRaises(SystemExit) as exc:
            function(*args)
        self.assertEqual(exc.exception.code, code)

    def test_only_known_temporary_transport_errors(self):
        for error in (TimeoutError(), URLError("timed out"), URLError(ConnectionResetError()),
                      URLError(socket.gaierror(socket.EAI_AGAIN, "temporary")), http.client.IncompleteRead(b"x"),
                      HTTPError("url", 429, "busy", {}, None)):
            self.assertTrue(self.fetch._unavailable(error), error)
        for error in (PermissionError(), URLError(ssl.SSLCertVerificationError()),
                      HTTPError("url", 403, "forbidden", {}, None), URLError("wrong domain"),
                      URLError(socket.gaierror(socket.EAI_NONAME, "not found"))):
            self.assertFalse(self.fetch._unavailable(error), error)

    def test_geology_outage_takes_priority_over_vupop_but_not_invalid_data(self):
        with patch.dict(os.environ, KP_ALLOW_VUPOP_FALLBACK="1"):
            with patch.object(self.fetch, "get", side_effect=self.down):
                self.assertEqual(self.fetch.main(["bpej", "geologia50"]), 47)
            with patch.object(self.fetch, "get", return_value=b'{"error":{"code":503}}'):
                self.assertEqual(self.fetch.main(["geologia50"]), 47)
            with patch.object(self.fetch, "get", side_effect=[b"invalid", self.down]):
                self.assertEqual(self.fetch.main(["bpej", "geologia50"]), 1)

    def test_overpass_timeout_and_interrupted_cache(self):
        path = self.raw / "osm.json"
        path.with_suffix(".json.part").write_bytes(b"partial")
        partial = b'{"elements":[{"id":10}],"remark":"runtime error: Query timed out"}'
        with patch.object(self.fetch, "get", return_value=partial):
            self.stopped(46, self.fetch.osm_elements, path, "ql")
            self.assertFalse(path.exists())
        with patch.object(self.fetch, "get", return_value=b'{"elements":[]}') as request:
            self.assertEqual(self.fetch.osm_elements(path, "ql"), [])
            self.assertEqual(self.fetch.osm_elements(path, "ql"), [])
            request.assert_called_once()
        path.write_bytes(partial)
        with self.assertRaises(ValueError):
            self.fetch.osm_elements(path, "ql")

    def test_overpass_bad_body_and_query_are_permanent(self):
        for data in (b"{}", b"html", b'{"elements":[null]}', b'{"remark":"parse error: invalid timeout"}',
                     b'{"elements":[],"remark":"runtime error: out of memory"}'):
            with patch.object(self.fetch, "get", return_value=data), self.assertRaises(RuntimeError) as caught:
                self.fetch.osm_elements(self.raw / "osm.json", "ql")
            self.assertNotIsInstance(caught.exception, self.fetch.ServiceUnavailable)
            self.assertFalse((self.raw / "osm.json").exists())

    @unittest.skipUnless(PIL, "Pillow required")
    def test_wms_preview_resumes_remaining_tiles(self):
        self.config.BBOX = (0, 0, 4004, 4)
        preview = self.load("getimg")
        with patch.object(preview, "get", side_effect=[image(2000, 2), self.down, image(2, 2)]) as get:
            self.stopped(45, preview.main, ["orto"])
            self.assertFalse((preview.D / "orto.jpg").exists())
            preview.main(["orto"])
            preview.main(["orto"])
            self.assertEqual(get.call_count, 3)
        with patch.object(preview, "get", return_value=image(1, 1)), self.assertRaises(ValueError):
            preview.main(["hm3"])

    @unittest.skipUnless(GDAL and PIL, "GDAL and Pillow required")
    def test_wms_resumes_tiles_and_reuses_committed_empty_and_populated_layers(self):
        wms = self.load("fetch_wms")
        wms.TILE = 3
        responses = [image(3, 2), self.down, image(2, 2), image(3, 2, 0), image(2, 2, 0)]
        with patch.object(wms, "get", side_effect=responses) as get:
            self.stopped(45, wms.main, ["les"])
            self.assertFalse((wms.WMSD / "les.tif").exists())
            wms.main(["les", "luka"])
            with patch.object(wms.gdal, "Polygonize", side_effect=AssertionError("duplicate polygonize")):
                wms.main(["les", "luka"])
            self.assertEqual(get.call_count, 5)
        self.assertFalse(list(wms.WMSD.rglob("*.tile")))
        self.assertEqual(wms.polygonize(wms.WMSD / "luka.tif", "les"), 0)
        with patch.object(wms, "get", return_value=image(1, 1)), self.assertRaises(ValueError):
            wms.main(["orna"])

    @unittest.skipUnless(QGIS and GDAL, "PyQGIS and GDAL required")
    def test_wcs_only_requests_missing_raster_and_never_promotes_invalid_data(self):
        module = self.load("fetch2")
        self.enterContext(patch.object(module, "tr", side_effect=lambda rect, _crs: rect))
        descriptor = b'<gml axisLabels="N E"/>'
        with patch.object(module, "get", side_effect=[self.down, descriptor, self.down]):
            self.stopped(44, module.download_dmr)
            self.stopped(44, module.download_dmr)
        with patch.object(module, "get", return_value=b"invalid"), self.assertRaises(ValueError):
            module.download_dmr()
        temp = str(self.root / "source.tif")
        ds = module.gdal.GetDriverByName("GTiff").Create(temp, 4, 3, 1)
        ds.SetGeoTransform((1, 1, 0, 3, 0, -1))
        ds.SetProjection("EPSG:3046")
        ds.GetRasterBand(1).Fill(4)
        ds = None
        with patch.object(module, "get", side_effect=[descriptor, Path(temp).read_bytes()]) as get:
            module.download_dmr()
            module.download_dmr()
            self.assertEqual(get.call_count, 2)
        (self.raw / "dmr.tif").write_bytes(b"corrupted")
        with self.assertRaises((ValueError, RuntimeError)):
            module.download_dmr()

    @unittest.skipUnless(GDAL, "GDAL required")
    def test_dvrm05_only_waits_if_network_failed_and_fallback_has_too_few_peaks(self):
        bpv = self.load("bpv_offset")
        with patch.object(self.fetch, "get", side_effect=self.down), \
                patch.object(bpv, "peak_samples", side_effect=bpv.InsufficientPeaks("no heights")):
            self.stopped(48, bpv.main)
        with patch.object(bpv, "official_samples", side_effect=PermissionError("read-only")), \
                self.assertRaises(PermissionError):
            bpv.main()
