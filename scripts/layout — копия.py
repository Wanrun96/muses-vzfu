# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Common A3 layout template for all MÚSES and VZFU maps
from common import *
from qgis.PyQt.QtGui import QColor, QFont
from qgis.PyQt.QtCore import QPointF, QSizeF, Qt

KU_KOD = KU["kod"]  # filled from katastre layer at runtime if available
PAGE_W, PAGE_H = 420, 297
MAP_X, MAP_Y, MAP_W, MAP_H = 10, 10, 285, 277
RIGHT_X = 300
RIGHT_W = 110
OVR = {}  # VZFU override: {"code":..,"title":..,"part":..,"fname":..}
VZFU_HEAD = "Všeobecné zásady funkčného usporiadania územia"
PART_A = "Časť A – Prieskumy a rozbory"
PART_C = "Časť C – Návrh"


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


import textwrap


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
    def __init__(self, code, title, kind="Účelová mapa", scale=25000, extent=None):
        self.code, self.title, self.kind, self.scale = code, title, kind, scale
        self.layers = []  # top first
        self.legend_layers = []
        self.extra_legend = []
        self.notes = []
        self.extent = extent
        self.inset = None
        self.head, self.part = "Miestny územný systém ekologickej stability", None
        if OVR:
            self.code = OVR.get("code", code)
            self.title = OVR.get("title", title)
            self.kind = OVR.get("kind", "Účelová mapa")
            self.head = VZFU_HEAD
            self.part = OVR.get("part", PART_A)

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
        fname = OVR.get("fname", fname) if OVR else fname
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
