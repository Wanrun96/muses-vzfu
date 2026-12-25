# SPDX-License-Identifier: GPL-3.0-only
"""Network-free checks for the GKÚ administrative boundary archive."""
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from zipfile import ZIP_DEFLATED, ZipFile

from scripts import zbgis_zones as zones


def archive(name, payload):
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as out:
        out.writestr(name, payload)
    return buffer.getvalue()


class ZoneTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.raw = self.folder / "projekt/data/raw"
        self.cache = self.folder / "_cache/zbgis"
        self.file = self.cache / zones.FILENAME
        self.metadata = self.cache / (zones.FILENAME + ".source.json")

    def test_validate_choice_and_geographic_bounds_before_download(self):
        get = Mock()
        for options in ({}, {"code": "12345"}, {"code": "123456", "bbox": (1, 2, 3, 4)},
                        {"bbox": (20, 50, 19, 51)}, {"bbox": (15, 47, 21, 100)}, {"bbox": (1, 2, 3)}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                zones.get_zones(self.raw, get, **options)
        get.assert_not_called()
        self.assertFalse(self.cache.exists())

    def test_partial_download_and_non_allowlisted_member_do_not_publish(self):
        for data in (b"PK", archive("../USJ_hranice_0.gpkg", b"test"), archive("other.gpkg", b"test")):
            with self.assertRaisesRegex((RuntimeError, ValueError), "GKÚ"):
                zones.get_zones(self.raw, Mock(return_value=data), code="874132")
            self.assertEqual(list(self.cache.iterdir()), [])

    def test_cached_hash_and_download_date_required(self):
        get = Mock(return_value=archive(zones.MEMBER, b"fixture"))
        row = {"properties": {"nationalCadastalZoningReference": "874132", "source_date": "2026-06-30"}}
        from unittest.mock import patch
        with patch.object(zones, "_read", return_value=[row]):
            zones.get_zones(self.raw, get, code="874132")
            data = json.loads(self.metadata.read_text(encoding="utf-8"))
            self.assertEqual(data["sha256"], hashlib.sha256(self.file.read_bytes()).hexdigest())
            self.assertEqual(data["url"], zones.URL)
            self.assertIn("downloaded_utc", data)
            zones.get_zones(self.raw, get, code="874132")
            get.assert_called_once_with(zones.URL, tries=2, timeout=180)
            self.file.write_bytes(b"truncated")
            zones.get_zones(self.raw, get, code="874132")
            del data["downloaded_utc"]
            self.metadata.write_text(json.dumps(data), encoding="utf-8")
            zones.get_zones(self.raw, get, code="874132")
            self.assertEqual(get.call_count, 3)

    def _fixture(self, epsg=5514):
        from osgeo import ogr, osr

        path = self.folder / zones.MEMBER
        crs = osr.SpatialReference()
        crs.ImportFromEPSG(epsg)
        ds = ogr.GetDriverByName("GPKG").CreateDataSource(str(path))
        layer = ds.CreateLayer("ku_0", crs, ogr.wkbPolygon25D)
        for field, kind in (("IDN5", ogr.OFTInteger), ("NM5", ogr.OFTString), ("DOW", ogr.OFTDateTime)):
            layer.CreateField(ogr.FieldDefn(field, kind))
        for code, name, x in ((874132, "Ždiar", -334000), (838187, "Mojš", -438000)):
            row = ogr.Feature(layer.GetLayerDefn())
            row["IDN5"] = code
            row["NM5"] = name
            row.SetField("DOW", 2026, 6, 30, 0, 0, 0, 100)
            row.SetGeometry(ogr.CreateGeometryFromWkt(
                f"POLYGON Z (({x} -1174000 0, {x+100} -1174000 0, {x} -1173900 0, {x} -1174000 0))"))
            self.assertEqual(layer.CreateFeature(row), 0)
        row = layer = ds = None
        return archive(zones.MEMBER, path.read_bytes())

    @unittest.skipUnless(importlib.util.find_spec("osgeo"), "Requires GDAL from QGIS")
    def test_native_zip_selection_provenance_and_geographic_filter(self):
        get = Mock(return_value=self._fixture())
        one = zones.get_zones(self.raw, get, code="874132")
        self.assertEqual(one["source"]["date"], "2026-06-30")
        self.assertEqual(one["source"]["license"], "CC BY 4.0")
        self.assertIn("5514", one["crs"]["properties"]["name"])
        feature, = one["features"]
        self.assertEqual(feature["properties"], {
            "nationalCadastalZoningReference": "874132", "label": "Ždiar", "source_date": "2026-06-30",
        })
        self.assertEqual(len(feature["geometry"]["coordinates"][0][0]), 2)
        neighbors = zones.get_zones(self.raw, get, bbox=(20.05, 49.15, 20.45, 49.38))
        self.assertEqual(neighbors["features"], [feature])
        self.assertNotIn("date", neighbors["source"])
        with self.assertRaisesRegex(ValueError, "999999"):
            zones.get_zones(self.raw, get, code="999999")
        self.assertEqual(get.call_count, 1)

    @unittest.skipUnless(importlib.util.find_spec("osgeo"), "Requires GDAL from QGIS")
    def test_wrong_crs_is_not_cached(self):
        with self.assertRaisesRegex(ValueError, "EPSG:5514"):
            zones.get_zones(self.raw, Mock(return_value=self._fixture(4326)), code="874132")
        self.assertFalse(self.file.exists())
        self.assertFalse(self.metadata.exists())
