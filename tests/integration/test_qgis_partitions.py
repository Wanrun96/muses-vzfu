# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic overlay regressions. Never modify the configured site."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.integration.qgis_support import require_qgis_site


class PartitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_qgis_site()

    def test_split_osm_relations_keep_holes_islands_and_separate_parts(self):
        from osm_geometry import osm_area
        from qgis.core import QgsCoordinateTransform

        def part(role, *points):
            return dict(type="way", role=role,
                        geometry=[dict(lon=x, lat=y) for x, y in points])

        members = [
            part("outer", (0, 0), (0, 10), (10, 10)),
            part("inner", (2, 2), (2, 8), (8, 8)),
            part("outer", (0, 0), (10, 0), (10, 10)),
            part("inner", (8, 8), (8, 2), (2, 2)),
            part("outer", (3, 3), (3, 4), (4, 4), (4, 3), (3, 3)),
            part("", (11, 0), (12, 0), (12, 2), (11, 2), (11, 0)),
            part("inner", (13, 0), (14, 0), (14, 1), (13, 1), (13, 0)),
        ]
        tr = QgsCoordinateTransform()
        shape = osm_area(dict(type="relation", members=members), tr)
        self.assertTrue(shape.isGeosValid())
        self.assertAlmostEqual(shape.area(), 100 - 36 + 1 + 2)
        self.assertTrue(osm_area(members[0], tr).isEmpty())
        partial = dict(type="relation", members=members[:2])
        self.assertTrue(osm_area(partial, tr).isEmpty())

    def test_szo_preserves_small_holes_with_nearly_coincident_edges(self):
        from qgis.core import QgsGeometry, QgsRectangle
        from szo_balance import Coverage

        def rectangle(left, bottom, right, top):
            return QgsGeometry.fromRect(QgsRectangle(left, bottom, right, top))

        x, y = -414000, -1175000
        outer = rectangle(x, y, x + 100, y + 100)
        hole = rectangle(x + 25, y + 25, x + 31, y + 34)
        ring = outer.difference(hole)
        strip = rectangle(x + 31.00000001, y, x + 102, y + 100)
        saved = strip.asWkb()
        for order in ((ring, strip), (strip, ring)):
            coverage = Coverage()
            area = sum(coverage.claim(g) for g in order)
            self.assertAlmostEqual(area, 10200 - 54, places=5)
            self.assertAlmostEqual(coverage.union().area(), area, places=5)
            self.assertEqual(strip.asWkb(), saved)

    def test_long_stream_list_round_trips_without_truncation(self):
        from build_helpers import add_feature, memory_layer
        from build_vzfu import join_names, text_field
        from qgis.core import QgsGeometry, QgsRectangle

        names = [f"Ždiarsky potok {i}" for i in range(25)]
        label = join_names(names)
        self.assertGreater(len(label), 255)
        layer = memory_layer("MultiPolygon", "kanaly", [
            ("nazov", text_field("rieka", label))])
        box = QgsGeometry.fromRect(QgsRectangle(0, 0, 10, 10))
        add_feature(layer, box, [label])
        self.assertEqual(next(layer.getFeatures())["nazov"], label)

    def test_szo_counts_overlapping_features_only_once_in_priority_order(self):
        from qgis.core import QgsGeometry, QgsRectangle
        from szo_balance import Coverage

        def rectangle(left, right):
            return QgsGeometry.fromRect(QgsRectangle(left, 0, right, 10))

        coverage = Coverage()
        self.assertTrue(coverage.union().isEmpty())
        first = QgsGeometry.collectGeometry([rectangle(0, 5), rectangle(8, 10)])
        self.assertEqual(coverage.claim(first), 70)
        self.assertEqual(coverage.claim(rectangle(2, 9)), 30)
        self.assertEqual(coverage.claim(rectangle(4, 8)), 0)
        self.assertEqual(coverage.claim(rectangle(10, 11)), 10)
        self.assertEqual(coverage.union().area(), 110)

    def test_empty_masks_do_not_erase_polygons_or_road_lines(self):
        from build_helpers import difference_or_self, intersection_area
        from build_helpers import union_geometries
        from qgis.core import QgsGeometry, QgsRectangle
        from build_vzfu import exclude_forest_land

        plot = QgsGeometry.fromRect(QgsRectangle(0, 0, 10, 10))
        road = QgsGeometry.fromWkt("LINESTRING(0 5, 10 5)")
        half = QgsGeometry.fromRect(QgsRectangle(0, 0, 5, 10))
        for empty in (union_geometries([]), plot.difference(plot)):
            self.assertEqual(exclude_forest_land(plot, empty).asWkb(), plot.asWkb())
            self.assertEqual(difference_or_self(road, empty).length(), 10)
            self.assertEqual(intersection_area(plot, empty), 0)
            self.assertTrue(difference_or_self(empty, plot).isEmpty())
        self.assertAlmostEqual(difference_or_self(plot, half).area(), 50)
        self.assertAlmostEqual(difference_or_self(road, half).length(), 5)
        self.assertAlmostEqual(intersection_area(half, plot), 50)
        self.assertTrue(difference_or_self(plot, plot).isEmpty())

    def test_hony_without_any_barriers_preserve_the_boundary(self):
        from types import SimpleNamespace
        from qgis.core import QgsGeometry, QgsRectangle
        from build_vzfu import build_hony, remote_arable_area_ha, protected_share
        from build_helpers import memory_layer

        plot = QgsGeometry.fromRect(QgsRectangle(0, 0, 200, 300))
        roads = memory_layer("MultiLineString", "roads", [("kat", "string")])
        network = SimpleNamespace(removed_ids=set(), layer=roads)
        fields = build_hony(plot, network, SimpleNamespace(fixed=QgsGeometry()))
        self.assertEqual([f.area() for f in fields], [60000])
        self.assertAlmostEqual(remote_arable_area_ha(network, plot, set()), 6)
        self.assertEqual(remote_arable_area_ha(network, QgsGeometry(), set()), 0)
        line = QgsGeometry.fromWkt("LINESTRING(0 0, 100 0)")
        self.assertEqual(protected_share(line, QgsGeometry()), 0)

    def test_multipart_exterior_excludes_island_once(self):
        from build_helpers import boundary_parts
        from qgis.core import QgsGeometry

        shape = QgsGeometry.fromWkt(
            "MULTIPOLYGON(((0 0,10 0,10 10,0 10,0 0),(2 2,8 2,8 8,2 8,2 2)),"
            "((3 3,4 3,4 4,3 4,3 3)),((11 0,12 0,12 2,11 2,11 0)))"
        )
        outside, holes, other = boundary_parts(shape)
        self.assertAlmostEqual(outside.area(), 102)
        self.assertAlmostEqual(outside.length(), 46)
        self.assertEqual(len(other), 2)
        self.assertAlmostEqual(sum(h.area() for h in holes), 35)

    def test_empty_wms_mask_survives_reopen_and_replaces_existing_features(self):
        import numpy as np
        from osgeo import ogr
        from raster_io import save_classes
        from fetch_wms import polygonize, srs

        with tempfile.TemporaryDirectory() as tmp:
            gpkg = str(Path(tmp) / "wms.gpkg")
            tif = str(Path(tmp) / "mask.tif")
            for value in (0, 1, 0):
                cells = np.full((8, 8), value, dtype=np.uint8)
                save_classes(tif, cells, (0, 1, 0, 8, 0, -1), srs.ExportToWkt())
                self.assertEqual(polygonize(tif, "test", gpkg), value)
                ds = ogr.Open(gpkg)
                layer = ds.GetLayerByName("test")
                self.assertIsNotNone(layer)
                self.assertEqual(layer.GetFeatureCount(), value)
                self.assertEqual(layer.GetSpatialRef().GetAuthorityCode(None), "5514")
                layer = ds = None

    def test_clip_keeps_native_cells_holes_and_zeroes_with_nan_nodata(self):
        import numpy as np
        from osgeo import gdal, ogr, osr
        from raster_io import clip_to_boundary

        with tempfile.TemporaryDirectory() as tmp:
            gpkg = str(Path(tmp) / "crop.gpkg")
            source = str(Path(tmp) / "input.tif")
            target = str(Path(tmp) / "result.tif")
            crs = osr.SpatialReference()
            crs.ImportFromEPSG(5514)
            db = ogr.GetDriverByName("GPKG").CreateDataSource(gpkg)
            layer = db.CreateLayer("obvod", crs, ogr.wkbPolygon)
            f = ogr.Feature(layer.GetLayerDefn())
            f.SetGeometry(ogr.CreateGeometryFromWkt(
                "POLYGON((1.1 1.1,8.9 1.1,8.9 8.9,1.1 8.9,1.1 1.1),"
                "(2.1 2.1,2.1 4.1,4.1 4.1,4.1 2.1,2.1 2.1))"
            ))
            layer.CreateFeature(f)
            f = layer = db = None
            data = gdal.GetDriverByName("GTiff").Create(
                source, 10, 10, 1, gdal.GDT_Float64
            )
            data.SetProjection(crs.ExportToWkt())
            data.SetGeoTransform((0, 1, 0, 10, 0, -1))
            values = np.arange(100, dtype=float).reshape((10, 10))
            values[1, 1] = 0
            values[0, :] = np.nan
            data.GetRasterBand(1).SetNoDataValue(float("nan"))
            data.GetRasterBand(1).WriteArray(values)
            data = None
            self.assertEqual(clip_to_boundary(source, target, gpkg), 60)
            grid = gdal.Open(target)
            self.assertEqual(grid.GetGeoTransform(), (1, 1, 0, 9, 0, -1))
            expected = values[1:9, 1:9].copy()
            expected[5:7, 1:3] = -9999
            self.assertTrue(np.array_equal(grid.ReadAsArray(), expected))
            grid = None

    def test_coverage_counts_overlaps_once_and_ignores_touching_polygons(self):
        from build_helpers import add_feature, memory_layer, source_coverage
        from qgis.core import QgsGeometry, QgsRectangle

        boundary = QgsGeometry.fromRect(QgsRectangle(0, 0, 10, 10))
        layer = memory_layer("MultiPolygon", "source", [("name", "string")])
        self.assertEqual(source_coverage(layer, boundary)["percent"], 0)
        for start, stop in ((-1, 4), (2, 8), (10, 12)):
            part = QgsGeometry.fromRect(QgsRectangle(start, 0, stop, 10))
            add_feature(layer, part, ["test"])
        info = source_coverage(layer, boundary)
        self.assertAlmostEqual(info["percent"], 80)
        self.assertAlmostEqual(info["uncovered_ha"], 0.002)
        self.assertEqual(info["features"], 2)

    def test_lpis_largest_part_counts_only_land_inside_project(self):
        from build_helpers import add_feature, clipped_polygons, memory_layer
        from qgis.core import QgsGeometry, QgsRectangle

        boundary = QgsGeometry.fromRect(QgsRectangle(0, 0, 10, 10))
        layer = memory_layer("MultiPolygon", "lpis", [("name", "string")])
        self.assertEqual(list(clipped_polygons(layer, boundary)), [])
        for start, stop in ((-100, 1), (2, 8), (10, 12)):
            part = QgsGeometry.fromRect(QgsRectangle(start, 0, stop, 10))
            add_feature(layer, part, ["test"])
        areas = sorted(g.area() for g in clipped_polygons(layer, boundary))
        self.assertEqual(areas, [10, 60])

    def test_history_nodata_allowed_only_outside_the_project(self):
        import numpy as np
        from osgeo import gdal, ogr, osr
        from raster_io import check_history_grid

        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "area.gpkg")
            crs = osr.SpatialReference()
            crs.ImportFromEPSG(5514)
            source = ogr.GetDriverByName("GPKG").CreateDataSource(path)
            layer = source.CreateLayer("obvod", crs, ogr.wkbPolygon)
            f = ogr.Feature(layer.GetLayerDefn())
            f.SetGeometry(ogr.CreateGeometryFromWkt(
                "POLYGON((2.1 2.1,2.1 4.9,4.9 4.9,4.9 2.1,2.1 2.1))"
            ))
            layer.CreateFeature(f)
            f = layer = source = None
            grid = gdal.GetDriverByName("MEM").Create("", 6, 6, 1, gdal.GDT_Byte)
            grid.SetProjection(crs.ExportToWkt())
            grid.SetGeoTransform((0, 1, 0, 6, 0, -1))
            band = grid.GetRasterBand(1)
            band.SetNoDataValue(255)
            data = np.zeros((6, 6), dtype=np.uint8)
            data[-1, :] = 255
            band.WriteArray(data)
            self.assertEqual(check_history_grid(grid, path), 6)
            data[2, 2] = 255
            band.WriteArray(data)
            with self.assertRaisesRegex(ValueError, "Missing historical"):
                check_history_grid(grid, path)
            data[2, 2] = 7
            band.WriteArray(data)
            with self.assertRaisesRegex(ValueError, "Unknown historical"):
                check_history_grid(grid, path)

    def test_historical_zero_rows_survive_geotiff_roundtrip(self):
        import numpy as np
        from osgeo import gdal
        from raster_io import save_classes

        values = np.ones((726, 566), dtype=np.uint8)
        values[140:154, :] = 0
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hist_trieda.tif"
            save_classes(path, values, (0, 10, 0, 7260, 0, -10), "")
            data = gdal.Open(str(path))
            self.assertTrue(np.array_equal(values, data.ReadAsArray()))
            data = None

    def test_decision_is_retained_and_changed_variants_are_reported(self):
        # QGIS keeps a per-process OGR connection pool on Windows.
        import subprocess
        import sys

        runner = (
            "from tests.integration.test_qgis_partitions import PartitionTests;"
            "import sys;PartitionTests.setUpClass();"
            "PartitionTests().check_decision(sys.argv[1])"
        )
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(
                [sys.executable, "-c", runner, tmp],
                cwd=Path(__file__).resolve().parents[2],
                check=True,
            )

    def check_decision(self, tmp):
        from build_helpers import add_feature, memory_layer
        from qgis.core import QgsGeometry, QgsRectangle
        from review_store import compare, record

        data = Path(tmp) / "data"
        data.mkdir()
        automatic = memory_layer("MultiPolygon", "hony", [("kod", "string")])
        automatic.setCustomProperty("muses/source", "hony")
        add_feature(
            automatic, QgsGeometry.fromRect(QgsRectangle(0, 0, 10, 10)), ["H"]
        )
        selected = list(automatic.getFeatures())
        auto = record(data / "auto.gpkg", automatic, selected, "model")
        self.assertTrue(auto.isValid())
        auto = None
        saved = record(data / "posudene.gpkg", automatic, selected, "survey")
        approved = next(saved.getFeatures())
        uid = approved["uid"]
        original = compare(tmp, data / "auto.gpkg")[0]
        self.assertFalse(original["automatic_changed"])
        self.assertFalse(original["manual_changed"])
        self.assertTrue(saved.startEditing())
        edited = QgsGeometry.fromRect(QgsRectangle(0, 0, 10, 9))
        edited.convertToMultiType()
        self.assertTrue(saved.changeGeometry(approved.id(), edited))
        self.assertTrue(saved.commitChanges())
        saved = None
        result = compare(tmp, data / "auto.gpkg")[0]
        self.assertTrue(result["manual_changed"])
        self.assertFalse(result["automatic_changed"])
        self.assertEqual(result["uid"], uid)
    def test_only_connected_roads_count_for_access(self):
        from network_review import reachable
        from qgis.core import QgsGeometry

        parts = [
            QgsGeometry.fromWkt("LINESTRING(0 0,10 0)"),
            QgsGeometry.fromWkt("LINESTRING(5 0,5 20)"),
            QgsGeometry.fromWkt("LINESTRING(5 20.5,50 20.5)"),
            QgsGeometry.fromWkt("LINESTRING(52 20.5,65 20.5)"),
        ]
        self.assertEqual(reachable(parts, [0], 1), {0, 1, 2})
        self.assertEqual(reachable(parts, [0], 0), {0, 1})
        self.assertFalse(reachable(parts, [], 1))

    def test_nested_geometry_collection_preserves_both_polygons(self):
        import build_helpers as h
        from qgis.core import QgsGeometry

        source = QgsGeometry.fromWkt(
            "GEOMETRYCOLLECTION (POLYGON ((0 0,0 10,10 10,10 0,0 0)),"
            "GEOMETRYCOLLECTION (POLYGON ((12 0,12 2,14 2,14 0,12 0)),"
            "LINESTRING (0 0,1 0),POINT (0 0)))"
        )
        layer = h.memory_layer("MultiPolygon", "ppv", [("kod", "string")])
        h.add_feature(layer, source, ["C"])
        self.assertEqual(layer.featureCount(), 1)
        feature = next(layer.getFeatures())
        self.assertEqual(feature["kod"], "C")
        self.assertAlmostEqual(feature.geometry().area(), 104)
        self.assertTrue(feature.geometry().isMultipart())

    def test_equal_gap_and_overlap_must_not_cancel(self):
        import build_helpers as h
        from qgis.core import QgsGeometry, QgsRectangle

        def box(x1, x2):
            return QgsGeometry.fromRect(QgsRectangle(x1, 0, x2, 10))

        layer = h.memory_layer("MultiPolygon", "ppv", [("kod", "string")])
        h.add_feature(layer, box(0, 6), ["A"])
        h.add_feature(layer, box(5, 9), ["B"])
        boundary = box(0, 10)
        metrics = h.partition_metrics(boundary, layer.getFeatures())
        self.assertAlmostEqual(metrics["missing_m2"], 10)
        self.assertAlmostEqual(metrics["overlap_m2"], 10)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                h.validate_partition(layer, boundary, Path(tmp) / "qa.json")

    def test_altitude_precedence_and_custom_rules(self):
        import site_cfg as cfg

        for height, expected in (
            (280, ["Al", "C"]),
            (500, ["Al", "Fc", "Fs", "C"]),
            (720, ["Al", "Fms", "Fs", "C"]),
            (1200, ["Al", "Fs", "Fms", "C"]),
        ):
            rules = cfg._height_preset(height)
            self.assertEqual([r["kod"] for r in rules], expected)
            self.assertEqual(rules[-1]["pravidlo"], "ostatne")
        with patch.object(cfg, "cfg", return_value=[{"kod": "user"}]):
            self.assertEqual(cfg.ppv_rules(), [{"kod": "user"}])

    def test_dividing_road_tests_real_parts_and_respects_belts(self):
        import build_vzfu as vz
        from qgis.core import QgsGeometry, QgsRectangle

        field = QgsGeometry.fromRect(QgsRectangle(0, 0, 1600, 750))
        network = vz.RoadNetwork(None, QgsGeometry(), QgsGeometry())
        first = vz.equal_area_cut_line
        short = QgsGeometry.fromWkt("LINESTRING(800 0,800 10)")
        with patch.object(
            vz, "equal_area_cut_line", side_effect=[short, first(field, 0, 0.45)]
        ) as cut:
            line = vz.dividing_road(field, field, network)
        self.assertEqual(cut.call_count, 2)
        pieces = vz.geometry_parts(field.difference(line.buffer(3.5, 2)))
        self.assertEqual(len(pieces), 2)
        self.assertLess(max(p.area() for p in pieces), 0.55 * field.area())
        network.belt_land = field
        self.assertIsNone(vz.dividing_road(field, field, network))
