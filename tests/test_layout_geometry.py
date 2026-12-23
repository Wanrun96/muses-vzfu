"""QGIS-independent tests of page geometry, templates and placement."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from layout_engine.geometry.extent import (  # noqa: E402
    centered_extent,
    extent_covers,
    extent_fill_ratio,
    normalize_bounds,
    union_bounds,
)
from layout_engine.geometry.occupancy import (  # noqa: E402
    area_ratio,
    displayed_territory_mm2,
    unused_area_ratio,
)
from layout_engine.geometry.orientation import (  # noqa: E402
    orientation_allowed,
    page_orientation,
)
from layout_engine.geometry.placement import map_decorations  # noqa: E402
from layout_engine.geometry.scale import (  # noqa: E402
    format_scale,
    required_scale,
    scale_bar_segment,
    scale_matches,
    select_standard_scale,
)
from layout_engine.models import (  # noqa: E402
    LayoutConfig,
    Orientation,
    Rect,
    Template,
)
from layout_engine.templates import (  # noqa: E402
    HeaderText,
    header_blocks,
    metadata_blocks,
    template_geometry,
)


class ExtentTests(unittest.TestCase):
    def test_normalize_rejects_degenerate_bounds(self):
        for bounds in ((0, 0, 1), (0, 0, 0, 5), (0, 0, float("nan"), 1)):
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                normalize_bounds(bounds)

    def test_union_always_contains_study_area(self):
        self.assertEqual(union_bounds(None, (0, 0, 5, 5)), (0, 0, 5, 5))
        self.assertEqual(union_bounds((2, -3, 4, 4), (0, 0, 5, 5)), (0, -3, 5, 5))

    def test_centered_extent_matches_frame_at_scale(self):
        extent = centered_extent((0, 0, 1000, 500), Rect(0, 0, 200, 100), 10000)
        self.assertEqual(extent, (-500.0, -250.0, 1500.0, 750.0))
        self.assertAlmostEqual(
            extent_fill_ratio((0, 0, 1000, 500), Rect(0, 0, 200, 100), 10000), 0.25
        )

    def test_extent_cover_tolerance_is_relative(self):
        self.assertTrue(extent_covers((0, 0, 100, 100), (0, 0, 100, 100)))
        self.assertTrue(extent_covers((0, 0, 100, 100), (-1e-6, 0, 100, 100)))
        self.assertFalse(extent_covers((0, 0, 100, 100), (-1, 0, 100, 100)))


class ScaleTests(unittest.TestCase):
    def test_required_scale_includes_padding(self):
        self.assertAlmostEqual(
            required_scale(2000, 1000, Rect(0, 0, 100, 100), 0.1), 22000.0
        )

    def test_standard_scale_selection(self):
        allowed = (10000, 25000, 50000)
        self.assertEqual(select_standard_scale(allowed, 10000), 10000)
        self.assertEqual(select_standard_scale(allowed, 10001), 25000)
        self.assertIsNone(select_standard_scale(allowed, 60000))

    def test_presentation_values(self):
        self.assertEqual(format_scale(25000), "25 000")
        self.assertEqual(scale_bar_segment(75000), 1000)
        self.assertEqual(scale_bar_segment(12345), 500)
        self.assertTrue(scale_matches(25000.5, 25000))
        self.assertFalse(scale_matches(25010, 25000))


class OrientationAndOccupancyTests(unittest.TestCase):
    def test_orientation_rules(self):
        portrait = LayoutConfig(orientation=Orientation.PORTRAIT)
        self.assertTrue(orientation_allowed(Template.VERTICAL, portrait))
        self.assertFalse(orientation_allowed(Template.CLASSIC, portrait))
        self.assertTrue(orientation_allowed(Template.CLASSIC, LayoutConfig()))
        self.assertEqual(page_orientation(297, 420), Orientation.PORTRAIT)

    def test_occupancy_metrics(self):
        self.assertAlmostEqual(area_ratio(Rect(0, 0, 10, 10), 20, 10), 0.5)
        self.assertEqual(unused_area_ratio([Rect(0, 0, 20, 10)], 20, 10), 0.0)
        self.assertAlmostEqual(
            unused_area_ratio([Rect(0, 0, 5, 10), Rect(5, 0, 5, 10)], 20, 10), 0.5
        )
        self.assertAlmostEqual(displayed_territory_mm2(4e6, 1e6, 10000), 10000.0)


class TemplateTests(unittest.TestCase):
    def test_every_template_keeps_regions_inside_panel_and_page(self):
        config = LayoutConfig()
        for template in Template:
            geometry = template_geometry(template, config, 60.0)
            page = Rect(0, 0, geometry.page_width, geometry.page_height)
            with self.subTest(template=template):
                self.assertTrue(page.contains(geometry.map_rect))
                self.assertFalse(geometry.map_rect.overlaps(geometry.panel_rect))
                for region in (
                    geometry.header_rect,
                    geometry.legend_rect,
                    geometry.info_rect,
                ):
                    self.assertTrue(geometry.panel_rect.contains(region))

    def test_vertical_template_is_portrait(self):
        geometry = template_geometry(Template.VERTICAL, LayoutConfig())
        self.assertEqual((geometry.page_width, geometry.page_height), (297.0, 420.0))

    def test_legacy_geometry_is_fixed(self):
        geometry = template_geometry(Template.LEGACY, LayoutConfig(margin_mm=30), 120)
        self.assertEqual(geometry.map_rect, Rect(10.0, 10.0, 285.0, 277.0))

    def test_header_blocks_include_part_only_when_present(self):
        header = Rect(0, 0, 100, 52)
        content = HeaderText("Projekt", "Head", None, "Účelová mapa X", "Title")
        with_part = HeaderText("Projekt", "Head", "Časť A", "Účelová mapa X", "Title")
        for template in (Template.CLASSIC, Template.HORIZONTAL):
            with self.subTest(template=template):
                plain = header_blocks(template, header, content)
                parted = header_blocks(template, header, with_part)
                self.assertEqual(len(parted), len(plain) + 1)
                self.assertIn("Časť A", [block.text for block in parted])
                self.assertTrue(all(block.rect.width == 96 for block in plain))

    def test_long_titles_use_smaller_font(self):
        header = Rect(0, 0, 100, 52)
        short = HeaderText("P", "H", None, "D", "x" * 10)
        long = HeaderText("P", "H", None, "D", "x" * 95)
        self.assertEqual(header_blocks(Template.CLASSIC, header, short)[-1].size, 9.5)
        self.assertEqual(header_blocks(Template.CLASSIC, header, long)[-1].size, 8)

    def test_metadata_source_block_is_optional(self):
        info = Rect(0, 0, 90, 65)
        self.assertEqual(len(metadata_blocks(Template.CLASSIC, info, "i", "")), 1)
        blocks = metadata_blocks(Template.HORIZONTAL, info, "i", "ZBGIS")
        self.assertEqual(blocks[1].text, "Zdroj údajov: ZBGIS")
        self.assertTrue(blocks[1].italic)


class PlacementTests(unittest.TestCase):
    def test_decorations_stay_inside_map_frame(self):
        map_rect = Rect(8, 8, 280, 281)
        placement = map_decorations(map_rect)
        self.assertTrue(map_rect.contains(placement.north_arrow))
        self.assertTrue(map_rect.contains(placement.scale_bar.background))
        self.assertTrue(map_rect.contains(placement.inset))
        self.assertFalse(placement.north_arrow.overlaps(placement.inset))

    def test_inset_is_capped_for_small_frames(self):
        placement = map_decorations(Rect(0, 0, 100, 100))
        self.assertEqual((placement.inset.width, placement.inset.height), (30.0, 30.0))


if __name__ == "__main__":
    unittest.main()
