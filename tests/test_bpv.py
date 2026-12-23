# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
import json
import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

try:
    import numpy as np
    from osgeo import gdal, osr
except ImportError:  # CI checks run without GDAL; the test runs wherever GDAL is installed
    raise unittest.SkipTest("GDAL (osgeo) and numpy are required")

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
from bpv_offset import peak_samples, sample_dvrm05


class BpvOffsetTests(unittest.TestCase):
    def test_lowland_estimate_excludes_duplicate_peaks_and_outliers(self):
        dmr = gdal.GetDriverByName("MEM").Create("", 10, 10, 1, gdal.GDT_Float32)
        dmr.SetGeoTransform((-208000, 2, 0, -1273000, 0, -2))
        nodes = [{"lon": 22 + i / 100, "lat": 48.5, "tags": {"ele": "100 m"}} for i in range(5)]
        overpass = Mock(return_value=json.dumps({"elements": nodes + nodes}).encode())
        with tempfile.TemporaryDirectory() as root, patch("bpv_offset.gdal.Open", return_value=dmr), \
                patch("bpv_offset._peak_tile_height", side_effect=[143, 142, 144, 99, 200]):
            self.assertEqual(peak_samples(root, root, Mock(), overpass), [43, 42, 44])
        overpass.assert_called_once()

    def test_samples_official_grid_over_projected_area(self):
        grid = gdal.GetDriverByName("MEM").Create("", 100, 100, 1, gdal.GDT_Float32)
        grid.SetGeoTransform((17.0, 0.01, 0, 49.0, 0, -0.01))
        geographic = osr.SpatialReference()
        geographic.ImportFromEPSG(4326)
        geographic.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        grid.SetProjection(geographic.ExportToWkt())
        grid.GetRasterBand(1).WriteArray(np.full((100, 100), 43.494, dtype=np.float32))

        projected = osr.SpatialReference()
        projected.ImportFromEPSG(5514)
        projected.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        transform = osr.CoordinateTransformation(geographic, projected)
        points = [
            transform.TransformPoint(lon, lat)
            for lon, lat in ((17.355, 48.087), (17.357, 48.087),
                             (17.355, 48.089), (17.357, 48.089))
        ]
        extent = (
            min(p[0] for p in points), min(p[1] for p in points),
            max(p[0] for p in points), max(p[1] for p in points),
        )

        values = sample_dvrm05(grid, extent)

        self.assertEqual(len(values), 25)
        self.assertAlmostEqual(float(np.median(values)), 43.494, places=3)


if __name__ == "__main__":
    unittest.main()
