"""QGIS-independent geometry and configuration tests for the layout engine."""

import sys
from pathlib import Path
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from layout_engine.config import parse_layout_config
from layout_engine.engine import create_candidates, select_candidate
from layout_engine.exceptions import LayoutConfigurationError, LayoutValidationError
from layout_engine.models import LayoutConfig, Orientation, Template
from layout_engine.report import build_layout_report, write_layout_report
from layout_engine.validation import count_overlaps, validate_candidate


class LayoutEngineTests(unittest.TestCase):
    def test_horizontal_territory_selects_wide_template(self):
        config = parse_layout_config()
        candidates = create_candidates(
            (0, 0, 34000, 2000), 68000000, 25000, config
        )
        selected = select_candidate(candidates)
        self.assertEqual(selected.template, Template.HORIZONTAL)
        self.assertEqual(selected.orientation, Orientation.LANDSCAPE)

    def test_vertical_territory_can_select_portrait_page(self):
        config = parse_layout_config()
        candidates = create_candidates(
            (0, 0, 3000, 18000), 54000000, 25000, config
        )
        selected = select_candidate(candidates)
        self.assertEqual(selected.template, Template.VERTICAL)
        self.assertEqual(selected.orientation, Orientation.PORTRAIT)

    def test_candidate_extent_contains_entire_requested_bounds(self):
        candidates = create_candidates(
            (-1250, 450, 2750, 7450), 18000000, 10000, LayoutConfig()
        )
        for candidate in candidates:
            self.assertEqual(validate_candidate(candidate, (-1250, 450, 2750, 7450)), [])
            self.assertLessEqual(candidate.extent[0], -1250)
            self.assertLessEqual(candidate.extent[1], 450)
            self.assertGreaterEqual(candidate.extent[2], 2750)
            self.assertGreaterEqual(candidate.extent[3], 7450)

    def test_extent_padding_and_preferred_scale_are_respected(self):
        config = parse_layout_config(
            {
                "map": {"extent_padding": 0.1},
                "scale": {"preferred_is_minimum": True},
            }
        )
        candidates = create_candidates((0, 0, 1000, 1000), 1000000, 50000, config)
        self.assertTrue(candidates)
        self.assertTrue(all(candidate.scale >= 50000 for candidate in candidates))
        self.assertTrue(all(candidate.extent_fill_ratio < 1 for candidate in candidates))

    def test_scale_is_maximized_when_preferred_is_not_a_minimum(self):
        candidates = create_candidates(
            (0, 0, 1000, 1000), 1000000, 50000, LayoutConfig()
        )
        self.assertLess(select_candidate(candidates).scale, 50000)

    def test_legend_columns_and_available_width_are_checked(self):
        config = parse_layout_config({"legend": {"max_columns": 2}})
        candidates = create_candidates(
            (0, 0, 10000, 5000),
            50000000,
            10000,
            config,
            legend_sizes={1: (250, 20), 2: (110, 30)},
        )
        self.assertTrue(candidates)
        self.assertTrue(all(candidate.legend_columns == 2 for candidate in candidates))

    def test_candidate_selection_is_deterministic(self):
        candidates = create_candidates(
            (0, 0, 12000, 6000), 72000000, 15000, LayoutConfig()
        )
        expected = select_candidate(candidates)
        for _ in range(5):
            self.assertEqual(select_candidate(candidates), expected)

    def test_no_candidate_is_a_validation_error(self):
        with self.assertRaises(LayoutValidationError):
            select_candidate([])

    def test_legacy_is_used_only_after_adaptive_candidates_fail(self):
        config = LayoutConfig(
            allowed_templates=(Template.VERTICAL,),
            fallback_template=Template.LEGACY,
            allowed_scales=(100000,),
        )
        candidates = create_candidates(
            (0, 0, 20000, 20000), 400000000, 1000, config
        )
        self.assertTrue(candidates)
        self.assertTrue(
            all(candidate.template == Template.LEGACY for candidate in candidates)
        )
        self.assertEqual(select_candidate(candidates).template, Template.LEGACY)
        self.assertIn(
            "adaptive candidates failed validation",
            select_candidate(candidates).rejection_reasons,
        )

    def test_invalid_configuration_values_are_rejected(self):
        for config in (
            {"page": {"margin_mm": -1}},
            {"page": {"orientation": "diagonal"}},
            {"map": {"extent_padding": 1.0}},
            {"legend": {"minimum_font_size": 5.3}},
            {"scale": {"allowed": [0, 25000]}},
        ):
            with self.subTest(config=config):
                with self.assertRaises(LayoutConfigurationError):
                    parse_layout_config(config)

    def test_layout_report_is_written_as_utf8_json(self):
        candidate = select_candidate(
            create_candidates(
                (0, 0, 10000, 5000), 50000000, 10000, LayoutConfig()
            )
        )
        report = build_layout_report(
            candidate, "B_UM-3a", "passed", "success", "success"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sheet.layout.json"
            write_layout_report(path, report)
            content = path.read_text(encoding="utf-8")
        self.assertIn('"validation": "passed"', content)
        self.assertIn('"territory_clipped": false', content)
        self.assertIn('"invalid_overlaps": null', content)
        self.assertIn('"overlap_validation": "not_comprehensive"', content)

    def test_overlap_count_is_reported_only_when_measured(self):
        candidate = select_candidate(
            create_candidates(
                (0, 0, 10000, 5000), 50000000, 10000, LayoutConfig()
            )
        )
        report = build_layout_report(
            candidate, "B_UM-3a", "passed", "success", "success"
        )
        self.assertIsNone(report["invalid_overlaps"])
        self.assertEqual(report["overlap_validation"], "not_comprehensive")

        measured = build_layout_report(
            candidate, "B_UM-3a", "passed", "success", "success", invalid_overlaps=0
        )
        self.assertEqual(measured["invalid_overlaps"], 0)
        self.assertEqual(measured["overlap_validation"], "complete")

    def test_overlap_counter_reports_intersecting_pairs(self):
        from layout_engine.models import Rect

        self.assertEqual(
            count_overlaps(
                [Rect(0, 0, 10, 10), Rect(5, 5, 10, 10), Rect(20, 20, 2, 2)]
            ),
            1,
        )


if __name__ == "__main__":
    unittest.main()
