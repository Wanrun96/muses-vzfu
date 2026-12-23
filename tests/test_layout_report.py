"""QGIS-independent tests of text rules and result-driven reports."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from layout_engine.context import LayoutContext, SheetContent  # noqa: E402
from layout_engine.engine import create_candidates, select_candidate  # noqa: E402
from layout_engine.export.paths import resolve_output_paths  # noqa: E402
from layout_engine.models import (  # noqa: E402
    CheckResult,
    CheckStatus,
    ExportResult,
    LayoutConfig,
    SheetConfig,
    SiteMetadata,
    Template,
    TypographyConfig,
    ValidationResult,
)
from layout_engine.report import ReportWriter, build_sheet_report  # noqa: E402
from layout_engine.text import (  # noqa: E402
    estimate_notes_height,
    is_raster_band_label,
    metadata_text,
    wrap_legend_label,
    wrap_to_box,
)

SITE = SiteMetadata(
    "Modra", "123", "Modra", "507", "Pezinok", "Bratislavský", "12/2026"
)
BOUNDS = (0, 0, 10000, 5000)


def context(code="B_UM-3a"):
    content = SheetContent(
        identity=SheetConfig(code, "Sklon", "Účelová mapa", "Head", None),
        layers=(),
        legend_layers=(),
        notes=(),
        source="",
        requested_scale=10000,
        requested_bounds=None,
        inset=None,
    )
    return LayoutContext(
        content, LayoutConfig(), SITE, TypographyConfig(), BOUNDS, 5.0e7
    )


def candidate():
    return select_candidate(create_candidates(BOUNDS, 5.0e7, 10000, LayoutConfig()))


def exports(directory):
    return ExportResult(
        resolve_output_paths(directory, "sheet"), "success", "success", 300, 110
    )


def validation(*checks, missing=()):
    return ValidationResult(tuple(checks), missing_required_elements=missing)


class TextRuleTests(unittest.TestCase):
    def test_legend_wrapping_uses_tilde(self):
        self.assertEqual(wrap_legend_label("a " * 40, 20).count("~"), 3)
        self.assertEqual(wrap_legend_label(""), "")
        self.assertIsNone(wrap_legend_label(None))

    def test_legend_wrapping_is_idempotent(self):
        # errors/E10: each render attempt wrapped the already wrapped name again
        label = "Územie vylúčené z obvodu PPÚ (intravilán a enklávy, 0,0 ha)"
        once = wrap_legend_label(label)
        self.assertEqual(wrap_legend_label(once), once)
        self.assertEqual(wrap_legend_label(wrap_legend_label(once)), once)
        self.assertEqual(once.count("~"), 1)

    def test_box_wrapping_keeps_blank_lines(self):
        wrapped = wrap_to_box("first line\n\nsecond", 10, 9)
        self.assertEqual(wrapped.split("\n")[2], "")
        self.assertTrue(all(len(line) <= 8 for line in wrapped.split("\n")))

    def test_notes_height(self):
        self.assertEqual(estimate_notes_height([]), 0)
        self.assertAlmostEqual(estimate_notes_height(["x" * 50, "y" * 51]), 12.2)

    def test_metadata_text(self):
        text = metadata_text(SITE, 25000)
        self.assertIn("Katastrálne územie: Modra (123)", text)
        self.assertIn("Obec: Modra (507)", text)
        self.assertIn("Mierka: 1 : 25 000", text)

    def test_raster_band_labels_are_hidden(self):
        for value in ("Band 1", "RGB", "Red", " "):
            self.assertTrue(is_raster_band_label(value))
        self.assertFalse(is_raster_band_label("0° – 3°"))


class SheetReportTests(unittest.TestCase):
    def test_report_uses_executed_checks(self):
        result = validation(
            CheckResult("territory_extent", CheckStatus.PASSED),
            CheckResult("legend_fit", CheckStatus.PASSED),
            CheckResult("auxiliary_overlap", CheckStatus.NOT_CHECKED, ("skipped",)),
        )
        with tempfile.TemporaryDirectory() as directory:
            report = build_sheet_report(
                context(), candidate(), result, exports(directory)
            )
        self.assertEqual(report["validation"], "passed")
        self.assertIs(report["territory_clipped"], False)
        self.assertIs(report["legend_overflow"], False)
        self.assertEqual(report["warnings"], ["skipped"])
        self.assertEqual(report["checks"]["auxiliary_overlap"], "not_checked")
        self.assertEqual(report["legend_font_size"], 8.0)

    def test_unexecuted_checks_are_null_not_success(self):
        with tempfile.TemporaryDirectory() as directory:
            report = build_sheet_report(
                context(), candidate(), validation(), exports(directory)
            )
        self.assertIsNone(report["territory_clipped"])
        self.assertIsNone(report["legend_overflow"])

    def test_failed_checks_and_missing_elements_are_reported(self):
        result = validation(
            CheckResult("legend_fit", CheckStatus.FAILED, ("overflow",)),
            missing=("north_arrow",),
        )
        with tempfile.TemporaryDirectory() as directory:
            report = build_sheet_report(
                context(), candidate(), result, exports(directory)
            )
        self.assertEqual(report["validation"], "failed")
        self.assertIs(report["legend_overflow"], True)
        self.assertEqual(report["missing_required_elements"], ["north_arrow"])

    def test_legacy_template_adds_warning(self):
        legacy = candidate().__class__(
            **{**candidate().__dict__, "template": Template.LEGACY}
        )
        with tempfile.TemporaryDirectory() as directory:
            report = build_sheet_report(
                context(), legacy, validation(), exports(directory)
            )
        self.assertEqual(report["warnings"], ["legacy fallback selected"])

    def test_writer_stores_json_next_to_pdf(self):
        with tempfile.TemporaryDirectory() as directory:
            result = exports(directory)
            ReportWriter().write(context(), candidate(), validation(), result)
            data = json.loads(result.paths.report.read_text(encoding="utf-8"))
        self.assertEqual(data["map_code"], "B_UM-3a")
        self.assertEqual(data["export"]["pdf_path"], str(result.pdf_path))


if __name__ == "__main__":
    unittest.main()
