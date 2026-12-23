"""QGIS-independent tests of the cartographic layout optimization.

Measured panel text, occupancy-driven decoration placement, dynamic scale
bar, candidate diagnostics, retries, overlap validation and export rollback.
"""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from layout_engine.candidates import plan_candidates, rank_candidates  # noqa: E402
from layout_engine.context import BuiltLayout  # noqa: E402
from layout_engine.exceptions import (  # noqa: E402
    LayoutExportError,
    LayoutValidationError,
)
from layout_engine.export.manager import ExportManager, publish_all  # noqa: E402
from layout_engine.export.paths import resolve_output_paths  # noqa: E402
from layout_engine.geometry.occupancy import OccupancyGrid  # noqa: E402
from layout_engine.geometry.placement import (  # noqa: E402
    BOTTOM_LEFT,
    BOTTOM_RIGHT,
    MIDDLE_LEFT,
    TOP_LEFT,
    TOP_RIGHT,
    inset_request,
    map_decorations,
    north_arrow_request,
    overview_panel,
    place_decorations,
    scale_bar_request,
)
from layout_engine.geometry.scale import scale_bar_spec  # noqa: E402
from layout_engine.models import (  # noqa: E402
    CheckStatus,
    ContentMeasurement,
    LayoutConfig,
    Orientation,
    Rect,
    Template,
)
from layout_engine.templates import (  # noqa: E402
    HeaderText,
    PanelInput,
    PanelText,
    template_geometry,
)
from layout_engine.templates.horizontal import PANEL_HEIGHT  # noqa: E402
from layout_engine.templates.side_panel import (  # noqa: E402
    HEADER_HEIGHT,
    INFO_HEIGHT,
)
from layout_engine.text_fit import EstimatedTextMetrics, fit_text  # noqa: E402
from layout_engine.validation.overlap import (  # noqa: E402
    check_content_protection,
    check_layout_overlaps,
)
from test_layout_pipeline import (  # noqa: E402
    FakeProject,
    FakeRenderer,
    make_engine,
    sheet_with_layers,
)

METRICS = EstimatedTextMetrics()
HEADER = HeaderText(
    "Projekt pozemkových úprav\nv obvode PPÚ k. ú. Test",
    "Miestny územný systém ekologickej stability",
    None,
    "Účelová mapa B_UM-2",
    "Geologické pomery",
)
PANEL = PanelInput(
    PanelText(HEADER, "Katastrálne územie: Test\nMierka: 1 : 200 000", "ZBGIS"),
    METRICS,
)
SAMORIN = (-564901.2, -1298720.6, -558011.2, -1290635.5)


def grid(frame, occupied):
    """1 mm grid over ``frame`` with the given rectangles occupied."""
    columns, rows = int(frame.width), int(frame.height)
    cells = [
        any(
            box.x <= frame.x + c < box.right and box.y <= frame.y + r < box.bottom
            for box in occupied
        )
        for r in range(rows)
        for c in range(columns)
    ]
    return OccupancyGrid(frame, columns, rows, cells)


class TextFitTests(unittest.TestCase):
    def test_wraps_by_measured_width_and_keeps_breaks(self):
        text = fit_text("aaaa bbbb cccc\ndd", 8, 5.2, METRICS)
        self.assertEqual(text, "aaaa\nbbbb\ncccc\ndd")
        self.assertEqual(fit_text("x" * 30, 10, 5.2, METRICS), "x" * 30)


class MeasuredPanelTests(unittest.TestCase):
    def test_boxes_shrink_to_measured_text(self):
        fixed = template_geometry(Template.CLASSIC, LayoutConfig(), 90)
        measured = template_geometry(Template.CLASSIC, LayoutConfig(), 90, 50, PANEL)
        self.assertEqual(fixed.header_rect.height, HEADER_HEIGHT)
        self.assertEqual(fixed.info_rect.height, INFO_HEIGHT)
        self.assertLess(measured.header_rect.height, HEADER_HEIGHT)
        self.assertLess(measured.info_rect.height, INFO_HEIGHT)
        self.assertGreater(measured.legend_rect.height, fixed.legend_rect.height)
        self.assertEqual(measured.map_rect, fixed.map_rect)

    def test_horizontal_band_follows_content_up_to_historical_height(self):
        config = LayoutConfig()
        short = template_geometry(Template.HORIZONTAL, config, 100, 30, PANEL)
        tall = template_geometry(Template.HORIZONTAL, config, 100, 500, PANEL)
        self.assertLess(short.panel_rect.height, PANEL_HEIGHT)
        self.assertEqual(tall.panel_rect.height, PANEL_HEIGHT)
        self.assertGreater(short.map_rect.height, tall.map_rect.height)


class CandidatePlanTests(unittest.TestCase):
    def test_intermediate_scale_enlarges_the_territory(self):
        plan = plan_candidates(SAMORIN, 2.0e7, 10000, LayoutConfig(), {1: (97, 140)})
        best = rank_candidates(plan.candidates)[0]
        self.assertEqual(best.scale, 30000)

    def test_rejections_explain_the_reason(self):
        plan = plan_candidates(SAMORIN, 2.0e7, 10000, LayoutConfig(), {1: (300, 50)})
        reasons = [item.describe() for item in plan.rejected]
        self.assertTrue(any("300.0 mm wide exceeds" in text for text in reasons))
        self.assertTrue(
            all(
                text.startswith(("classic", "horizontal", "vertical", "legacy"))
                for text in reasons
            )
        )

    def test_notes_are_measured_at_the_candidate_legend_width(self):
        panel = PanelInput(
            PanelText(HEADER, "info", "", notes=("word " * 200,)), METRICS
        )
        plan = plan_candidates(
            SAMORIN, 2.0e7, 10000, LayoutConfig(), {1: (60, 40)}, panel
        )
        in_panel = [item for item in plan.candidates if not item.notes_on_map]
        self.assertTrue(in_panel)
        for candidate in in_panel:
            self.assertGreater(candidate.notes_height_mm, 10)
        # Notes moved to the map (a concession) reserve no legend height.
        for candidate in plan.candidates:
            if candidate.notes_on_map:
                self.assertEqual(candidate.notes_height_mm, 0.0)

    def test_fallback_reports_its_real_orientation(self):
        config = LayoutConfig(
            allowed_templates=(Template.CLASSIC,), fallback_template=Template.VERTICAL
        )
        plan = plan_candidates(SAMORIN, 2.0e7, 10000, config, {1: (80, 200)})
        self.assertTrue(plan.candidates)
        for candidate in plan.candidates:
            self.assertEqual(candidate.template, Template.VERTICAL)
            self.assertEqual(candidate.orientation, Orientation.PORTRAIT)
            self.assertIn("adaptive candidates failed", candidate.rejection_reasons[0])


class PlacementTests(unittest.TestCase):
    FRAME = Rect(8, 8, 280, 281)

    def requests(self):
        return [
            inset_request(self.FRAME),
            scale_bar_request(70, 18),
            north_arrow_request(),
        ]

    def test_without_occupancy_the_historical_positions_are_kept(self):
        placed = place_decorations(self.FRAME, self.requests())
        fixed = map_decorations(self.FRAME)
        self.assertEqual(placed["north_arrow"].rect, fixed.north_arrow)
        self.assertEqual(placed["inset_map"].rect, fixed.inset)
        self.assertEqual(placed["scale_bar"].anchor, BOTTOM_LEFT)

    def test_decorations_leave_content(self):
        content = grid(self.FRAME, [Rect(8, 200, 120, 89), Rect(8, 8, 40, 40)])
        placed = place_decorations(self.FRAME, self.requests(), content)
        self.assertEqual(placed["scale_bar"].anchor, BOTTOM_RIGHT)
        # top-right is taken by the inset: next free preference
        self.assertEqual(placed["north_arrow"].anchor, MIDDLE_LEFT)
        self.assertEqual(placed["inset_map"].anchor, TOP_RIGHT)
        self.assertGreater(placed["scale_bar"].default_share, 0.5)
        for item in placed.values():
            self.assertEqual(item.occupied_share, 0.0)
        rects = [item.rect for item in placed.values()]
        self.assertFalse(
            any(a.overlaps(b) for i, a in enumerate(rects) for b in rects[i + 1 :])
        )

    def test_fully_covered_map_keeps_conventional_positions(self):
        content = grid(self.FRAME, [self.FRAME])
        placed = place_decorations(self.FRAME, self.requests(), content)
        self.assertEqual(placed["north_arrow"].anchor, TOP_LEFT)
        self.assertFalse(placed["north_arrow"].free_position_available)
        protection = check_content_protection(placed.values())
        self.assertEqual(protection.status, CheckStatus.PASSED)
        self.assertIn("least possible", protection.details[0])

    def test_spare_panel_space_keeps_overview_content_clear(self):
        occupied = grid(self.FRAME, [self.FRAME])
        placed = place_decorations(self.FRAME, self.requests(), occupied)
        space = Rect(302, 151, 92, 81)
        moved = overview_panel(placed, space, 2.0)
        for item in moved.values():
            self.assertEqual(item.container, "panel")
            self.assertTrue(space.contains(item.rect))
            self.assertGreater(item.default_share, 0)
            self.assertEqual(item.occupied_share, 0)
            for other in moved.values():
                if other.name != item.name:
                    self.assertFalse(item.rect.overlaps(other.rect))
        self.assertEqual(moved["inset_map"].rect.height, 30)
        self.assertFalse(check_content_protection(moved.values()).details)
        for small in (Rect(302, 151, 70, 90), Rect(302, 151, 95, 55)):
            self.assertEqual(overview_panel(placed, small, 2.0), placed)
        free = place_decorations(self.FRAME, self.requests())
        self.assertEqual(overview_panel(free, space, 2.0), free)

    def test_grid_shares_and_dilation(self):
        content = grid(Rect(0, 0, 10, 10), [Rect(0, 0, 5, 5)])
        self.assertEqual(content.occupied_share(Rect(0, 0, 5, 5)), 1.0)
        self.assertEqual(content.occupied_share(Rect(5, 5, 5, 5)), 0.0)
        self.assertEqual(content.occupied_ratio, 0.25)
        self.assertEqual(content.dilated(1).occupied_share(Rect(5, 5, 1, 1)), 1.0)

    def test_scale_bar_follows_scale_and_frame(self):
        self.assertEqual(scale_bar_spec(50000, 303), (1000.0, 4))
        self.assertEqual(scale_bar_spec(30000, 270), (500.0, 4))
        self.assertEqual(scale_bar_spec(50000, 150), (500.0, 4))


class OverlapValidationTests(unittest.TestCase):
    def test_siblings_and_containers_are_checked(self):
        containers = {"panel": Rect(0, 0, 100, 100), "page": Rect(0, 0, 400, 300)}
        good = [
            ("header", Rect(2, 2, 96, 40), "panel"),
            ("legend", Rect(2, 45, 96, 40), "panel"),
        ]
        check, count = check_layout_overlaps(good, containers)
        self.assertEqual((check.status, count), (CheckStatus.PASSED, 0))
        bad = good + [("information", Rect(2, 80, 96, 30), "panel")]
        check, count = check_layout_overlaps(bad, containers)
        self.assertEqual(count, 2)
        self.assertIn("legend overlaps information", check.details)
        self.assertIn("information extends outside the panel", check.details)

    def test_covering_content_with_a_free_alternative_fails(self):
        frame = Rect(0, 0, 200, 200)
        placed = place_decorations(
            frame, [north_arrow_request()], grid(frame, [Rect(0, 0, 30, 30)])
        )
        self.assertEqual(
            check_content_protection(placed.values()).status, CheckStatus.PASSED
        )
        forced = placed["north_arrow"].__class__(
            "north_arrow", Rect(4, 4, 14, 18), TOP_LEFT, 1.0, 1.0, True
        )
        self.assertTrue(check_content_protection([forced]).failed)


class RetryTests(unittest.TestCase):
    def test_next_candidate_is_rendered_when_the_best_fails_validation(self):
        class FlakyRenderer(FakeRenderer):
            builds = 0

            def measure(self, session, context):
                self._step("measure")
                return ContentMeasurement({1: (60.0, 80.0), 2: (90.0, 45.0)}, 0, 8)

            def build(self, session, context, candidate, measurement):
                FlakyRenderer.builds += 1
                if FlakyRenderer.builds == 1:
                    self._step("build")
                    raise LayoutValidationError("text does not fit")
                return super().build(session, context, candidate, measurement)

        calls, project = [], FakeProject()
        engine, _, reporter = make_engine(calls, project, FlakyRenderer(calls))
        with self.assertLogs("layout_engine.engine", "WARNING"):
            sheet_with_layers(engine, project).render("x")
        self.assertEqual(calls.count("build"), 2)
        self.assertEqual(calls.count("export"), 1)
        attempts = reporter.validation.diagnostics["failed_render_attempts"]
        self.assertIn("text does not fit", attempts[0])


class ExportTransactionTests(unittest.TestCase):
    def test_failed_publish_restores_previous_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            pdf, png = root / "a.pdf", root / "a.png"
            pdf.write_bytes(b"old pdf")
            png.write_bytes(b"old png")
            (root / "a.tmp.pdf").write_bytes(b"new pdf")
            with self.assertRaises(LayoutExportError):
                publish_all(((root / "a.tmp.pdf", pdf), (root / "missing", png)))
            self.assertEqual(pdf.read_bytes(), b"old pdf")
            self.assertEqual(png.read_bytes(), b"old png")
            self.assertEqual(sorted(p.name for p in root.iterdir()), ["a.pdf", "a.png"])

    def test_stale_temporary_file_cannot_pass_verification(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = resolve_output_paths(directory, "sheet")
            paths.temporary_pdf.parent.mkdir(parents=True, exist_ok=True)
            paths.temporary_pdf.write_bytes(b"%PDF-1.7 stale from a crashed run")
            silent = ExportManager(lambda *a: (True, "ok"), lambda *a: (True, "ok"))
            with self.assertRaisesRegex(LayoutExportError, "invalid file"):
                silent.export(object(), paths, (420.0, 297.0), 300, 110)
            self.assertFalse(paths.pdf.exists())


class ValidatorElementTests(unittest.TestCase):
    def test_recorded_elements_make_overlap_validation_complete(self):
        from layout_engine.validation import LayoutValidator
        from layout_engine.validation.completeness import REQUIRED_ELEMENTS

        plan = plan_candidates(SAMORIN, 2.0e7, 10000, LayoutConfig(), {1: (60, 80)})
        candidate = rank_candidates(plan.candidates)[0]
        built = BuiltLayout(None, (420, 297), components=list(REQUIRED_ELEMENTS))
        built.place("map", candidate.map_rect, "page")
        built.place("panel", candidate.panel_rect, "page")
        built.place("header", candidate.header_rect, "panel")
        result = LayoutValidator().validate(built, candidate, SAMORIN)
        self.assertEqual(result.invalid_overlaps, 0)
        self.assertEqual(result.check("layout_overlap").status, CheckStatus.PASSED)


if __name__ == "__main__":
    unittest.main()
