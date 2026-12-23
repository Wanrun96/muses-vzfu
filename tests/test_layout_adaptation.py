"""Readability concessions, series target scale, page formats, scale bar and atlas (ARC-013).

QGIS-independent: legend sizes and text metrics are estimated.
"""

import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from layout_engine.candidates import (  # noqa: E402
    legend_variants,
    plan_candidates,
    rank_candidates,
    series_reference,
)
from layout_engine.config import parse_layout_config  # noqa: E402
from layout_engine.exceptions import LayoutConfigurationError  # noqa: E402
from layout_engine.geometry.atlas import (  # noqa: E402
    atlas_tiles,
    tile_filename,
    tile_ground_size,
)
from layout_engine.geometry.scale import (  # noqa: E402
    scale_bar_labels_fit,
    scale_bar_spec,
)
from layout_engine.context import BuiltLayout  # noqa: E402
from layout_engine.models import (  # noqa: E402
    Concession,
    ContentMeasurement,
    LayoutConfig,
    Orientation,
    Rect,
    Template,
    concession_names,
)
from layout_engine.report import build_layout_report, scale_warning  # noqa: E402
from layout_engine.templates import HeaderText, PanelInput, PanelText  # noqa: E402
from layout_engine.text_fit import EstimatedTextMetrics  # noqa: E402
from layout_engine.text import metadata_text  # noqa: E402

from test_layout_pipeline import (  # noqa: E402
    SITE,
    FakeLayer,
    FakeProject,
    FakeRenderer,
    make_engine,
)
from layout_engine.sheet import Sheet  # noqa: E402

# Study area of the Modra run (S-JTSK), 8.7 x 11.7 km, about 45 km².
MODRA = (-561244.0, -1264822.0, -552514.0, -1253136.0)
MODRA_AREA = 4.5e7
METRICS = EstimatedTextMetrics()
HEADER = HeaderText(
    "Projekt pozemkových úprav\nv obvode PPÚ k. ú. Modra",
    "Miestny územný systém ekologickej stability",
    None,
    "Výsledná mapa č. 3",
    "Mapa návrhu MÚSES pre účely pozemkových úprav",
)
INFO = "\n".join("riadok %d" % index for index in range(10))
NOTES = ("Podklady: VM 1, B_UM-3, 4b, 5 – 7, RÚSES Pezinok; overiť a upraviť.",) * 3
PANEL = PanelInput(PanelText(HEADER, INFO, "Vlastný návrh", notes=NOTES), METRICS)
# Legend of VM-3 as measured in the 2026-12-10 run (8 pt) and a 7 pt estimate.
LONG_8PT = {1: (100.0, 205.0), 2: (187.1, 130.0), 3: (279.2, 95.0)}
LONG_7PT = {key: (w * 0.875, h * 0.875) for key, (w, h) in LONG_8PT.items()}
SHORT_8PT = {1: (95.0, 90.0), 2: (180.0, 50.0), 3: (260.0, 35.0)}
SHORT_7PT = {key: (w * 0.875, h * 0.875) for key, (w, h) in SHORT_8PT.items()}


def best(config, sizes_by_font, bounds=MODRA, panel=PANEL):
    plan = plan_candidates(
        bounds, MODRA_AREA, 25000, config, None, panel, sizes_by_font
    )
    return rank_candidates(plan.candidates)[0], plan


class ConfigTests(unittest.TestCase):
    def test_defaults_keep_a3_only_and_no_atlas(self):
        config = parse_layout_config()
        self.assertEqual(config.page_formats, ("A3",))
        self.assertEqual(config.page_format, "A3")
        self.assertFalse(config.atlas)
        self.assertIsNone(config.series_scale)

    def test_format_list_is_ordered_smallest_first(self):
        config = parse_layout_config({"page": {"format": ["A1", "A3", "A2"]}})
        self.assertEqual(config.page_formats, ("A3", "A2", "A1"))
        self.assertEqual(config.page_format, "A3")

    def test_invalid_page_options_are_rejected(self):
        for section in (
            {"page": {"format": "A4"}},
            {"page": {"format": []}},
            {"page": {"atlas": "yes"}},
            {"page": {"atlas_overlap": 0.6}},
            {"scale": {"series": 0}},
            {"scale": {"series": 5e4}},
        ):
            with self.subTest(section=section):
                with self.assertRaises(LayoutConfigurationError):
                    parse_layout_config(section)

    def test_series_scale_and_atlas_are_parsed(self):
        config = parse_layout_config(
            {"page": {"atlas": True, "atlas_overlap": 0.1}, "scale": {"series": 10000}}
        )
        self.assertTrue(config.atlas)
        self.assertEqual(config.atlas_overlap, 0.1)
        self.assertEqual(config.series_scale, 10000)


class SeriesTargetTests(unittest.TestCase):
    def test_modra_target_is_landscape_1_50000(self):
        self.assertEqual(
            series_reference(MODRA, 25000, LayoutConfig()),
            (50000, Orientation.LANDSCAPE),
        )

    def test_configured_series_scale_wins(self):
        config = LayoutConfig(series_scale=25000)
        self.assertEqual(series_reference(MODRA, 25000, config)[0], 25000)

    def test_variants_are_ordered_by_format_then_concession(self):
        config = LayoutConfig(page_formats=("A3", "A2"))
        variants = legend_variants(config, [8.0, 7.0], has_notes=True)
        keys = [(item.page_format, item.concession) for item in variants]
        self.assertEqual(keys, sorted(keys, key=lambda k: (k[0] != "A3", k[1])))
        self.assertEqual(variants[0].concession, 0)
        self.assertEqual(len(variants), 2 * 8)


class ConcessionLadderTests(unittest.TestCase):
    def test_long_legend_keeps_landscape_series_scale(self):
        """The 2026-12-10 regression: VM-3 went to portrait 1:75 000."""
        chosen, _ = best(LayoutConfig(), {8.0: LONG_8PT, 7.0: LONG_7PT})
        self.assertEqual(chosen.scale, 50000)
        self.assertEqual(chosen.orientation, Orientation.LANDSCAPE)
        self.assertEqual(chosen.template, Template.CLASSIC)
        self.assertTrue(chosen.meets_target)
        self.assertGreater(chosen.concession, 0)

    def test_short_legend_needs_no_concession(self):
        chosen, _ = best(LayoutConfig(), {8.0: SHORT_8PT, 7.0: SHORT_7PT})
        self.assertEqual(chosen.concession, 0)
        self.assertEqual(chosen.legend_font_size, 8.0)
        self.assertEqual(chosen.legend_columns, 1)
        self.assertEqual(chosen.scale, 50000)

    def test_smaller_font_is_tried_before_a_wide_panel(self):
        # Fits the standard panel only at 7 pt.
        sizes = {8.0: {1: (100.0, 175.0)}, 7.0: {1: (90.0, 150.0)}}
        chosen, _ = best(LayoutConfig(max_legend_columns=1), sizes)
        self.assertEqual(chosen.concession, Concession.SMALLER_FONT)
        self.assertEqual(chosen.legend_font_size, 7.0)

    def test_concessions_never_buy_a_more_detailed_scale(self):
        """Level 0 at the target wins over concessions at a finer scale."""
        chosen, plan = best(LayoutConfig(), {8.0: SHORT_8PT, 7.0: SHORT_7PT})
        finer = [item for item in plan.candidates if item.scale < chosen.scale]
        for item in finer:
            self.assertGreater(item.concession, chosen.concession)

    def test_larger_format_only_when_a3_misses_the_target(self):
        config = LayoutConfig(page_formats=("A3", "A2"))
        short, _ = best(config, {8.0: SHORT_8PT, 7.0: SHORT_7PT})
        self.assertEqual(short.page_format, "A3")
        # A legend too tall for any A3 panel: A2 keeps the target scale.
        huge = {8.0: {1: (120.0, 400.0)}, 7.0: {1: (110.0, 360.0)}}
        chosen, _ = best(replace(config, max_legend_columns=1), huge)
        self.assertEqual(chosen.page_format, "A2")
        self.assertTrue(chosen.meets_target)

    def test_unreachable_target_takes_the_most_detailed_scale(self):
        config = LayoutConfig(series_scale=10000)  # Modra needs 1:50 000 on A3
        chosen, plan = best(config, {8.0: SHORT_8PT, 7.0: SHORT_7PT})
        self.assertFalse(chosen.meets_target)
        self.assertEqual(chosen.scale, min(item.scale for item in plan.candidates))
        self.assertIn("coarser than the series target", scale_warning(chosen))

    def test_rejections_name_the_variant(self):
        _, plan = best(LayoutConfig(), {8.0: LONG_8PT, 7.0: LONG_7PT})
        texts = [item.describe() for item in plan.rejected]
        self.assertTrue(any("[7 pt" in text for text in texts))


class ReportTests(unittest.TestCase):
    def test_report_shows_the_real_format_and_concessions(self):
        chosen, _ = best(LayoutConfig(), {8.0: LONG_8PT, 7.0: LONG_7PT})
        a2 = replace(chosen, page_format="A2")
        report = build_layout_report(a2, "č. 3", "passed", "success", "success")
        self.assertEqual(report["page_format"], "A2")
        self.assertTrue(concession_names(chosen.concession))
        self.assertIsNone(scale_warning(chosen))

    def test_information_block_names_the_format(self):
        self.assertIn("Formát: A1", metadata_text(SITE, 50000, "A1"))
        self.assertIn("Formát: A3", metadata_text(SITE, 50000))


class ScaleBarTests(unittest.TestCase):
    @staticmethod
    def label_width(text):
        return len(text) * 2.3  # about 12 pt digits

    def test_unchanged_when_the_labels_already_fit(self):
        for scale, frame in ((50000, 270), (25000, 270), (100000, 270)):
            self.assertEqual(
                scale_bar_spec(scale, frame),
                scale_bar_spec(scale, frame, self.label_width),
            )

    def test_narrow_frame_gets_longer_segments(self):
        """1:75 000 in a 173 mm frame printed 500 m segments with touching labels."""
        self.assertEqual(scale_bar_spec(75000, 173), (500.0, 4))
        segment, count = scale_bar_spec(75000, 173, self.label_width)
        self.assertTrue(scale_bar_labels_fit(segment, count, 75000, self.label_width))
        self.assertGreater(segment, 500.0)

    def test_labels_always_end_up_apart(self):
        for scale in (1000, 5000, 20000, 75000, 150000, 200000):
            for frame in (60, 120, 173, 300):
                segment, count = scale_bar_spec(scale, frame, self.label_width)
                self.assertTrue(
                    scale_bar_labels_fit(segment, count, scale, self.label_width)
                )
                self.assertGreaterEqual(count, 2)


class AtlasGridTests(unittest.TestCase):
    def test_tiles_cover_the_bounds_with_overlap(self):
        bounds = (0.0, 0.0, 10000.0, 7000.0)
        tiles = atlas_tiles(bounds, 3000.0, 2500.0, 0.1)
        self.assertEqual({tile.number for tile in tiles}, set(range(1, len(tiles) + 1)))
        self.assertLessEqual(min(tile.bounds[0] for tile in tiles), 0.0)
        self.assertLessEqual(min(tile.bounds[1] for tile in tiles), 0.0)
        self.assertGreaterEqual(max(tile.bounds[2] for tile in tiles), 10000.0)
        self.assertGreaterEqual(max(tile.bounds[3] for tile in tiles), 7000.0)
        first, second = tiles[0], tiles[1]
        self.assertAlmostEqual(first.bounds[2] - second.bounds[0], 300.0)

    def test_numbering_runs_north_to_south_west_to_east(self):
        tiles = atlas_tiles((0.0, 0.0, 5000.0, 5000.0), 3000.0, 3000.0, 0.0)
        self.assertEqual(len(tiles), 4)
        self.assertGreater(tiles[0].bounds[3], tiles[2].bounds[3])  # row 0 north
        self.assertLess(tiles[0].bounds[0], tiles[1].bounds[0])  # west first

    def test_tiles_without_territory_are_dropped(self):
        tiles = atlas_tiles(
            (0.0, 0.0, 5000.0, 5000.0),
            3000.0,
            3000.0,
            0.0,
            keep=lambda bounds: bounds[0] < 2500.0,
        )
        self.assertEqual([tile.number for tile in tiles], [1, 2])
        self.assertTrue(all(tile.column == 0 for tile in tiles))

    def test_tile_fits_its_frame_at_the_target_scale(self):
        width, height = tile_ground_size(270.0, 281.0, 10000, 0.04)
        self.assertLess(width * 1.04 * 1000 / 270.0, 10000)
        self.assertLess(height * 1.04 * 1000 / 281.0, 10000)

    def test_names(self):
        self.assertEqual(tile_filename("VZFU/C_UM_4", 3), "VZFU/C_UM_4_list_03")


class AtlasEngineTests(unittest.TestCase):
    def render(self, layout_section):
        calls, project = [], FakeProject()
        engine, exporter, reporter = make_engine(calls, project)
        engine.settings = replace(engine.settings, layout_section=layout_section)
        sheet = Sheet("B_UM-2", "Geológia", overrides={}, engine=engine)
        sheet.add(FakeLayer("theme", "Geologické jednotky"))
        sheet.render("B_UM_2")
        return calls, exporter, reporter

    def test_single_sheet_without_atlas(self):
        calls, _, _ = self.render({"scale": {"series": 5000}})
        self.assertEqual(calls.count("export"), 1)

    def test_atlas_exports_overview_and_tiles_at_target_scale(self):
        calls, exporter, reporter = self.render(
            {"page": {"atlas": True}, "scale": {"series": 5000}}
        )
        exports = calls.count("export")
        self.assertGreater(exports, 2)
        self.assertTrue(str(exporter.paths.pdf).endswith("_list_%02d.pdf" % (exports - 1)))

    def test_atlas_is_not_used_when_the_target_fits(self):
        calls, _, _ = self.render({"page": {"atlas": True}})
        self.assertEqual(calls.count("export"), 1)


if __name__ == "__main__":
    unittest.main()
