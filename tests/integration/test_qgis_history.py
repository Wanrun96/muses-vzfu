# SPDX-License-Identifier: GPL-3.0-only
"""Historical classification and comparison on small, isolated EPSG:5514 grids."""
import csv
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.integration.qgis_support import SCRIPTS


class HistoricalCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if importlib.util.find_spec("qgis") is None:
            raise unittest.SkipTest("PyQGIS is not available")

    def classify(self, row, trace=None, edits=()):
        import numpy as np
        from osgeo import ogr, osr
        with patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
            from raster_io import save_classes

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raster = root / "data" / "raster"
            raster.mkdir(parents=True)
            site = root / "test.yaml"
            site.write_text(json.dumps({
                "ku": {"kod": "000000", "nazov": "Test"}, "pracovny_priecinok": ".",
                "rozsah": {"obvod": [0, 0, 100, 100], "wms": [0, 0, 100, 100]},
                "historia": {"tok_px": trace},
            }), encoding="utf-8")
            crs = osr.SpatialReference()
            crs.ImportFromEPSG(5514)
            db = ogr.GetDriverByName("GPKG").CreateDataSource(str(root / "data" / "test.gpkg"))
            for name, polygons in (("obvod", [(0, 100, 1)]), ("vm1", [(0, 90, 5), (90, 100, 10)])):
                layer = db.CreateLayer(name, crs, ogr.wkbPolygon)
                layer.CreateField(ogr.FieldDefn("kod", ogr.OFTInteger))
                for x, y, code in polygons:
                    f = ogr.Feature(layer.GetLayerDefn())
                    f.SetField("kod", code)
                    f.SetGeometry(ogr.CreateGeometryFromWkt(f"POLYGON (({x} 0,{x} 100,{y} 100,{y} 0,{x} 0))"))
                    self.assertEqual(layer.CreateFeature(f), 0)
            f = layer = db = None
            if edits:
                db = ogr.GetDriverByName("GPKG").CreateDataSource(str(root / "data/hist_overene.gpkg"))
                layer = db.CreateLayer("hist_overene", crs, ogr.wkbPolygon)
                for key in ["kat", "zdroj"]:
                    layer.CreateField(ogr.FieldDefn(key, ogr.OFTString))
                for x, y, category, source in edits:
                    f = ogr.Feature(layer.GetLayerDefn())
                    f.SetField("kat", category)
                    f.SetField("zdroj", source)
                    f.SetGeometry(ogr.CreateGeometryFromWkt(f"POLYGON (({x} 0,{x} 100,{y} 100,{y} 0,{x} 0))"))
                    self.assertEqual(layer.CreateFeature(f), 0)
                f = layer = db = None
            grid = np.tile(np.array(row, dtype=np.uint8), (10, 1))
            save_classes(raster / "hist_trieda.tif", grid, (0, 10, 0, 100, 0, -10), crs.ExportToWkt())
            # Use a worker process so QGIS releases its GeoPackage connection pool on Windows.
            env = dict(os.environ, KP_SITE=str(site), KP_TERRAIN_MODE="", QT_QPA_PLATFORM="offscreen",
                       QGIS_CUSTOM_CONFIG_PATH=str(root / "profile"))
            subprocess.run([sys.executable, "-B", str(SCRIPTS / "build_hist.py")], env=env, check=True, timeout=90)
            tables = root / "tabulky"
            qa = json.loads((tables / "history_qa.json").read_text(encoding="utf-8"))
            self.assertTrue(qa["passed"])
            self.assertAlmostEqual(qa["covered_m2"], 10000)
            with (tables / "B_UM7_historicke_vs_sucasne.csv").open(encoding="utf-8-sig") as file:
                rows = {r["kategória"]: r for r in csv.DictReader(file, delimiter=";")}
            return qa, rows

    def test_hatching_prevents_arable_and_present_stream_inference(self):
        qa, rows = self.classify([4] * 7 + [1, 0, 0])
        self.assertAlmostEqual(qa["unknown_percent"], 90)
        self.assertFalse(qa["comparison_supported"])
        self.assertFalse(qa["arable_by_remainder"])
        self.assertEqual(rows["les, NDV"]["1876 – 1884 (ha)"], "0.1")
        for key in ("orná pôda", "vody, mokrade"):
            self.assertEqual(rows[key]["1876 – 1884 (ha)"], "")
        self.assertTrue(all(not row["zmena (ha)"] for row in rows.values()))
        self.assertIn("90,0 %", rows["Spolu"]["poznámka"])

    def test_modern_stream_alone_is_not_historical_evidence(self):
        qa, rows = self.classify([0] * 10)
        self.assertAlmostEqual(qa["unknown_percent"], 10)
        self.assertEqual(rows["vody, mokrade"]["1876 – 1884 (ha)"], "")
        self.assertEqual(rows["orná pôda"]["1876 – 1884 (ha)"], "0.9")
        self.assertFalse(qa["comparison_supported"])

    def test_manual_trace_and_complete_coverage_preserve_comparison(self):
        qa, rows = self.classify([0] * 10, [(0, 800), (1600, 800)])
        self.assertAlmostEqual(qa["unknown_percent"], 0)
        self.assertTrue(qa["comparison_supported"])
        self.assertEqual(rows["vody, mokrade"]["1876 – 1884 (ha)"], "0.1")
        self.assertEqual(rows["les, NDV"]["zmena (ha)"], "0.9")

    def test_sourced_manual_polygons_override_the_grid_only_where_drawn(self):
        edits = [(0, 25, "les", "archív A"), (25, 50, "lúky a pasienky", "archív B")]
        qa, rows = self.classify([4] * 10, edits=edits)
        self.assertAlmostEqual(qa["unknown_percent"], 50)
        self.assertAlmostEqual(qa["reviewed_ha"], .5)
        self.assertEqual(qa["reviewed_features"][0]["source"], "archív A")
        self.assertEqual(qa["areas_ha"]["les"], .25)
        self.assertFalse(qa["comparison_supported"])
        self.assertEqual(rows["les, NDV"]["zmena (ha)"], "")

    def test_overlapping_edits_are_rejected(self):
        edits = [(0, 50, "les", "archív A"), (40, 90, "orná pôda", "archív B")]
        with self.assertRaises(subprocess.CalledProcessError):
            self.classify([4] * 10, edits=edits)
