"""QGIS-independent tests of the engine pipeline, resources and Sheet, using fakes."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from layout_engine.context import BuiltLayout  # noqa: E402
from layout_engine.engine import EngineSettings, LayoutEngine  # noqa: E402
from layout_engine.exceptions import LayoutValidationError  # noqa: E402
from layout_engine.models import (  # noqa: E402
    ContentMeasurement,
    ExportResult,
    SiteMetadata,
)
from layout_engine.rendering.resources import ProjectResources  # noqa: E402
from layout_engine.sheet import Sheet  # noqa: E402
from layout_engine.validation.completeness import REQUIRED_ELEMENTS  # noqa: E402

SITE = SiteMetadata("Modra", "1", "Modra", None, "Pezinok", "Bratislavský")


class FakeLayer:
    def __init__(self, layer_id, name="layer", valid=True):
        self._id, self._name, self._valid = layer_id, name, valid

    def id(self):
        return self._id

    def name(self):
        return self._name

    def isValid(self):
        return self._valid


class FakeProject:
    def __init__(self):
        self.layers = {}

    def addMapLayer(self, layer, add_to_tree):
        self.layers[layer.id()] = layer

    def mapLayer(self, layer_id):
        return self.layers.get(layer_id)

    def removeMapLayer(self, layer_id):
        del self.layers[layer_id]


class FakeRectangle:
    def __init__(self, xmin, ymin, xmax, ymax):
        self.bounds = (xmin, ymin, xmax, ymax)

    def xMinimum(self):
        return self.bounds[0]

    def yMinimum(self):
        return self.bounds[1]

    def xMaximum(self):
        return self.bounds[2]

    def yMaximum(self):
        return self.bounds[3]

    def isEmpty(self):
        return False


class FakeGeometry:
    def __init__(self, area):
        self._area = area

    def area(self):
        return self._area

    def isEmpty(self):
        return self._area == 0


class FakeFeature:
    def __init__(self, area):
        self._geometry = FakeGeometry(area)

    def geometry(self):
        return self._geometry


class FakeBoundary:
    def __init__(self, area=4.0e7, valid=True):
        self._area, self._valid = area, valid

    def isValid(self):
        return self._valid

    def featureCount(self):
        return 1

    def getFeatures(self):
        return [FakeFeature(self._area)]

    def extent(self):
        return FakeRectangle(0, 0, 8000, 6000)


class FakeRenderer:
    def __init__(self, calls, components=REQUIRED_ELEMENTS, fail_on=None):
        self.calls, self.components, self.fail_on = calls, components, fail_on

    def _step(self, name):
        self.calls.append(name)
        if name == self.fail_on:
            raise RuntimeError("renderer failed in %s" % name)

    def start(self, context):
        self._step("start")
        return "session"

    def measure(self, session, context):
        self._step("measure")
        return ContentMeasurement({1: (60.0, 80.0)}, 0.0, 8.0)

    def build(self, session, context, candidate, measurement):
        self._step("build")
        return BuiltLayout("layout", (420.0, 297.0), components=list(self.components))


class FakeExporter:
    def __init__(self, calls):
        self.calls = calls

    def export(self, layout, paths, page_size, pdf_dpi, png_dpi):
        self.calls.append("export")
        self.paths = paths
        return ExportResult(paths, "success", "success", pdf_dpi, png_dpi)


class FakeReporter:
    def __init__(self, calls):
        self.calls = calls

    def write(self, context, candidate, validation, exports):
        self.calls.append("report")
        self.validation = validation


def make_engine(calls, project, renderer=None, boundary=None):
    exporter, reporter = FakeExporter(calls), FakeReporter(calls)
    engine = LayoutEngine(
        settings=EngineSettings("/out", {}, SITE),
        resources=ProjectResources(project),
        renderer=renderer or FakeRenderer(calls),
        exporter=exporter,
        reporter=reporter,
        boundary_loader=lambda: boundary or FakeBoundary(),
    )
    return engine, exporter, reporter


def sheet_with_layers(engine, project, overrides=None):
    sheet = Sheet("B_UM-2", "Geológia", overrides=overrides or {}, engine=engine)
    sheet.add(FakeLayer("theme", "Geologické jednotky"))
    sheet.add(FakeLayer("part", "Samostatná časť obvodu PPÚ (1 ha)"))
    return sheet


class PipelineTests(unittest.TestCase):
    def test_successful_render_runs_all_steps_in_order(self):
        calls, project = [], FakeProject()
        engine, exporter, reporter = make_engine(calls, project)
        sheet = sheet_with_layers(engine, project)
        result = sheet.render("B_UM_2_geologicke_pomery")
        self.assertEqual(calls, ["start", "measure", "build", "export", "report"])
        self.assertEqual(result.pdf_path, Path("/out/B_UM_2_geologicke_pomery.pdf"))
        self.assertTrue(reporter.validation.passed)
        self.assertIn(sheet.scale, engine_allowed_scales())
        self.assertEqual(project.layers, {})

    def test_shared_layers_survive_cleanup(self):
        calls, project = [], FakeProject()
        engine, _, _ = make_engine(calls, project)
        shared = FakeLayer("shared")
        project.addMapLayer(shared, False)
        sheet_with_layers(engine, project).render("x")
        self.assertEqual(list(project.layers), ["shared"])

    def test_renderer_failure_releases_layers_and_skips_export(self):
        calls, project = [], FakeProject()
        renderer = FakeRenderer(calls, fail_on="build")
        engine, _, _ = make_engine(calls, project, renderer=renderer)
        sheet = sheet_with_layers(engine, project)
        with (
            self.assertRaises(RuntimeError),
            self.assertLogs("layout_engine.rendering.resources", "ERROR"),
        ):
            sheet.render("x")
        self.assertNotIn("export", calls)
        self.assertEqual(project.layers, {})

    def test_missing_component_fails_validation_before_export(self):
        calls, project = [], FakeProject()
        renderer = FakeRenderer(calls, components=("map", "frame"))
        engine, _, _ = make_engine(calls, project, renderer=renderer)
        with self.assertRaisesRegex(LayoutValidationError, "missing legend"):
            with self.assertLogs("layout_engine.rendering.resources", "ERROR"):
                sheet_with_layers(engine, project).render("x")
        self.assertNotIn("export", calls)

    def test_input_errors_are_reported_before_rendering(self):
        calls, project = [], FakeProject()
        engine, _, _ = make_engine(calls, project)
        empty = Sheet("X", "T", overrides={}, engine=engine)
        with self.assertRaisesRegex(LayoutValidationError, "no valid thematic"):
            with self.assertLogs("layout_engine.rendering.resources", "ERROR"):
                empty.render("x")
        engine, _, _ = make_engine(calls, project, boundary=FakeBoundary(valid=False))
        with self.assertRaisesRegex(LayoutValidationError, "'obvod'"):
            with self.assertLogs("layout_engine.rendering.resources", "ERROR"):
                sheet_with_layers(engine, project).render("x")
        self.assertEqual(calls, [])

    def test_override_filename_selects_vzfu_directory(self):
        calls, project = [], FakeProject()
        engine, exporter, _ = make_engine(calls, project)
        sheet = sheet_with_layers(engine, project, {"fname": "VZFU/A_UM_2"})
        sheet.render("ignored")
        self.assertEqual(exporter.paths.pdf, Path("/out/VZFU/A_UM_2.pdf"))


class SheetTests(unittest.TestCase):
    def test_add_registers_valid_layers_and_filters_legend(self):
        project = FakeProject()
        engine, _, _ = make_engine([], project)
        sheet = sheet_with_layers(engine, project)
        with self.assertLogs("layout_engine.sheet", "WARNING"):
            sheet.add(FakeLayer("bad", valid=False))
        sheet.add(FakeLayer("hidden"), legend=False)
        self.assertEqual(
            [layer.id() for layer in sheet.layers], ["theme", "part", "hidden"]
        )
        self.assertEqual([layer.id() for layer in sheet.legend_layers], ["theme"])
        self.assertEqual(set(project.layers), {"theme", "part", "hidden"})

    def test_snapshot_is_immutable_copy(self):
        engine, _, _ = make_engine([], FakeProject())
        sheet = Sheet("C", "T", overrides={}, engine=engine)
        sheet.notes = ["a"]
        sheet.extent = FakeRectangle(1, 2, 3, 4)
        sheet.inset = {"layers": [FakeLayer("i")], "extent": "E"}
        snapshot = sheet.snapshot()
        sheet.notes.append("b")
        self.assertEqual(snapshot.notes, ("a",))
        self.assertEqual(snapshot.requested_bounds, (1, 2, 3, 4))
        self.assertEqual([layer.id() for layer in sheet.owned_layers()], ["i"])


def engine_allowed_scales():
    from layout_engine.models import LayoutConfig

    return LayoutConfig().allowed_scales


if __name__ == "__main__":
    unittest.main()
