# SPDX-License-Identifier: GPL-3.0-only
"""Configuration checks run with Python alone. Geometry tests use python-qgis."""
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import windbreaks as wb

try:
    from qgis.core import QgsGeometry, QgsRectangle
except ModuleNotFoundError:
    QgsGeometry = None


class ConfigurationTests(unittest.TestCase):
    def test_existing_sites_require_no_wind_data(self):
        self.assertIsNone(wb.settings(None))
        self.assertIsNone(wb.settings(False))

    def test_explicit_direction_and_valid_distances(self):
        for bad in [{}, True, {"smer_vetra_deg": -1}, {"smer_vetra_deg": 360},
                    {"smer_vetra_deg": False}, {"smer_vetra_deg": math.nan},
                    {"smer_vetra_deg": 0, "min_erozia": 1},
                    {"smer_vetra_deg": 90, "min_dlzka_m": 0},
                    {"smer_vetra_deg": 30, "min_plocha_ha": -1},
                    {"smer_vetra_deg": 315, "rozstup_m": 12}]:
            with self.subTest(value=bad), self.assertRaises(ValueError):
                wb.settings(bad)

    def test_true_north_and_opposite_winds(self):
        options = wb.settings({"smer_vetra_deg": 315})
        self.assertEqual(options.grid_bearing(0), 45)
        self.assertEqual(options.grid_bearing(2.5), 47.5)
        self.assertEqual(wb.Settings(135).grid_bearing(2.5), 47.5)
        self.assertEqual(wb.Settings(0).grid_bearing(-3), 87)


def box(x, y, w, h):
    return QgsGeometry.fromRect(QgsRectangle(x, y, x + w, y + h))


@unittest.skipIf(QgsGeometry is None, "Run geometry tests using python-qgis.bat")
class WindbreakGeometryTests(unittest.TestCase):
    def test_spacing_width_and_length(self):
        site = box(0, 0, 1200, 600)
        pairs = list(wb.strips(site, QgsGeometry(), wb.Settings(270), 0))
        self.assertEqual(len(pairs), 3)
        for (axis, belt), x in zip(pairs, (200, 600, 1000)):
            self.assertAlmostEqual(axis.length(), 588)
            self.assertAlmostEqual(axis.boundingBox().xMinimum(), x)
            self.assertAlmostEqual(belt.area(), 12 * axis.length())
            self.assertTrue(site.contains(belt))
        self.assertAlmostEqual(QgsGeometry.unaryUnion([p for _, p in pairs]).area(),
                               sum(p.area() for _, p in pairs))

    def test_extreme_risk_and_arable_boundary(self):
        class Zone(dict):
            def geometry(self):
                return box((self["Erozia"] - 1) * 400, 0, 400, 600)

        class Risk:
            def getFeatures(self):
                return [Zone(Erozia=c) for c in (1, 2, 3, 4)]

        field = box(0, 100, 1450, 500)
        for level in (2, 3, 4):
            opt = wb.Settings(90, min_erozia=level)
            exposed = wb.exposed_land(field, Risk(), opt)
            self.assertAlmostEqual(exposed.area(), (1450 - 400 * (level - 1)) * 500)
            self.assertTrue(list(wb.strips(exposed, QgsGeometry(), opt, 0)))

        unaffected = wb.exposed_land(box(0, 0, 200, 600), Risk(), wb.Settings(0))
        self.assertTrue(unaffected.isEmpty())

    def test_infrastructure_and_previous_design_take_precedence(self):
        class Road(dict):
            def geometry(self):
                return QgsGeometry.fromWkt("LINESTRING(0 300, 400 300)")

        class Layer:
            def __init__(self, name):
                self.name = name

            def getFeatures(self, request):
                return [Road(type="secondary")] if self.name == "osm_roads" else []

        area = box(0, 0, 400, 1200)
        power = QgsGeometry.collectGeometry([box(0, 600, 400, 2), box(800, 900, 400, 2)])
        corridor = box(0, 870, 400, 60)
        excluded = wb.obstacles(area, Layer, [corridor], power, QgsGeometry())
        self.assertFalse(excluded.intersects(box(800, 900, 400, 2)))
        pairs = list(wb.strips(area, excluded, wb.Settings(90), 0))
        self.assertEqual(len(pairs), 4)
        for axis, belt in pairs:
            self.assertGreaterEqual(belt.distance(Road().geometry()), 25)
            self.assertGreaterEqual(belt.distance(power), 20)
            self.assertFalse(belt.intersects(corridor))

    def test_cut_at_road_and_hole(self):
        site = box(0, 0, 400, 1200).difference(box(175, 270, 50, 80))
        road = box(-50, 640, 500, 20)
        pairs = list(wb.strips(site, road, wb.Settings(270), 0))
        self.assertEqual(len(pairs), 3)
        for axis, belt in pairs:
            self.assertGreaterEqual(axis.length(), 150)
            self.assertAlmostEqual(belt.difference(site).area(), 0)
            self.assertAlmostEqual(belt.intersection(road).area(), 0)

    def test_small_patches_and_blocked_land(self):
        site = box(0, 0, 400, 600)
        for patch, blocked in [(site, site), (box(0, 0, 100, 180), QgsGeometry()),
                               (box(0, 0, 400, 160), QgsGeometry()), (QgsGeometry(), site)]:
            self.assertEqual(list(wb.strips(patch, blocked, wb.Settings(90), 0)), [])

    def test_angled_strip_on_requested_grid(self):
        options = wb.Settings(315, sirka_m=10, rozstup_m=500)
        pairs = list(wb.strips(box(0, 0, 800, 900), QgsGeometry(), options, 2.3))
        self.assertTrue(pairs)
        for axis, belt in pairs:
            a, b = axis.asPolyline()
            self.assertAlmostEqual(a.azimuth(b) % 180, 47.3)
            self.assertAlmostEqual(belt.area(), axis.length() * 10, places=4)


if __name__ == "__main__":
    unittest.main()
