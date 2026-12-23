"""QGIS-independent tests of structured validation."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from layout_engine.context import BuiltLayout  # noqa: E402
from layout_engine.engine import create_candidates, select_candidate  # noqa: E402
from layout_engine.models import (  # noqa: E402
    CheckResult,
    CheckStatus,
    LayoutConfig,
    Rect,
)
from layout_engine.validation import LayoutValidator  # noqa: E402
from layout_engine.validation.completeness import (  # noqa: E402
    REQUIRED_ELEMENTS,
    missing_elements,
)
from layout_engine.validation.geometry import (  # noqa: E402
    check_rendered_extent,
    check_rendered_scale,
)
from layout_engine.validation.readability import (  # noqa: E402
    check_legend_fit,
    check_minimum_font,
    text_fits,
)

BOUNDS = (0, 0, 10000, 5000)


def candidate():
    return select_candidate(create_candidates(BOUNDS, 5.0e7, 10000, LayoutConfig()))


class CheckTests(unittest.TestCase):
    def test_rendered_extent_and_scale(self):
        self.assertEqual(
            check_rendered_extent((-1, -1, 10001, 5001), BOUNDS).status,
            CheckStatus.PASSED,
        )
        clipped = check_rendered_extent((10, 0, 10000, 5000), BOUNDS)
        self.assertTrue(clipped.failed)
        self.assertIn("clipped", clipped.details[0])
        self.assertTrue(check_rendered_scale(25100, 25000).failed)

    def test_text_and_legend_fit(self):
        box = Rect(0, 0, 50, 10)
        self.assertTrue(text_fits(51, 11, box))
        self.assertFalse(text_fits(51.5, 5, box))
        legend = Rect(0, 0, 80, 100)
        self.assertFalse(check_legend_fit(70, 60, 10, legend).failed)
        self.assertTrue(check_legend_fit(70, 90, 10, legend).failed)
        self.assertTrue(check_legend_fit(81, 10, 0, legend).failed)
        # no notes in the panel: a legend exactly as tall as the panel fits (errors/E10)
        self.assertFalse(check_legend_fit(70, legend.height, 0, legend).failed)
        self.assertTrue(check_legend_fit(70, legend.height + 1, 0, legend).failed)

    def test_minimum_font(self):
        self.assertFalse(check_minimum_font(8, 7).failed)
        self.assertTrue(check_minimum_font(6.5, 7).failed)

    def test_completeness_tracks_optional_elements(self):
        self.assertEqual(missing_elements(REQUIRED_ELEMENTS, False, False), ())
        self.assertEqual(
            missing_elements(REQUIRED_ELEMENTS, True, True), ("notes", "inset_map")
        )
        self.assertIn("legend", missing_elements(["map"], False, False))


class ValidatorTests(unittest.TestCase):
    def built(self, components, checks=()):
        return BuiltLayout(
            layout=None,
            page_size_mm=(420, 297),
            components=list(components),
            checks=list(checks),
        )

    def test_complete_layout_passes_and_overlap_is_not_checked(self):
        result = LayoutValidator().validate(
            self.built(REQUIRED_ELEMENTS), candidate(), BOUNDS
        )
        self.assertTrue(result.passed)
        self.assertEqual(result.status, "passed")
        self.assertEqual(
            result.check("layout_overlap").status, CheckStatus.NOT_CHECKED
        )
        self.assertIsNone(result.invalid_overlaps)

    def test_build_failures_and_missing_elements_fail_validation(self):
        failed = CheckResult("legend_fit", CheckStatus.FAILED, ("overflow",))
        result = LayoutValidator().validate(
            self.built(["map", "frame"], [failed]), candidate(), BOUNDS
        )
        self.assertFalse(result.passed)
        self.assertIn("legend", result.missing_required_elements)
        names = [check.name for check in result.failures]
        self.assertEqual(names, ["legend_fit", "required_elements"])

    def test_not_checked_is_never_reported_as_passed(self):
        result = LayoutValidator().validate(
            self.built(REQUIRED_ELEMENTS), candidate(), BOUNDS
        )
        self.assertEqual(result.as_dict()["layout_overlap"], "not_checked")


if __name__ == "__main__":
    unittest.main()
