"""QGIS integration: facade compatibility and rendering of a real site sheet."""

import json
import tempfile
import unittest
from pathlib import Path

from tests.integration.qgis_support import require_qgis_site

# Names map scripts obtain through ``from layout import *`` / ``import layout``.
HISTORICAL_NAMES = (
    # layout helpers and constants
    "Sheet", "vlayer", "wms", "obvod_layers", "fill_sym", "line_sym",
    "marker_sym", "single", "categorized", "label", "col", "wrap", "KU_KOD",
    "PAGE_W", "PAGE_H", "MAP_X", "MAP_Y", "MAP_W", "MAP_H", "RIGHT_X",
    "RIGHT_W", "VZFU_HEAD", "PART_A", "PART_C", "queue_sheet_overrides",
    "clear_sheet_overrides", "textwrap", "QColor", "QFont", "Qt", "QPointF",
    "QSizeF",
    # re-exported from common / site_cfg
    "cfg", "text", "fnum", "bpv_offset", "ppv_rules", "KU", "ROOT", "RAST",
    "OUT", "TAB", "GPKG", "CRS", "QGIS", "processing", "gpkg_layer",
    # PyQGIS classes used by maps_all.py, maps_vzfu.py, tools/render_ref.py
    "Qgis", "QgsProject", "QgsVectorLayer", "QgsRasterLayer", "QgsFeature",
    "QgsGeometry", "QgsPointXY", "QgsRectangle", "QgsFillSymbol",
    "QgsSingleSymbolRenderer", "QgsCategorizedSymbolRenderer",
    "QgsRendererCategory", "QgsInvertedPolygonRenderer",
    "QgsHueSaturationFilter", "QgsPalettedRasterRenderer",
    "QgsColorRampShader", "QgsRasterShader",
    "QgsSingleBandPseudoColorRenderer", "QgsMapSettings",
    "QgsMapRendererSequentialJob",
)  # fmt: skip


class FacadeCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout = require_qgis_site()

    def test_historical_namespace_is_available(self):
        missing = [name for name in HISTORICAL_NAMES if not hasattr(self.layout, name)]
        self.assertEqual(missing, [])

    def test_site_text_helper_is_not_shadowed(self):
        import site_cfg

        self.assertIs(self.layout.text, site_cfg.text)


class SheetRenderingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout = require_qgis_site()

    def test_slovakia_inset_renders_districts_and_marker_offline(self):
        from qgis.PyQt.QtCore import QSize
        from slovakia_overview import slovakia_inset

        q = self.layout
        inset = slovakia_inset(q.QgsPointXY(-322000, -1164000))
        layers = inset["layers"]
        self.assertEqual([layer.featureCount() for layer in layers], [1, 1, 79])
        self.assertEqual([layer.providerType() for layer in layers], ["memory", "ogr", "ogr"])
        settings = q.QgsMapSettings()
        settings.setDestinationCrs(q.CRS)
        settings.setExtent(inset["extent"])
        settings.setOutputSize(QSize(600, 313))
        settings.setOutputDpi(254)
        settings.setLayers(layers)
        job = q.QgsMapRendererSequentialJob(settings)
        job.start()
        job.waitForFinished()
        self.assertFalse(job.errors())
        image = job.renderedImage()
        colors = [image.pixelColor(x, y).name()
                  for y in range(0, image.height(), 2) for x in range(0, image.width(), 2)]
        self.assertGreater(colors.count("#e2efee"), 10000)  # district interiors
        self.assertGreater(colors.count("#284d60"), 100)  # national boundary
        self.assertGreater(colors.count("#db241c"), 25)  # locator star

    def engine(self, directory):
        import common
        from layout_engine.engine import EngineSettings
        from layout_engine.models import SiteMetadata
        from layout_engine.runtime import create_engine
        from layout_engine.styling.layers import LayerSource

        settings = EngineSettings(
            output_dir=directory,
            layout_section=common.cfg("layout", {}),
            site=SiteMetadata.from_site(common.KU, "01/2027", "test"),
        )
        source = LayerSource(common.GPKG, common.ZBGIS_GPKG)
        return create_engine(settings, source, common.CRS, common.QGIS)

    def sheet(self, engine):
        sheet = self.layout.Sheet("T-1", "Integračný test", overrides={}, engine=engine)
        for layer in self.layout.obvod_layers():
            sheet.add(layer)
        sheet.notes = ["Poznámka integračného testu."]
        sheet.source = "test"
        return sheet

    def test_sheet_is_exported_with_verified_report(self):
        from qgis.core import QgsProject

        with tempfile.TemporaryDirectory() as directory:
            sheet = self.sheet(self.engine(directory))
            owned = [layer.id() for layer in sheet.layers]
            result = sheet.render("TEST/integration_sheet")
            self.assertTrue(result.pdf_path.is_file())
            self.assertTrue(result.png_path.is_file())
            self.assertEqual(
                result.png_path,
                Path(directory, "nahlad", "TEST", "integration_sheet.png"),
            )
            report = json.loads(result.paths.report.read_text(encoding="utf-8"))
        self.assertEqual(report["validation"], "passed")
        self.assertIs(report["territory_clipped"], False)
        self.assertIs(report["legend_overflow"], False)
        self.assertEqual(report["missing_required_elements"], [])
        self.assertEqual(report["invalid_overlaps"], 0)
        self.assertEqual(report["overlap_validation"], "complete")
        for name in (
            "territory_extent",
            "map_scale",
            "legend_fit",
            "text_fit",
            "layout_overlap",
            "content_protection",
        ):
            self.assertEqual(report["checks"][name], "passed", name)
        self.assertTrue(all(QgsProject.instance().mapLayer(i) is None for i in owned))

    def test_single_symbol_displays_the_wrapped_corridor_list(self):
        from layout_engine.components.legend import LegendComponent
        from layout_engine.models import TypographyConfig
        from layout_engine.text import wrap_legend_label
        from qgis.core import (
            QgsLayoutItemMap,
            QgsPrintLayout,
            QgsProject,
            QgsVectorLayer,
        )
        from qgis.PyQt.QtCore import Qt

        title = "Biokoridory " + ", ".join(f"MBk {i}" for i in range(1, 21))
        layer = QgsVectorLayer("Polygon?crs=EPSG:5514", title, "memory")
        layout = QgsPrintLayout(QgsProject.instance())
        layout.initializeDefaults()
        frame = QgsLayoutItemMap(layout)
        layout.addLayoutItem(frame)
        component = LegendComponent(TypographyConfig())
        legend, root = component.create(layout, frame, [layer], 8)
        node, = legend.model().layerLegendNodes(root.findLayer(layer.id()))
        displayed = node.data(Qt.ItemDataRole.DisplayRole)
        self.assertEqual(displayed, wrap_legend_label(title))
        self.assertEqual(displayed.replace("~", " "), title)
        self.assertEqual(layer.name(), title)
        del legend, frame, layout

    def test_long_geological_legend_shares_columns_without_losing_classes(self):
        from layout_engine.components.legend import LegendComponent
        from layout_engine.models import TypographyConfig
        from qgis.core import (
            QgsCategorizedSymbolRenderer,
            QgsFillSymbol,
            QgsLayoutItemMap,
            QgsPrintLayout,
            QgsProject,
            QgsRenderContext,
            QgsRendererCategory,
            QgsVectorLayer,
        )

        layer = QgsVectorLayer("Polygon?crs=EPSG:5514&field=id:integer",
                               "Geologické jednotky", "memory")
        categories = [
            QgsRendererCategory(i, QgsFillSymbol.createSimple({}), f"Jednotka {i}")
            for i in range(41)
        ]
        layer.setRenderer(QgsCategorizedSymbolRenderer("id", categories))
        layout = QgsPrintLayout(QgsProject.instance())
        layout.initializeDefaults()
        frame = QgsLayoutItemMap(layout)
        layout.addLayoutItem(frame)
        component = LegendComponent(TypographyConfig())
        legend, root = component.create(layout, frame, [layer], 7)
        sizes = component.measure(legend, QgsRenderContext(), 2, 0, 0)
        self.assertLess(sizes[2][1], sizes[1][1] * 0.75)
        nodes = legend.model().layerLegendNodes(root.findLayer(layer.id()))
        self.assertEqual(len(nodes), len(categories))
        del legend, frame, layout

    def test_legend_is_drawn_above_panel_boxes(self):
        from qgis.core import QgsLayoutItemLegend, QgsLayoutItemShape

        with tempfile.TemporaryDirectory() as directory:
            engine = self.engine(directory)
            built = {}
            build = engine.renderer.build

            def capture(*args, **kwargs):
                built["layout"] = build(*args, **kwargs)
                return built["layout"]

            engine.renderer.build = capture
            self.sheet(engine).render("stacking")
            items = built["layout"].layout.items()
            legend = next(i for i in items if isinstance(i, QgsLayoutItemLegend))
            box = legend.sceneBoundingRect()
            covering = [
                item
                for item in items
                if isinstance(item, QgsLayoutItemShape)
                and item.zValue() > legend.zValue()
                and item.sceneBoundingRect().intersects(box)
            ]
        self.assertEqual(covering, [])

    def test_scale_bar_and_decorations_fit_their_boxes(self):
        from qgis.core import QgsLayoutItemScaleBar, QgsLayoutItemShape

        with tempfile.TemporaryDirectory() as directory:
            engine = self.engine(directory)
            built = {}
            build = engine.renderer.build

            def capture(*args, **kwargs):
                built["layout"] = build(*args, **kwargs)
                return built["layout"]

            engine.renderer.build = capture
            self.sheet(engine).render("decorations")
            result = built["layout"]
            items = result.layout.items()
            bar = next(i for i in items if isinstance(i, QgsLayoutItemScaleBar))
            bar_box = bar.sceneBoundingRect()
            backgrounds = [
                item.sceneBoundingRect()
                for item in items
                if isinstance(item, QgsLayoutItemShape)
                and item.sceneBoundingRect().intersects(bar_box)
                and item.sceneBoundingRect().width() < 150
            ]
        # The white background holds the whole bar, last distance label included.
        self.assertTrue(any(box.contains(bar_box) for box in backgrounds))
        self.assertEqual(set(result.decorations), {"north_arrow", "scale_bar"})
        self.assertIsNotNone(result.content_share)

    def test_failed_build_releases_layers_and_writes_nothing(self):
        from qgis.core import QgsProject

        with tempfile.TemporaryDirectory() as directory:
            engine = self.engine(directory)

            def failing_build(*args, **kwargs):
                raise RuntimeError("injected failure")

            engine.renderer.build = failing_build
            sheet = self.sheet(engine)
            owned = [layer.id() for layer in sheet.layers]
            with (
                self.assertRaises(RuntimeError),
                self.assertLogs("layout_engine.rendering.resources", "ERROR"),
            ):
                sheet.render("failed_sheet")
            self.assertEqual(list(Path(directory).rglob("*.*")), [])
        self.assertTrue(all(QgsProject.instance().mapLayer(i) is None for i in owned))


if __name__ == "__main__":
    unittest.main()
