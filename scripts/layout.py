# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Common A3 layout template for all MÚSES and VZFU maps
import logging
import os
import struct
import textwrap
from contextvars import ContextVar
from pathlib import Path

from common import CRS, GPKG, KU, OUT, QGIS, ZBGIS_GPKG, cfg, fnum
from qgis.core import (
    Qgis,
    QgsCategorizedSymbolRenderer,
    QgsColorRampShader,
    QgsFeature,
    QgsFeatureRequest,
    QgsFillSymbol,
    QgsGeometry,
    QgsHueSaturationFilter,
    QgsInvertedPolygonRenderer,
    QgsLayerTree,
    QgsLayoutExporter,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemPicture,
    QgsLayoutItemScaleBar,
    QgsLayoutItemShape,
    QgsLayoutMeasurement,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsLayoutUtils,
    QgsLegendRenderer,
    QgsLegendStyle,
    QgsLineSymbol,
    QgsMapLayerLegendUtils,
    QgsMarkerSymbol,
    QgsMarkerLineSymbolLayer,
    QgsPalLayerSettings,
    QgsPalettedRasterRenderer,
    QgsPrintLayout,
    QgsProject,
    QgsRasterLayer,
    QgsRasterShader,
    QgsRectangle,
    QgsRendererCategory,
    QgsSingleSymbolRenderer,
    QgsSingleBandPseudoColorRenderer,
    QgsTextBufferSettings,
    QgsTextFormat,
    QgsUnitTypes,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtGui import QColor, QFont
from qgis.PyQt.QtCore import Qt
from layout_engine.config import parse_layout_config
from layout_engine.engine import create_candidates, select_candidate
from layout_engine.exceptions import LayoutExportError, LayoutValidationError
from layout_engine.models import Template
from layout_engine.report import build_layout_report, write_layout_report
from layout_engine.validation import validate_candidate

KU_KOD = KU["kod"]  # filled from katastre layer at runtime if available
PAGE_W, PAGE_H = 420, 297
MAP_X, MAP_Y, MAP_W, MAP_H = 10, 10, 285, 277
RIGHT_X = 300
RIGHT_W = 110
VZFU_HEAD = "Všeobecné zásady funkčného usporiadania územia"
PART_A = "Časť A – Prieskumy a rozbory"
PART_C = "Časť C – Návrh"
_PENDING_SHEET_OVERRIDES = ContextVar("layout_sheet_overrides", default=None)
_LOGGER = logging.getLogger(__name__)


def queue_sheet_overrides(overrides):
    """Apply per-sheet metadata to the next ``Sheet`` in this execution context."""
    _PENDING_SHEET_OVERRIDES.set(dict(overrides))


def clear_sheet_overrides():
    """Clear pending metadata after an interrupted sheet setup."""
    _PENDING_SHEET_OVERRIDES.set(None)


def _take_sheet_overrides():
    overrides = _PENDING_SHEET_OVERRIDES.get()
    _PENDING_SHEET_OVERRIDES.set(None)
    return overrides or {}


def col(c, a=255):
    color = QColor(c)
    color.setAlpha(a)
    return color


def fill_sym(fill, outline="#00000000", width=0.1, alpha=255, style="solid"):
    symbol = QgsFillSymbol.createSimple(
        {
            "color": "0,0,0,0",
            "outline_color": "0,0,0,0",
            "outline_width": str(width),
            "style": style,
        }
    )

    symbol.symbolLayer(0).setFillColor(col(fill, alpha))
    symbol.symbolLayer(0).setStrokeColor(QColor(outline))

    if style != "solid":
        brush_styles = {
            "b_diagonal": Qt.BrushStyle.BDiagPattern,
            "f_diagonal": Qt.BrushStyle.FDiagPattern,
            "cross": Qt.BrushStyle.CrossPattern,
            "dense6": Qt.BrushStyle.Dense6Pattern,
            "dense7": Qt.BrushStyle.Dense7Pattern,
            "horizontal": Qt.BrushStyle.HorPattern,
            "diagonal_x": Qt.BrushStyle.DiagCrossPattern,
        }
        symbol.symbolLayer(0).setBrushStyle(brush_styles[style])

    return symbol


def line_sym(color, width=0.4, dash=None, alpha=255):
    symbol = QgsLineSymbol.createSimple(
        {"line_color": "0,0,0", "line_width": str(width)}
    )
    symbol.symbolLayer(0).setColor(col(color, alpha))
    if dash:
        symbol.symbolLayer(0).setPenStyle(
            {
                "dash": Qt.PenStyle.DashLine,
                "dot": Qt.PenStyle.DotLine,
                "dashdot": Qt.PenStyle.DashDotLine,
            }[dash]
        )
    return symbol


def marker_sym(color, size=2, shape="circle", outline="#000000"):
    return QgsMarkerSymbol.createSimple(
        {
            "name": shape,
            "color": QColor(color).name(),
            "outline_color": outline,
            "size": str(size),
        }
    )


def single(layer, sym):
    layer.setRenderer(QgsSingleSymbolRenderer(sym))
    return layer


def wrap(t, n=58):
    return "~".join(textwrap.wrap(t, n)) if t else t


def categorized(layer, field, cats):
    """cats: list of (value, label, symbol)"""
    categories = [
        QgsRendererCategory(value, symbol, wrap(name)) for value, name, symbol in cats
    ]
    layer.setRenderer(QgsCategorizedSymbolRenderer(field, categories))
    return layer


def label(
    layer,
    expr,
    size=7,
    color="#000000",
    buffer=True,
    placement=None,
    bold=False,
    italic=False,
    font="Arial",
):
    settings = QgsPalLayerSettings()
    settings.fieldName = expr
    settings.isExpression = True
    text_format = QgsTextFormat()
    font_settings = QFont(font)
    font_settings.setBold(bold)
    font_settings.setItalic(italic)
    text_format.setFont(font_settings)
    text_format.setSize(size)
    text_format.setColor(QColor(color))
    if buffer:
        buffer_settings = QgsTextBufferSettings()
        buffer_settings.setEnabled(True)
        buffer_settings.setSize(0.8)
        buffer_settings.setColor(QColor("white"))
        text_format.setBuffer(buffer_settings)
    settings.setFormat(text_format)
    if placement is not None:
        settings.placement = placement
    layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    layer.setLabelsEnabled(True)
    return layer


def vlayer(name, alias=None, subset=None):
    layer = QgsVectorLayer(GPKG + "|layername=" + name, alias or name, "ogr")
    if not layer.isValid():
        layer = QgsVectorLayer(ZBGIS_GPKG + "|layername=" + name, alias or name, "ogr")
    if subset:
        layer.setSubsetString(subset)
    # Copy into memory to avoid opening too many GeoPackage connections.
    if layer.isValid():
        memory_layer = layer.materialize(QgsFeatureRequest())
        memory_layer.setName(alias or name)
        return memory_layer
    return layer


def wms(url, layers, name, fmt="image/png", crs="EPSG:5514", opacity=1.0):
    uri = "crs=%s&format=%s&layers=%s&styles=&url=%s&dpiMode=7" % (
        crs,
        fmt,
        layers,
        url,
    )
    layer = QgsRasterLayer(uri, name, "wms")
    if layer.isValid():
        layer.renderer().setOpacity(opacity)
    return layer


def obvod_layers():
    o = vlayer("obvod", "Hranica obvodu PPÚ")
    s = QgsFillSymbol.createSimple(
        {"color": "0,0,0,0", "outline_color": "#e00000", "outline_width": "0.8"}
    )
    o.setRenderer(QgsSingleSymbolRenderer(s))
    v = vlayer("vylucene", "x")
    v.setName(
        "Územie vylúčené z obvodu PPÚ (intravilán a enklávy, %s ha)"
        % fnum(sum(f.geometry().area() for f in v.getFeatures()) / 1e4)
    )
    single(v, fill_sym("#ffffff", "#e00000", 0.3))
    label(
        v,
        "if($area > 200000, '%s', '')" % KU["obec"].replace("'", "''"),
        8,
        "#555555",
        True,
        bold=True,
    )
    c = vlayer("obvod_cast", "x")
    c.setName(
        "Samostatná časť obvodu PPÚ (%s ha)"
        % fnum(sum(f.geometry().area() for f in c.getFeatures()) / 1e4, 2)
    )
    s = QgsFillSymbol.createSimple(
        {"color": "0,0,0,0", "outline_color": "#e00000", "outline_width": "0.8"}
    )
    c.setRenderer(QgsSingleSymbolRenderer(s))
    label(c, "'časť obvodu PPÚ'", 6.5, "#b00000", True, italic=True)
    return [c, o, v] if c.featureCount() else [o, v]


class Sheet:
    def __init__(
        self,
        code,
        title,
        kind="Účelová mapa",
        scale=25000,
        extent=None,
        overrides=None,
    ):
        self.code, self.title, self.kind, self.scale = code, title, kind, scale
        self.layers = []  # top first
        self.legend_layers = []
        self.extra_legend = []
        self.notes = []
        self.extent = extent
        self.inset = None
        self.head, self.part = "Miestny územný systém ekologickej stability", None
        options = dict(overrides) if overrides is not None else _take_sheet_overrides()
        self.output_filename = options.get("fname")
        if options:
            self.code = options.get("code", code)
            self.title = options.get("title", title)
            self.kind = options.get("kind", kind)
            self.head = VZFU_HEAD
            self.part = options.get("part", PART_A)

    def add(self, layer, legend=True):
        if (
            legend
            and layer is not None
            and layer.name().startswith("Samostatná časť obvodu")
        ):
            legend = False
        if layer is None or not layer.isValid():
            print("  !! invalid layer", layer.name() if layer else None)
            return layer
        QgsProject.instance().addMapLayer(layer, False)
        self.layers.append(layer)
        if legend:
            self.legend_layers.append(layer)
        return layer

    def render(self, fname):
        project = QgsProject.instance()
        owned_layer_ids = {
            layer.id()
            for layer in self.layers
            if layer is not None and layer.isValid()
        }
        if self.inset:
            owned_layer_ids.update(
                layer.id()
                for layer in self.inset["layers"]
                if layer is not None and layer.isValid()
            )
        try:
            if not self.layers or any(
                layer is None or not layer.isValid() for layer in self.layers
            ):
                raise LayoutValidationError(
                    "the sheet has no valid thematic layers to render"
                )
            config = parse_layout_config(cfg("layout", {}))
            boundary = vlayer("obvod")
            if not boundary.isValid() or boundary.featureCount() == 0:
                raise LayoutValidationError(
                    "the study-area boundary layer 'obvod' is unavailable or empty"
                )
            boundary_features = list(boundary.getFeatures())
            territory_area = sum(
                feature.geometry().area()
                for feature in boundary_features
                if not feature.geometry().isEmpty()
            )
            boundary_extent = boundary.extent()
            if boundary_extent is None or boundary_extent.isEmpty():
                raise LayoutValidationError("the requested map extent is empty")
            if self.extent is None:
                requested_bounds = (
                    boundary_extent.xMinimum(),
                    boundary_extent.yMinimum(),
                    boundary_extent.xMaximum(),
                    boundary_extent.yMaximum(),
                )
            else:
                requested_bounds = (
                    min(self.extent.xMinimum(), boundary_extent.xMinimum()),
                    min(self.extent.yMinimum(), boundary_extent.yMinimum()),
                    max(self.extent.xMaximum(), boundary_extent.xMaximum()),
                    max(self.extent.yMaximum(), boundary_extent.yMaximum()),
                )
            bounds = (
                requested_bounds[0],
                requested_bounds[1],
                requested_bounds[2],
                requested_bounds[3],
            )
            if territory_area <= 0:
                raise LayoutValidationError(
                    "the study-area boundary has no measurable polygon area"
                )

            layout = QgsPrintLayout(project)
            layout.initializeDefaults()
            layout.pageCollection().page(0).setPageSize(
                QgsLayoutSize(PAGE_W, PAGE_H, QgsUnitTypes.LayoutMillimeters)
            )
            map_item = QgsLayoutItemMap(layout)
            map_item.setLayers(self.layers)
            map_item.setCrs(CRS)
            layout.addLayoutItem(map_item)

            legend = QgsLayoutItemLegend(layout)
            legend.setTitle("Legenda")
            legend.setLinkedMap(map_item)
            if hasattr(Qgis, "LegendSyncMode"):
                legend.setSyncMode(Qgis.LegendSyncMode.Manual)
            else:
                legend.setAutoUpdateModel(False)
            root = QgsLayerTree()
            for layer in self.legend_layers:
                root.addLayer(layer)
            legend.model().setRootGroup(root)
            for layer in self.legend_layers:
                node = root.findLayer(layer.id())
                if node is None:
                    continue
                if layer.name() != wrap(layer.name()):
                    node.setName(wrap(layer.name()))
                if isinstance(layer, QgsRasterLayer):
                    nodes = legend.model().layerLegendNodes(node)
                    keep = []
                    for index, legend_node in enumerate(nodes):
                        text_value = str(
                            legend_node.data(Qt.ItemDataRole.DisplayRole) or ""
                        )
                        if (
                            text_value.startswith("Band")
                            or text_value in ("RGB",)
                            or text_value.startswith(("Red", "Green", "Blue"))
                            or text_value.strip() == ""
                        ):
                            continue
                        keep.append(index)
                    QgsMapLayerLegendUtils.setLegendNodeOrder(node, keep)
                    for index in keep:
                        text_value = str(
                            nodes[index].data(Qt.ItemDataRole.DisplayRole) or ""
                        )
                        if text_value != wrap(text_value):
                            QgsMapLayerLegendUtils.setLegendNodeUserLabel(
                                node, index, wrap(text_value)
                            )
                    legend.model().refreshLayerLegend(node)

            legend_font_size = max(
                config.legend_font_size, config.min_legend_font_size
            )

            def style_legend(label_size):
                for style in (
                    QgsLegendStyle.Title,
                    QgsLegendStyle.Group,
                    QgsLegendStyle.Subgroup,
                    QgsLegendStyle.SymbolLabel,
                ):
                    text_format = QgsTextFormat()
                    font = QFont("Arial")
                    font.setBold(style in (QgsLegendStyle.Title, QgsLegendStyle.Subgroup))
                    text_format.setFont(font)
                    text_format.setSize(
                        {
                            QgsLegendStyle.Title: 10,
                            QgsLegendStyle.Group: 8,
                            QgsLegendStyle.Subgroup: 8,
                            QgsLegendStyle.SymbolLabel: label_size,
                        }[style]
                    )
                    legend.rstyle(style).setTextFormat(text_format)
                legend.setSymbolWidth(7)
                legend.setSymbolHeight(3.6)

            legend.setWrapString("~")
            legend.setEqualColumnWidth(False)
            legend.setResizeToContents(True)
            legend.setMaximumSymbolSize(10)
            style_legend(legend_font_size)
            layout.addLayoutItem(legend)
            context = QgsLayoutUtils.createRenderContextForLayout(layout, None)
            note_line_count = sum(
                max(1, (len(str(note)) + 49) // 50) for note in self.notes
            )
            notes_height = 3.4 * note_line_count + 2 if self.notes else 0
            legend_sizes = {}
            for columns in range(1, config.max_legend_columns + 1):
                legend.setColumnCount(columns)
                minimum_size = (
                    QgsLegendRenderer(legend.model(), legend.legendSettings())
                    .minimumSize(context)
                )
                legend_sizes[columns] = (
                    minimum_size.width(),
                    minimum_size.height() + notes_height + (2 if self.notes else 0),
                )

            candidates = create_candidates(
                bounds,
                territory_area,
                int(self.scale),
                config,
                legend_sizes=legend_sizes,
            )
            candidate = select_candidate(candidates)
            validation_issues = validate_candidate(candidate, bounds)
            if validation_issues:
                raise LayoutValidationError(
                    "candidate failed geometric validation: %s"
                    % "; ".join(validation_issues)
                )

            self.scale = candidate.scale
            page_width, page_height = (
                candidate.page_width_mm,
                candidate.page_height_mm,
            )
            layout.pageCollection().page(0).setPageSize(
                QgsLayoutSize(
                    page_width, page_height, QgsUnitTypes.LayoutMillimeters
                )
            )
            map_rect = candidate.map_rect
            map_item.attemptMove(QgsLayoutPoint(map_rect.x, map_rect.y))
            map_item.attemptResize(
                QgsLayoutSize(map_rect.width, map_rect.height)
            )
            map_item.setExtent(QgsRectangle(*candidate.extent))
            map_item.setScale(candidate.scale)
            map_item.setFrameEnabled(True)
            map_item.setFrameStrokeWidth(QgsLayoutMeasurement(0.4))
            map_item.setBackgroundColor(QColor("#ffffff"))

            rendered_extent = map_item.extent()
            extent_tolerance = max(
                rendered_extent.width(), rendered_extent.height()
            ) * 1e-7
            if (
                rendered_extent.xMinimum() > bounds[0] + extent_tolerance
                or rendered_extent.yMinimum() > bounds[1] + extent_tolerance
                or rendered_extent.xMaximum() < bounds[2] - extent_tolerance
                or rendered_extent.yMaximum() < bounds[3] - extent_tolerance
            ):
                raise LayoutValidationError(
                    "QGIS adjusted the map extent and clipped the requested territory"
                )
            if abs(map_item.scale() - candidate.scale) > max(
                1.0, candidate.scale * 0.0001
            ):
                raise LayoutValidationError(
                    "QGIS rendered scale differs from the selected scale"
                )

            def rect(x, y, width, height, fill="#ffffff", stroke="#000000", sw=0.3):
                item = QgsLayoutItemShape(layout)
                item.setShapeType(QgsLayoutItemShape.Rectangle)
                item.attemptMove(QgsLayoutPoint(x, y))
                item.attemptResize(QgsLayoutSize(width, height))
                item.setSymbol(
                    QgsFillSymbol.createSimple(
                        {
                            "color": QColor(fill).name(),
                            "outline_color": stroke,
                            "outline_width": str(sw),
                        }
                    )
                )
                layout.addLayoutItem(item)
                return item

            def text(
                value,
                x,
                y,
                width,
                height,
                size=9,
                bold=False,
                align=Qt.AlignmentFlag.AlignLeft,
                italic=False,
            ):
                item = QgsLayoutItemLabel(layout)
                item.setText(value)
                text_format = QgsTextFormat()
                font = QFont("Arial")
                font.setBold(bold)
                font.setItalic(italic)
                text_format.setFont(font)
                text_format.setSize(size)
                item.setTextFormat(text_format)
                item.setHAlign(align)
                item.setVAlign(Qt.AlignmentFlag.AlignTop)
                item.attemptMove(QgsLayoutPoint(x, y))
                item.attemptResize(QgsLayoutSize(width, height))
                max_chars = max(8, int(width * 5.2 / size))
                wrapped_lines = []
                for line in value.splitlines():
                    wrapped_lines.extend(
                        textwrap.wrap(
                            line,
                            width=max_chars,
                            break_long_words=True,
                            break_on_hyphens=False,
                        )
                        or [""]
                    )
                item.setText("\n".join(wrapped_lines))
                layout.addLayoutItem(item)
                required_size = item.sizeForText()
                if (
                    required_size.width() > width + 1.0
                    or required_size.height() > height + 1.0
                ):
                    raise LayoutValidationError(
                        "text does not fit its allocated layout box: %s"
                        % value[:80]
                    )
                return item

            page_frame = QgsLayoutItemShape(layout)
            page_frame.setShapeType(QgsLayoutItemShape.Rectangle)
            page_frame.attemptMove(QgsLayoutPoint(5, 5))
            page_frame.attemptResize(
                QgsLayoutSize(page_width - 10, page_height - 10)
            )
            page_frame.setSymbol(
                QgsFillSymbol.createSimple(
                    {
                        "color": "0,0,0,0",
                        "outline_color": "#000000",
                        "outline_width": "0.6",
                        "style": "no",
                    }
                )
            )
            layout.addLayoutItem(page_frame)
            panel = candidate.panel_rect
            rect(panel.x, panel.y, panel.width, panel.height)
            header = candidate.header_rect
            info_rect = candidate.info_rect
            rect(header.x, header.y, header.width, header.height)
            rect(info_rect.x, info_rect.y, info_rect.width, info_rect.height)

            if candidate.template == Template.HORIZONTAL:
                project_title = (
                    "Projekt pozemkových úprav\nv obvode PPÚ k. ú. %s" % KU["nazov"]
                )
                text(
                    project_title,
                    header.x + 2,
                    header.y + 2,
                    header.width - 4,
                    14,
                    8.5,
                    True,
                    Qt.AlignmentFlag.AlignHCenter,
                )
                header_y = header.y + 17
                text(
                    self.head,
                    header.x + 2,
                    header_y,
                    header.width - 4,
                    12,
                    7,
                    False,
                    Qt.AlignmentFlag.AlignHCenter,
                )
                if self.part:
                    text(
                        self.part,
                        header.x + 2,
                        header_y + 12,
                        header.width - 4,
                        8,
                        7,
                        False,
                        Qt.AlignmentFlag.AlignHCenter,
                        italic=True,
                    )
                    header_y += 20
                text(
                    "%s %s" % (self.kind, self.code),
                    header.x + 2,
                    header_y,
                    header.width - 4,
                    10,
                    8.5,
                    True,
                    Qt.AlignmentFlag.AlignHCenter,
                )
                text(
                    self.title,
                    header.x + 2,
                    header_y + 10,
                    header.width - 4,
                    max(8, header.bottom - header_y - 12),
                    8.5 if len(self.title) < 70 else 7,
                    True,
                    Qt.AlignmentFlag.AlignHCenter,
                )
            else:
                text(
                    "Projekt pozemkových úprav\nv obvode PPÚ k. ú. %s" % KU["nazov"],
                    header.x + 2,
                    header.y + 2,
                    header.width - 4,
                    12,
                    9,
                    True,
                    Qt.AlignmentFlag.AlignHCenter,
                )
                if self.part:
                    text(
                        self.head,
                        header.x + 2,
                        header.y + 14,
                        header.width - 4,
                        8,
                        7.5,
                        False,
                        Qt.AlignmentFlag.AlignHCenter,
                    )
                    text(
                        self.part,
                        header.x + 2,
                        header.y + 22,
                        header.width - 4,
                        7,
                        7,
                        False,
                        Qt.AlignmentFlag.AlignHCenter,
                        italic=True,
                    )
                    code_y = header.y + 30
                else:
                    text(
                        self.head,
                        header.x + 2,
                        header.y + 16,
                        header.width - 4,
                        8,
                        8,
                        False,
                        Qt.AlignmentFlag.AlignHCenter,
                    )
                    code_y = header.y + 25
                text(
                    "%s %s" % (self.kind, self.code),
                    header.x + 2,
                    code_y,
                    header.width - 4,
                    9,
                    10,
                    True,
                    Qt.AlignmentFlag.AlignHCenter,
                )
                text(
                    self.title,
                    header.x + 2,
                    code_y + 9,
                    header.width - 4,
                    max(8, header.bottom - code_y - 11),
                    9.5 if len(self.title) < 90 else 8,
                    True,
                    Qt.AlignmentFlag.AlignHCenter,
                )

            legend.setColumnCount(candidate.legend_columns)
            legend_rect = candidate.legend_rect
            legend.attemptMove(QgsLayoutPoint(legend_rect.x, legend_rect.y))
            legend.adjustBoxSize()
            actual_legend_size = legend.sizeWithUnits()
            legend_height = max(
                actual_legend_size.height(),
                QgsLegendRenderer(legend.model(), legend.legendSettings())
                .minimumSize(context)
                .height(),
            )
            notes_top = legend_rect.y + legend_height + 2
            if (
                actual_legend_size.width() > legend_rect.width + 0.5
                or notes_top + notes_height > legend_rect.bottom + 0.5
            ):
                raise LayoutValidationError(
                    "rendered legend or notes overflow the selected panel"
                )
            if self.notes:
                text(
                    "Poznámky:\n" + "\n".join(self.notes),
                    legend_rect.x,
                    notes_top,
                    legend_rect.width,
                    max(3.4, legend_rect.bottom - notes_top),
                    7,
                    False,
                    italic=True,
                )

            map_rect = candidate.map_rect
            north_arrow = QgsLayoutItemPicture(layout)
            north_arrow.setPicturePath(
                os.path.join(
                    QGIS, "apps", "qgis", "svg", "arrows", "NorthArrow_02.svg"
                )
            )
            north_arrow.attemptMove(QgsLayoutPoint(map_rect.x + 4, map_rect.y + 4))
            north_arrow.attemptResize(QgsLayoutSize(14, 18))
            north_arrow.setLinkedMap(map_item)
            north_arrow.setNorthMode(QgsLayoutItemPicture.GridNorth)
            layout.addLayoutItem(north_arrow)

            scale_y = map_rect.bottom - 20
            rect(map_rect.x + 3, scale_y - 1, 80, 18, "#ffffff", "#ffffff", 0)
            scale_bar = QgsLayoutItemScaleBar(layout)
            scale_bar.setStyle("Single Box")
            scale_bar.setLinkedMap(map_item)
            scale_bar.setUnits(QgsUnitTypes.DistanceMeters)
            scale_bar.setUnitLabel("m")
            segment_size = {
                1000: 25,
                2000: 50,
                5000: 100,
                10000: 250,
                15000: 250,
                20000: 500,
                25000: 500,
                50000: 1000,
                75000: 1000,
                100000: 2000,
                150000: 3000,
                200000: 5000,
            }.get(candidate.scale, 500)
            scale_bar.setUnitsPerSegment(segment_size)
            scale_bar.setNumberOfSegments(4)
            scale_bar.setNumberOfSegmentsLeft(0)
            scale_bar.setHeight(2)
            scale_bar.attemptMove(QgsLayoutPoint(map_rect.x + 5, scale_y + 4))
            layout.addLayoutItem(scale_bar)
            text(
                "M 1 : %s" % format(candidate.scale, ",").replace(",", " "),
                map_rect.x + 5,
                scale_y - 1,
                60,
                5,
                9,
                True,
            )

            info = (
                "Katastrálne územie: %s (%s)\nObec: %s%s\nOkres: %s\nKraj: %s\n"
                "Súradnicový systém: S-JTSK (EPSG:5514), Křovák\n"
                "Výškový systém: Bpv\nMierka: 1 : %s\nFormát: A3\n"
                "Dátum: %s\nVypracoval: %s"
                % (
                    KU["nazov"],
                    KU_KOD,
                    KU["obec"],
                    " (%s)" % KU["kod_obce"] if KU.get("kod_obce") else "",
                    KU["okres"],
                    KU["kraj"],
                    format(candidate.scale, ",").replace(",", " "),
                    cfg("datum", ""),
                    cfg("autor", ""),
                )
            )
            source = getattr(self, "source", "")
            if candidate.template == Template.HORIZONTAL:
                text(
                    info,
                    info_rect.x + 2,
                    info_rect.y + 2,
                    info_rect.width - 4,
                    info_rect.height - (15 if source else 4),
                    7,
                )
                if source:
                    text(
                        "Zdroj údajov: " + source,
                        info_rect.x + 2,
                        info_rect.bottom - 14,
                        info_rect.width - 4,
                        13,
                        7,
                        False,
                        italic=True,
                    )
            else:
                text(
                    info,
                    info_rect.x + 3,
                    info_rect.y + 3,
                    info_rect.width - 6,
                    44,
                    7.5,
                )
                if source:
                    text(
                        "Zdroj údajov: " + source,
                        info_rect.x + 3,
                        info_rect.bottom - 18,
                        info_rect.width - 6,
                        15,
                        7,
                        False,
                        italic=True,
                    )

            if self.inset:
                inset_width = min(60.0, map_rect.width * 0.3)
                inset_height = min(45.0, map_rect.height * 0.3)
                inset_x = map_rect.right - inset_width - 3
                inset_y = map_rect.y + 3
                inset_map = QgsLayoutItemMap(layout)
                inset_map.attemptMove(QgsLayoutPoint(inset_x, inset_y))
                inset_map.attemptResize(
                    QgsLayoutSize(inset_width, inset_height)
                )
                inset_map.setLayers(self.inset["layers"])
                inset_map.setCrs(CRS)
                inset_map.setExtent(self.inset["extent"])
                inset_map.setFrameEnabled(True)
                inset_map.setBackgroundColor(QColor("#ffffff"))
                layout.addLayoutItem(inset_map)

            final_issues = validate_candidate(candidate, bounds)
            if final_issues:
                raise LayoutValidationError(
                    "final layout failed validation: %s" % "; ".join(final_issues)
                )

            output_name = self.output_filename or fname
            relative_name = Path(output_name)
            if relative_name.is_absolute() or ".." in relative_name.parts:
                raise LayoutExportError("output name must stay inside the map directory")
            pdf_path = Path(OUT) / relative_name.with_suffix(".pdf")
            png_path = Path(OUT) / "nahlad" / relative_name.with_suffix(".png")
            report_path = Path(OUT) / relative_name.with_suffix(".layout.json")
            pdf_path.parent.mkdir(parents=True, exist_ok=True)
            png_path.parent.mkdir(parents=True, exist_ok=True)
            temporary_pdf = pdf_path.with_name(
                pdf_path.stem + ".tmp" + pdf_path.suffix
            )
            temporary_png = png_path.with_name(
                png_path.stem + ".tmp" + png_path.suffix
            )
            exports_valid = False
            try:
                pdf_settings = QgsLayoutExporter.PdfExportSettings()
                pdf_settings.dpi = config.pdf_dpi
                pdf_settings.rasterizeWholeImage = False
                pdf_result = QgsLayoutExporter(layout).exportToPdf(
                    str(temporary_pdf), pdf_settings
                )
                if pdf_result != QgsLayoutExporter.Success:
                    raise LayoutExportError(
                        "PDF export failed for %s (status %s)"
                        % (pdf_path, pdf_result)
                    )
                if not temporary_pdf.is_file() or temporary_pdf.stat().st_size == 0:
                    raise LayoutExportError(
                        "PDF export produced an invalid file: %s" % pdf_path
                    )
                with temporary_pdf.open("rb") as pdf_file:
                    pdf_header = pdf_file.read(5)
                if pdf_header != b"%PDF-":
                    raise LayoutExportError(
                        "PDF export produced an invalid file: %s" % pdf_path
                    )

                image_settings = QgsLayoutExporter.ImageExportSettings()
                image_settings.dpi = config.png_dpi
                image_result = QgsLayoutExporter(layout).exportToImage(
                    str(temporary_png), image_settings
                )
                if image_result != QgsLayoutExporter.Success:
                    raise LayoutExportError(
                        "PNG export failed for %s (status %s)"
                        % (png_path, image_result)
                    )
                with temporary_png.open("rb") as image_file:
                    png_header = image_file.read(24)
                if (
                    len(png_header) != 24
                    or png_header[:8] != b"\x89PNG\r\n\x1a\n"
                    or temporary_png.stat().st_size == 0
                ):
                    raise LayoutExportError(
                        "PNG export produced an invalid file: %s" % png_path
                    )
                image_width, image_height = struct.unpack(">II", png_header[16:24])
                expected_width = round(page_width * config.png_dpi / 25.4)
                expected_height = round(page_height * config.png_dpi / 25.4)
                if (
                    abs(image_width - expected_width) > expected_width * 0.02
                    or abs(image_height - expected_height) > expected_height * 0.02
                ):
                    raise LayoutExportError(
                        "PNG dimensions do not match the selected A3 page: %s x %s"
                        % (image_width, image_height)
                    )

                temporary_pdf.replace(pdf_path)
                temporary_png.replace(png_path)
                exports_valid = True
            finally:
                if not exports_valid:
                    if temporary_pdf.exists():
                        temporary_pdf.unlink()
                    if temporary_png.exists():
                        temporary_png.unlink()

            report = build_layout_report(
                candidate,
                self.code,
                "passed",
                "success",
                "success",
                warnings=(
                    (
                        ["legacy fallback selected"]
                        if candidate.template == Template.LEGACY
                        else []
                    )
                    + ["auxiliary element overlap validation is not comprehensive"]
                ),
            )
            report["legend_font_size"] = legend_font_size
            report["territory_size_mm2"] = round(candidate.territory_size_mm2, 2)
            report["export"]["pdf_path"] = str(pdf_path)
            report["export"]["png_path"] = str(png_path)
            write_layout_report(report_path, report)
            _LOGGER.info(
                "Exported %s at 1:%s using %s layout",
                self.code,
                candidate.scale,
                candidate.template.value,
            )
        finally:
            for layer_id in owned_layer_ids:
                if project.mapLayer(layer_id):
                    project.removeMapLayer(layer_id)

    def _render_legacy(self, fname):
        project = QgsProject.instance()
        layout = QgsPrintLayout(project)
        layout.initializeDefaults()
        pages = layout.pageCollection()
        pages.page(0).setPageSize(
            QgsLayoutSize(PAGE_W, PAGE_H, QgsUnitTypes.LayoutMillimeters)
        )

        # frame
        def rect(x, y, width, height, fill="#ffffff", stroke="#000000", sw=0.3):
            r = QgsLayoutItemShape(layout)
            r.setShapeType(QgsLayoutItemShape.Rectangle)
            r.attemptMove(QgsLayoutPoint(x, y))
            r.attemptResize(QgsLayoutSize(width, height))
            r.setSymbol(
                QgsFillSymbol.createSimple(
                    {
                        "color": QColor(fill).name(),
                        "outline_color": stroke,
                        "outline_width": str(sw),
                    }
                )
            )
            layout.addLayoutItem(r)
            return r

        rect(5, 5, PAGE_W - 10, PAGE_H - 10, "#ffffff", "#000000", 0.6)
        map_item = QgsLayoutItemMap(layout)
        map_item.setRect(0, 0, MAP_W, MAP_H)
        map_item.attemptMove(QgsLayoutPoint(MAP_X, MAP_Y))
        map_item.attemptResize(QgsLayoutSize(MAP_W, MAP_H))
        map_item.setLayers(self.layers)
        map_item.setCrs(CRS)
        map_extent = self.extent or vlayer("obvod").extent()
        center_x, center_y = map_extent.center().x(), map_extent.center().y()
        # bigger territory than the frame at the chosen scale -> next standard scale (1 : 25 000 -> 1 : 50 000 ...)
        for candidate_scale in (
            10000,
            15000,
            20000,
            25000,
            50000,
            75000,
            100000,
            150000,
            200000,
        ):
            if candidate_scale < self.scale:
                continue
            if (
                map_extent.width() * 1.04 <= MAP_W / 1000 * candidate_scale
                and map_extent.height() * 1.04 <= MAP_H / 1000 * candidate_scale
            ):
                if candidate_scale != self.scale:
                    print("  scale changed to 1 :", candidate_scale, self.code)
                self.scale = candidate_scale
                break
        width = MAP_W / 1000 * self.scale
        height = MAP_H / 1000 * self.scale
        map_item.setExtent(
            QgsRectangle(
                center_x - width / 2,
                center_y - height / 2,
                center_x + width / 2,
                center_y + height / 2,
            )
        )
        map_item.setScale(self.scale)
        map_item.setFrameEnabled(True)
        map_item.setFrameStrokeWidth(QgsLayoutMeasurement(0.4))
        map_item.setBackgroundColor(QColor("#ffffff"))
        layout.addLayoutItem(map_item)

        # right panel
        def text(
            text_value,
            x,
            y,
            width,
            height,
            size=9,
            bold=False,
            align=Qt.AlignmentFlag.AlignLeft,
            italic=False,
        ):
            label_item = QgsLayoutItemLabel(layout)
            label_item.setText(text_value)
            text_format = QgsTextFormat()
            font = QFont("Arial")
            font.setBold(bold)
            font.setItalic(italic)
            text_format.setFont(font)
            text_format.setSize(size)
            label_item.setTextFormat(text_format)
            label_item.setHAlign(align)
            label_item.setVAlign(Qt.AlignmentFlag.AlignTop)
            label_item.attemptMove(QgsLayoutPoint(x, y))
            label_item.attemptResize(QgsLayoutSize(width, height))
            layout.addLayoutItem(label_item)
            return label_item

        rect(RIGHT_X, 10, RIGHT_W, 52)
        text(
            "Projekt pozemkových úprav\nv obvode PPÚ k. ú. %s" % KU["nazov"],
            RIGHT_X + 2,
            12,
            RIGHT_W - 4,
            12,
            11,
            True,
            Qt.AlignmentFlag.AlignHCenter,
        )
        if self.part:
            text(
                self.head,
                RIGHT_X + 2,
                23.5,
                RIGHT_W - 4,
                5,
                8.5,
                False,
                Qt.AlignmentFlag.AlignHCenter,
            )
            text(
                self.part,
                RIGHT_X + 2,
                27.8,
                RIGHT_W - 4,
                5,
                8,
                False,
                Qt.AlignmentFlag.AlignHCenter,
                italic=True,
            )
        else:
            text(
                self.head,
                RIGHT_X + 2,
                25,
                RIGHT_W - 4,
                6,
                9,
                False,
                Qt.AlignmentFlag.AlignHCenter,
            )
        text(
            "%s %s" % (self.kind, self.code),
            RIGHT_X + 2,
            33,
            RIGHT_W - 4,
            7,
            12,
            True,
            Qt.AlignmentFlag.AlignHCenter,
        )
        text(
            self.title,
            RIGHT_X + 2,
            41,
            RIGHT_W - 4,
            18,
            11 if len(self.title) < 90 else 9.5,
            True,
            Qt.AlignmentFlag.AlignHCenter,
        )
        # legend
        legend = QgsLayoutItemLegend(layout)
        legend.setTitle("Legenda")
        legend.setLinkedMap(map_item)
        if hasattr(Qgis, "LegendSyncMode"):
            legend.setSyncMode(Qgis.LegendSyncMode.Manual)
        else:
            legend.setAutoUpdateModel(False)
        root = QgsLayerTree()
        for layer in self.legend_layers:
            root.addLayer(layer)
        legend.model().setRootGroup(root)
        for layer in self.legend_layers:
            node = root.findLayer(layer.id())
            if node is None:
                continue
            if layer.name() != wrap(layer.name()):
                node.setName(wrap(layer.name()))
            if isinstance(layer, QgsRasterLayer):
                nodes = legend.model().layerLegendNodes(node)
                keep = []
                for i, legend_node in enumerate(nodes):
                    text_value = str(
                        legend_node.data(Qt.ItemDataRole.DisplayRole) or ""
                    )
                    if (
                        text_value.startswith("Band")
                        or text_value in ("RGB",)
                        or text_value.startswith(("Red", "Green", "Blue"))
                        or text_value.strip() == ""
                    ):
                        continue
                    keep.append(i)
                QgsMapLayerLegendUtils.setLegendNodeOrder(node, keep)
                for i in keep:
                    text_value = str(nodes[i].data(Qt.ItemDataRole.DisplayRole) or "")
                    if text_value != wrap(text_value):
                        QgsMapLayerLegendUtils.setLegendNodeUserLabel(
                            node, i, wrap(text_value)
                        )
                legend.model().refreshLayerLegend(node)

        def style_legend(label_size, symbol_height, group_size):
            for style in (
                QgsLegendStyle.Title,
                QgsLegendStyle.Group,
                QgsLegendStyle.Subgroup,
                QgsLegendStyle.SymbolLabel,
            ):
                text_format = QgsTextFormat()
                font = QFont("Arial")
                font.setBold(style in (QgsLegendStyle.Title, QgsLegendStyle.Subgroup))
                text_format.setFont(font)
                text_format.setSize(
                    {
                        QgsLegendStyle.Title: 10,
                        QgsLegendStyle.Group: 8,
                        QgsLegendStyle.Subgroup: group_size,
                        QgsLegendStyle.SymbolLabel: label_size,
                    }[style]
                )
                legend.rstyle(style).setTextFormat(text_format)
            legend.setSymbolWidth(7)
            legend.setSymbolHeight(symbol_height)

        def legend_h():
            context = QgsLayoutUtils.createRenderContextForLayout(layout, None)
            return (
                QgsLegendRenderer(legend.model(), legend.legendSettings())
                .minimumSize(context)
                .height()
            )

        style_legend(7, 3.6, 7.5)
        legend.setWrapString("~")
        legend.setColumnCount(1)
        legend.setEqualColumnWidth(False)
        legend.setResizeToContents(True)
        legend.attemptMove(QgsLayoutPoint(RIGHT_X + 2, 66))
        legend.setMaximumSymbolSize(10)
        layout.addLayoutItem(legend)
        notes_height = 3.4 * len(self.notes) + 2 if self.notes else 0
        legend_height = legend_h()
        if 66 + legend_height + 2 + notes_height > 220:
            style_legend(6.3, 3.0, 7)
            legend_height = legend_h()
        # The legend must stay above the info block (y = 222).
        for label_size, symbol_height, group_size in (
            (5.8, 2.7, 6.5),
            (5.3, 2.4, 6.0),
        ):
            if 66 + legend_height <= 221:
                break
            style_legend(label_size, symbol_height, group_size)
            legend_height = legend_h()
        if 66 + legend_height > 221:
            print("  !! legend overflow", self.code, round(66 + legend_height, 1))
        legend.adjustBoxSize()
        # notes: under the legend, or (if they do not fit) in a box in the lower right corner of the map
        if self.notes:
            y = max(66 + legend_height + 2, 219 - notes_height)
            if y + notes_height <= 221:
                text(
                    "\n".join(self.notes),
                    RIGHT_X + 2,
                    y,
                    RIGHT_W - 4,
                    notes_height + 1,
                    6.5,
                    False,
                    italic=True,
                )
            else:
                box_width, box_height = 104, notes_height + 2
                rect(
                    MAP_X + MAP_W - box_width - 1,
                    MAP_Y + MAP_H - box_height - 1,
                    box_width,
                    box_height,
                    "#ffffff",
                    "#000000",
                    0.2,
                )
                text(
                    "Poznámky:\n" + "\n".join(self.notes),
                    MAP_X + MAP_W - box_width + 1,
                    MAP_Y + MAP_H - box_height - 0.5,
                    box_width - 3,
                    box_height,
                    6.3,
                    False,
                    italic=True,
                )
                print(
                    "  notes moved into map frame", self.code, round(legend_height, 1)
                )
        # north arrow + scale
        north_arrow = QgsLayoutItemPicture(layout)
        north_arrow.setPicturePath(
            os.path.join(QGIS, "apps", "qgis", "svg", "arrows", "NorthArrow_02.svg")
        )
        north_arrow.attemptMove(QgsLayoutPoint(MAP_X + 4, MAP_Y + 4))
        north_arrow.attemptResize(QgsLayoutSize(14, 18))
        north_arrow.setLinkedMap(map_item)
        north_arrow.setNorthMode(QgsLayoutItemPicture.GridNorth)
        layout.addLayoutItem(north_arrow)
        scale_background = rect(
            MAP_X + 3, MAP_Y + MAP_H - 21, 80, 18, "#ffffff", "#ffffff", 0
        )
        scale_bar = QgsLayoutItemScaleBar(layout)
        scale_bar.setStyle("Single Box")
        scale_bar.setLinkedMap(map_item)
        scale_bar.setUnits(QgsUnitTypes.DistanceMeters)
        scale_bar.setUnitLabel("m")
        segment_size = {
            10000: 250,
            25000: 500,
            15000: 250,
            20000: 500,
            75000: 1000,
            100000: 2000,
            50000: 1000,
            150000: 3000,
            200000: 5000,
        }.get(self.scale, 500)
        scale_bar.setUnitsPerSegment(segment_size)
        scale_bar.setNumberOfSegments(4)
        scale_bar.setNumberOfSegmentsLeft(0)
        scale_bar.setHeight(2)
        scale_bar.attemptMove(QgsLayoutPoint(MAP_X + 5, MAP_Y + MAP_H - 14))
        layout.addLayoutItem(scale_bar)
        text(
            "M 1 : %s" % format(self.scale, ",").replace(",", " "),
            MAP_X + 5,
            MAP_Y + MAP_H - 20.5,
            40,
            5,
            9,
            True,
        )
        # info block
        rect(RIGHT_X, 222, RIGHT_W, 65)
        info = (
            "Katastrálne územie: %s (%s)\nObec: %s%s\nOkres: %s\nKraj: %s\n"
            "Súradnicový systém: S-JTSK (EPSG:5514), Křovák\nVýškový systém: Bpv\n"
            "Mierka: 1 : %s\nFormát: A3\nDátum: %s\nVypracoval: %s"
            % (
                KU["nazov"],
                KU_KOD,
                KU["obec"],
                " (%s)" % KU["kod_obce"] if KU.get("kod_obce") else "",
                KU["okres"],
                KU["kraj"],
                format(self.scale, ",").replace(",", " "),
                cfg("datum", ""),
                cfg("autor", ""),
            )
        )
        text(info, RIGHT_X + 3, 225, RIGHT_W - 6, 44, 7.5)
        source = getattr(self, "source", "")
        if source:
            text(
                "Zdroj údajov: " + source,
                RIGHT_X + 3,
                269,
                RIGHT_W - 6,
                17,
                6,
                False,
                italic=True,
            )
        # inset
        if self.inset:
            inset_width, inset_height = 60, 45
            inset_x, inset_y = MAP_X + MAP_W - inset_width - 3, MAP_Y + 3
            inset_map = QgsLayoutItemMap(layout)
            inset_map.attemptMove(QgsLayoutPoint(inset_x, inset_y))
            inset_map.attemptResize(QgsLayoutSize(inset_width, inset_height))
            inset_map.setLayers(self.inset["layers"])
            inset_map.setCrs(CRS)
            inset_map.setExtent(self.inset["extent"])
            inset_map.setFrameEnabled(True)
            inset_map.setBackgroundColor(QColor("#ffffff"))
            layout.addLayoutItem(inset_map)
        exporter = QgsLayoutExporter(layout)
        fname = self.output_filename or fname
        pdf = os.path.join(OUT, fname + ".pdf")
        pdf_settings = QgsLayoutExporter.PdfExportSettings()
        pdf_settings.dpi = 300
        pdf_settings.rasterizeWholeImage = False
        r = exporter.exportToPdf(pdf, pdf_settings)
        image_settings = QgsLayoutExporter.ImageExportSettings()
        image_settings.dpi = 110
        exporter.exportToImage(
            os.path.join(OUT, "nahlad", fname + ".png"), image_settings
        )
        print("exported", fname, r)
        for layer in self.layers:
            if project.mapLayer(layer.id()):
                project.removeMapLayer(layer.id())
        if self.inset:
            for layer in self.inset["layers"]:
                if project.mapLayer(layer.id()):
                    project.removeMapLayer(layer.id())


os.makedirs(os.path.join(OUT, "nahlad"), exist_ok=True)
