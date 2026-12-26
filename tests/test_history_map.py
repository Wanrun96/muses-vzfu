# SPDX-License-Identifier: GPL-3.0-only
"""Historical maps must report unreadable land separately from measured zeros."""
import csv
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
with patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
    import history_map as history


class CoverageTests(unittest.TestCase):
    def test_partial_and_legacy_categories_are_counted(self):
        area, share = history.coverage({
            "les": 2, "lúky a pasienky": 8, "nerozpoznané": 67,
            "nerozpoznané (III. VM nečitateľná)": 23,
        })
        self.assertEqual((area, share), (90, 90))
        notes = " ".join(history.incomplete_notes(area, share, False))
        self.assertIn("90,0 % obvodu", notes)
        self.assertIn("nemožno", notes)
        self.assertNotIn("Zelený obrys", notes)
        self.assertEqual(history.coverage({"les": 10}), (0, 0))
        self.assertEqual(history.coverage({"nerozpoznané": 10}), (10, 100))
        with self.assertRaises(ValueError):
            history.coverage({})

    def test_missing_meadows_do_not_become_a_measured_zero(self):
        self.assertIn("nepodarilo rozpoznať", history.meadow_note(0))
        self.assertIn("< 0,1 %", history.meadow_note(0.0003))
        self.assertIn("25,0 %", history.meadow_note(0.25))
        self.assertIn("> 99,9 %", history.meadow_note(0.99999))

    def test_comparison_tool_distinguishes_geometry_from_interpretation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "tools/terrain_compare.py"
            script.parent.mkdir()
            shutil.copyfile(ROOT / "tools/terrain_compare.py", script)
            output = root / "work/_tests"
            for name, unknown in (("t_new", "nerozpoznané"), ("t_old", "nerozpoznané (III. VM nečitateľná)")):
                site = output / name
                tables = site / "tabulky"
                tables.mkdir(parents=True)
                (site / "stats.json").write_text(json.dumps({"exit": 0, "n_pdf": 29}), encoding="utf-8")
                (tables / "obvod_vymery.csv").write_text(
                    "názov;ha\nvýmera obvodu netto (ha);200\n", encoding="utf-8"
                )
                (tables / "B_UM7_historicke_vs_sucasne.csv").write_text(
                    f"kategória;ha;%\norná pôda;;\nles, NDV;10;5\n{unknown};190;95\nSpolu;200;100\n",
                    encoding="utf-8",
                )
            result = subprocess.run(
                [sys.executable, "-B", str(script)], cwd=root, env=dict(os.environ, PYTHONPATH=str(SCRIPTS)),
                check=True, capture_output=True, encoding="utf-8",
            )
            self.assertNotIn("historical arable = 0", result.stdout)
            with (output / "compare.csv").open(encoding="utf-8-sig") as file:
                rows = list(csv.DictReader(file, delimiter=";"))
            self.assertEqual(len(rows), 2)
            for row in rows:
                self.assertEqual(float(row["hist_cover_%"]), 100)
                self.assertEqual(float(row["hist_interpreted_%"]), 5)
                self.assertEqual(float(row["hist_nerozp_%"]), 95)
                self.assertEqual(row["hist_orna_ha"], "")


@unittest.skipUnless(importlib.util.find_spec("osgeo"), "Requires GDAL")
class BackdropTests(unittest.TestCase):
    def test_in_memory_mask_respects_holes_and_leaves_the_portable_scan_unchanged(self):
        from osgeo import gdal, ogr, osr
        with patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
            from raster_io import portable_history_vrt

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "Ždiar"
            root.mkdir()
            db_path, scan, vrt = root / "site.gpkg", root / "scan.tif", root / "scan.vrt"
            crs = osr.SpatialReference()
            crs.ImportFromEPSG(5514)
            db = ogr.GetDriverByName("GPKG").CreateDataSource(str(db_path))
            boundary = db.CreateLayer("obvod", crs, ogr.wkbPolygon)
            feature = ogr.Feature(boundary.GetLayerDefn())
            feature.SetGeometry(ogr.CreateGeometryFromWkt(
                "POLYGON((1 1,9 1,9 9,1 9,1 1),(4 4,4 6,6 6,6 4,4 4))"
            ))
            self.assertEqual(boundary.CreateFeature(feature), 0)
            feature = boundary = db = None
            src = gdal.GetDriverByName("GTiff").Create(str(scan), 10, 10, 3, gdal.GDT_Byte)
            for band in (1, 2, 3):
                src.GetRasterBand(band).Fill(17 * band)
            src = None
            gdal.Translate(str(vrt), str(scan), format="VRT", outputBounds=[0, 10, 10, 0], outputSRS="EPSG:5514")
            portable_history_vrt(vrt, scan)
            saved = vrt.read_bytes()
            with history.masked_backdrop(vrt, db_path) as (view, alpha):
                ds = gdal.Open(view)
                mask = ds.GetRasterBand(alpha).ReadAsArray()
                self.assertEqual(ds.GetRasterBand(alpha).GetColorInterpretation(), gdal.GCI_AlphaBand)
                self.assertEqual(mask[0, 0], 0)
                self.assertEqual(mask[2, 2], 255)
                self.assertEqual(mask[5, 5], 0)
                self.assertEqual(int(mask.sum()), 60 * 255)
                self.assertEqual(ds.GetRasterBand(3).ReadAsArray()[2, 2], 51)
                ds = None
            self.assertIsNone(gdal.VSIStatL(view))
            self.assertEqual(saved, vrt.read_bytes())
            self.assertNotIn(b"/vsimem", saved)
