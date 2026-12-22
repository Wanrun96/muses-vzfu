# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Common A3 layout template for all MÚSES and VZFU maps
from common import *
from qgis.PyQt.QtGui import QColor, QFont
from qgis.PyQt.QtCore import QPointF, QSizeF, Qt

KU_KOD = KU["kod"]   # filled from katastre layer at runtime if available
PAGE_W, PAGE_H = 420, 297
MAP_X, MAP_Y, MAP_W, MAP_H = 10, 10, 285, 277
RIGHT_X = 300; RIGHT_W = 110
OVR = {}   # VZFU override: {"code":..,"title":..,"part":..,"fname":..}
VZFU_HEAD = "Všeobecné zásady funkčného usporiadania územia"
PART_A = "Časť A – Prieskumy a rozbory"; PART_C = "Časť C – Návrh"

def col(c, a=255):
    q = QColor(c); q.setAlpha(a); return q

def fill_sym(fill, outline="#00000000", width=0.1, alpha=255, style="solid"):
    s = QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "0,0,0,0", "outline_width": str(width), "style": style})
    s.symbolLayer(0).setFillColor(col(fill, alpha)); s.symbolLayer(0).setStrokeColor(QColor(outline))
    if style != "solid": s.symbolLayer(0).setBrushStyle({"b_diagonal": Qt.BrushStyle.BDiagPattern, "f_diagonal": Qt.BrushStyle.FDiagPattern,
                                                           "cross": Qt.BrushStyle.CrossPattern, "dense6": Qt.BrushStyle.Dense6Pattern,
                                                           "dense7": Qt.BrushStyle.Dense7Pattern, "horizontal": Qt.BrushStyle.HorPattern,
                                                           "diagonal_x": Qt.BrushStyle.DiagCrossPattern}[style])
    return s

def line_sym(color, width=0.4, dash=None, alpha=255):
    s = QgsLineSymbol.createSimple({"line_color": "0,0,0", "line_width": str(width)})
    s.symbolLayer(0).setColor(col(color, alpha))
    if dash:
        s.symbolLayer(0).setPenStyle({"dash": Qt.PenStyle.DashLine, "dot": Qt.PenStyle.DotLine, "dashdot": Qt.PenStyle.DashDotLine}[dash])
    return s

def marker_sym(color, size=2, shape="circle", outline="#000000"):
    return QgsMarkerSymbol.createSimple({"name": shape, "color": QColor(color).name(), "outline_color": outline, "size": str(size)})

def single(layer, sym):
    layer.setRenderer(QgsSingleSymbolRenderer(sym)); return layer

import textwrap
def wrap(t, n=58):
    return "~".join(textwrap.wrap(t, n)) if t else t

def categorized(layer, field, cats):
    """cats: list of (value, label, symbol)"""
    rc = [QgsRendererCategory(v, s, wrap(l)) for v, l, s in cats]
    layer.setRenderer(QgsCategorizedSymbolRenderer(field, rc)); return layer

def label(layer, expr, size=7, color="#000000", buffer=True, placement=None, bold=False, italic=False, font="Arial"):
    s = QgsPalLayerSettings(); s.fieldName = expr; s.isExpression = True
    tf = QgsTextFormat(); f = QFont(font); f.setBold(bold); f.setItalic(italic); tf.setFont(f); tf.setSize(size); tf.setColor(QColor(color))
    if buffer:
        b = QgsTextBufferSettings(); b.setEnabled(True); b.setSize(0.8); b.setColor(QColor("white")); tf.setBuffer(b)
    s.setFormat(tf)
    if placement is not None: s.placement = placement
    layer.setLabeling(QgsVectorLayerSimpleLabeling(s)); layer.setLabelsEnabled(True); return layer

def vlayer(name, alias=None, subset=None):
    l = QgsVectorLayer(GPKG + "|layername=" + name, alias or name, "ogr")
    if not l.isValid():
        l = QgsVectorLayer(ZBGIS_GPKG + "|layername=" + name, alias or name, "ogr")
    if subset: l.setSubsetString(subset)
    if l.isValid():   # copy into memory: avoids "unable to open database file" with many GPKG connections
        m = l.materialize(QgsFeatureRequest()); m.setName(alias or name); return m
    return l

def wms(url, layers, name, fmt="image/png", crs="EPSG:5514", opacity=1.0):
    uri = "crs=%s&format=%s&layers=%s&styles=&url=%s&dpiMode=7" % (crs, fmt, layers, url)
    l = QgsRasterLayer(uri, name, "wms"); l.renderer().setOpacity(opacity) if l.isValid() else None
    return l

def obvod_layers():
    o = vlayer("obvod", "Hranica obvodu PPÚ")
    s = QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#e00000", "outline_width": "0.8"})
    o.setRenderer(QgsSingleSymbolRenderer(s))
    v = vlayer("vylucene", "x")
    v.setName("Územie vylúčené z obvodu PPÚ (intravilán a enklávy, %s ha)" % fnum(sum(f.geometry().area() for f in v.getFeatures()) / 1e4))
    single(v, fill_sym("#ffffff", "#e00000", 0.3))
    label(v, "if($area > 200000, '%s', '')" % KU["obec"].replace("'", "''"), 8, "#555555", True, bold=True)
    c = vlayer("obvod_cast", "x")
    c.setName("Samostatná časť obvodu PPÚ (%s ha)" % fnum(sum(f.geometry().area() for f in c.getFeatures()) / 1e4, 2))
    s = QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#e00000", "outline_width": "0.8"})
    c.setRenderer(QgsSingleSymbolRenderer(s))
    label(c, "'časť obvodu PPÚ'", 6.5, "#b00000", True, italic=True)
    return [c, o, v] if c.featureCount() else [o, v]

class Sheet:
    def __init__(self, code, title, kind="Účelová mapa", scale=25000, extent=None):
        self.code, self.title, self.kind, self.scale = code, title, kind, scale
        self.layers = []    # top first
        self.legend_layers = []
        self.extra_legend = []
        self.legend_picture = None
        self.notes = []
        self.extent = extent
        self.inset = None
        self.head, self.part = "Miestny územný systém ekologickej stability", None
        if OVR:
            self.code = OVR.get("code", code); self.title = OVR.get("title", title); self.kind = OVR.get("kind", "Účelová mapa")
            self.head = VZFU_HEAD; self.part = OVR.get("part", PART_A)

    def add(self, layer, legend=True):
        if legend and layer is not None and layer.name().startswith("Samostatná časť obvodu"): legend = False
        if layer is None or not layer.isValid():
            print("  !! invalid layer", layer.name() if layer else None); return layer
        QgsProject.instance().addMapLayer(layer, False)
        self.layers.append(layer)
        if legend: self.legend_layers.append(layer)
        return layer

    def render(self, fname):
        prj = QgsProject.instance()
        lay = QgsPrintLayout(prj); lay.initializeDefaults()
        pc = lay.pageCollection(); pc.page(0).setPageSize(QgsLayoutSize(PAGE_W, PAGE_H, QgsUnitTypes.LayoutMillimeters))
        # frame
        def rect(x, y, w, h, fill="#ffffff", stroke="#000000", sw=0.3):
            r = QgsLayoutItemShape(lay); r.setShapeType(QgsLayoutItemShape.Rectangle)
            r.attemptMove(QgsLayoutPoint(x, y)); r.attemptResize(QgsLayoutSize(w, h))
            r.setSymbol(QgsFillSymbol.createSimple({"color": QColor(fill).name(), "outline_color": stroke, "outline_width": str(sw)}))
            lay.addLayoutItem(r); return r
        rect(5, 5, PAGE_W - 10, PAGE_H - 10, "#ffffff", "#000000", 0.6)
        m = QgsLayoutItemMap(lay); m.setRect(0, 0, MAP_W, MAP_H)
        m.attemptMove(QgsLayoutPoint(MAP_X, MAP_Y)); m.attemptResize(QgsLayoutSize(MAP_W, MAP_H))
        m.setLayers(self.layers); m.setCrs(CRS)
        ext = self.extent or vlayer("obvod").extent()
        cx, cy = ext.center().x(), ext.center().y()
        # bigger territory than the frame at the chosen scale -> next standard scale (1 : 25 000 -> 1 : 50 000 ...)
        for sc in (10000, 15000, 20000, 25000, 50000, 75000, 100000, 150000, 200000):
            if sc < self.scale: continue
            if ext.width() * 1.04 <= MAP_W / 1000 * sc and ext.height() * 1.04 <= MAP_H / 1000 * sc:
                if sc != self.scale: print("  scale changed to 1 :", sc, self.code)
                self.scale = sc; break
        w = MAP_W / 1000 * self.scale; h = MAP_H / 1000 * self.scale
        m.setExtent(QgsRectangle(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)); m.setScale(self.scale)
        m.setFrameEnabled(True); m.setFrameStrokeWidth(QgsLayoutMeasurement(0.4))
        m.setBackgroundColor(QColor("#ffffff"))
        lay.addLayoutItem(m)
        # right panel
        def text(t, x, y, w, h, size=9, bold=False, align=Qt.AlignmentFlag.AlignLeft, italic=False):
            lb = QgsLayoutItemLabel(lay); lb.setText(t)
            tf = QgsTextFormat(); f = QFont("Arial"); f.setBold(bold); f.setItalic(italic); tf.setFont(f); tf.setSize(size)
            lb.setTextFormat(tf); lb.setHAlign(align); lb.setVAlign(Qt.AlignmentFlag.AlignTop)
            lb.attemptMove(QgsLayoutPoint(x, y)); lb.attemptResize(QgsLayoutSize(w, h)); lay.addLayoutItem(lb); return lb
        rect(RIGHT_X, 10, RIGHT_W, 52)
        text("Projekt pozemkových úprav\nv obvode PPÚ k. ú. %s" % KU["nazov"], RIGHT_X + 2, 12, RIGHT_W - 4, 12, 11, True, Qt.AlignmentFlag.AlignHCenter)
        if self.part:
            text(self.head, RIGHT_X + 2, 23.5, RIGHT_W - 4, 5, 8.5, False, Qt.AlignmentFlag.AlignHCenter)
            text(self.part, RIGHT_X + 2, 27.8, RIGHT_W - 4, 5, 8, False, Qt.AlignmentFlag.AlignHCenter, italic=True)
        else:
            text(self.head, RIGHT_X + 2, 25, RIGHT_W - 4, 6, 9, False, Qt.AlignmentFlag.AlignHCenter)
        text("%s %s" % (self.kind, self.code), RIGHT_X + 2, 33, RIGHT_W - 4, 7, 12, True, Qt.AlignmentFlag.AlignHCenter)
        text(self.title, RIGHT_X + 2, 41, RIGHT_W - 4, 18, 11 if len(self.title) < 90 else 9.5, True, Qt.AlignmentFlag.AlignHCenter)
        # legend
        leg = QgsLayoutItemLegend(lay); leg.setTitle("Legenda"); leg.setLinkedMap(m)
        leg.setSyncMode(Qgis.LegendSyncMode.Manual) if hasattr(Qgis, "LegendSyncMode") else leg.setAutoUpdateModel(False)
        root = QgsLayerTree()
        for l in self.legend_layers:
            root.addLayer(l)
        leg.model().setRootGroup(root)
        for l in self.legend_layers:
            node = root.findLayer(l.id())
            if node is None: continue
            if l.name() != wrap(l.name()): node.setName(wrap(l.name()))
            if isinstance(l, QgsRasterLayer):
                nodes = leg.model().layerLegendNodes(node)
                keep = []
                for i, nd in enumerate(nodes):
                    t = str(nd.data(Qt.ItemDataRole.DisplayRole) or "")
                    if t.startswith("Band") or t in ("RGB",) or t.startswith(("Red", "Green", "Blue")) or t.strip() == "":
                        continue
                    keep.append(i)
                QgsMapLayerLegendUtils.setLegendNodeOrder(node, keep)
                for i in keep:
                    t = str(nodes[i].data(Qt.ItemDataRole.DisplayRole) or "")
                    if t != wrap(t): QgsMapLayerLegendUtils.setLegendNodeUserLabel(node, i, wrap(t))
                leg.model().refreshLayerLegend(node)
        def style_legend(lbl, sym_h, grp):
            for st in (QgsLegendStyle.Title, QgsLegendStyle.Group, QgsLegendStyle.Subgroup, QgsLegendStyle.SymbolLabel):
                tf = QgsTextFormat(); f = QFont("Arial"); f.setBold(st in (QgsLegendStyle.Title, QgsLegendStyle.Subgroup)); tf.setFont(f)
                tf.setSize({QgsLegendStyle.Title: 10, QgsLegendStyle.Group: 8, QgsLegendStyle.Subgroup: grp, QgsLegendStyle.SymbolLabel: lbl}[st])
                leg.rstyle(st).setTextFormat(tf)
            leg.setSymbolWidth(7); leg.setSymbolHeight(sym_h)
        def legend_h():
            ctx = QgsLayoutUtils.createRenderContextForLayout(lay, None)
            return QgsLegendRenderer(leg.model(), leg.legendSettings()).minimumSize(ctx).height()
        style_legend(7, 3.6, 7.5)
        leg.setWrapString("~")
        leg.setColumnCount(1); leg.setEqualColumnWidth(False)
        leg.setResizeToContents(True)
        leg.attemptMove(QgsLayoutPoint(RIGHT_X + 2, 66))
        leg.setMaximumSymbolSize(10)
        lay.addLayoutItem(leg)
        nh = 3.4 * len(self.notes) + 2 if self.notes else 0
        lh = legend_h()
        if 66 + lh + 2 + nh > 220:
            style_legend(6.3, 3.0, 7); lh = legend_h()
        for lbl, sh, gp in ((5.8, 2.7, 6.5), (5.3, 2.4, 6.0)):   # legend itself must stay above the info block (y = 222)
            if 66 + lh <= 221: break
            style_legend(lbl, sh, gp); lh = legend_h()
        if 66 + lh > 221: print("  !! legend overflow", self.code, round(66 + lh, 1))
        leg.adjustBoxSize()
        if self.legend_picture:
            path, ratio = self.legend_picture
            top = 66 + lh + 2
            space = 219 - nh - 2 - top
            width = min(RIGHT_W - 4, space * ratio)
            if width >= 80:
                pic = QgsLayoutItemPicture(lay)
                pic.setPicturePath(path)
                pic.attemptMove(QgsLayoutPoint(RIGHT_X + (RIGHT_W - width) / 2, top + (space - width / ratio) / 2))
                pic.attemptResize(QgsLayoutSize(width, width / ratio))
                lay.addLayoutItem(pic)
            else:
                print("  !! insufficient space for legend picture", self.code)
        # notes: under the legend, or (if they do not fit) in a box in the lower right corner of the map
        if self.notes:
            y = max(66 + lh + 2, 219 - nh)
            if y + nh <= 221:
                text("\n".join(self.notes), RIGHT_X + 2, y, RIGHT_W - 4, nh + 1, 6.5, False, italic=True)
            else:
                bw, bh = 104, nh + 2
                rect(MAP_X + MAP_W - bw - 1, MAP_Y + MAP_H - bh - 1, bw, bh, "#ffffff", "#000000", 0.2)
                text("Poznámky:\n" + "\n".join(self.notes), MAP_X + MAP_W - bw + 1, MAP_Y + MAP_H - bh - 0.5, bw - 3, bh, 6.3, False, italic=True)
                print("  notes moved into map frame", self.code, round(lh, 1))
        # north arrow + scale
        na = QgsLayoutItemPicture(lay)
        na.setPicturePath(os.path.join(QGIS, "apps", "qgis", "svg", "arrows", "NorthArrow_02.svg"))
        na.attemptMove(QgsLayoutPoint(MAP_X + 4, MAP_Y + 4)); na.attemptResize(QgsLayoutSize(14, 18))
        na.setLinkedMap(m); na.setNorthMode(QgsLayoutItemPicture.GridNorth); lay.addLayoutItem(na)
        bg = rect(MAP_X + 3, MAP_Y + MAP_H - 21, 80, 18, "#ffffff", "#ffffff", 0)
        sb = QgsLayoutItemScaleBar(lay); sb.setStyle("Single Box"); sb.setLinkedMap(m)
        sb.setUnits(QgsUnitTypes.DistanceMeters); sb.setUnitLabel("m")
        seg = {10000: 250, 25000: 500, 15000: 250, 20000: 500, 75000: 1000, 100000: 2000, 50000: 1000, 150000: 3000, 200000: 5000}.get(self.scale, 500)
        sb.setUnitsPerSegment(seg); sb.setNumberOfSegments(4); sb.setNumberOfSegmentsLeft(0); sb.setHeight(2)
        sb.attemptMove(QgsLayoutPoint(MAP_X + 5, MAP_Y + MAP_H - 14)); lay.addLayoutItem(sb)
        text("M 1 : %s" % format(self.scale, ",").replace(",", " "), MAP_X + 5, MAP_Y + MAP_H - 20.5, 40, 5, 9, True)
        # info block
        rect(RIGHT_X, 222, RIGHT_W, 65)
        info = ("Katastrálne územie: %s (%s)\nObec: %s%s\nOkres: %s\nKraj: %s\n"
                "Súradnicový systém: S-JTSK (EPSG:5514), Křovák\nVýškový systém: Bpv\n"
                "Mierka: 1 : %s\nFormát: A3\nDátum: %s\nVypracoval: %s" %
                (KU["nazov"], KU_KOD, KU["obec"], " (%s)" % KU["kod_obce"] if KU.get("kod_obce") else "", KU["okres"], KU["kraj"],
                 format(self.scale, ",").replace(",", " "), cfg("datum", ""), cfg("autor", "")))
        text(info, RIGHT_X + 3, 225, RIGHT_W - 6, 44, 7.5)
        src = getattr(self, "source", "")
        if src:
            text("Zdroj údajov: " + src, RIGHT_X + 3, 269, RIGHT_W - 6, 17, 6, False, italic=True)
        # inset
        if self.inset:
            iw, ih = 60, 45
            ix, iy = MAP_X + MAP_W - iw - 3, MAP_Y + 3
            im = QgsLayoutItemMap(lay); im.attemptMove(QgsLayoutPoint(ix, iy)); im.attemptResize(QgsLayoutSize(iw, ih))
            im.setLayers(self.inset["layers"]); im.setCrs(CRS); im.setExtent(self.inset["extent"])
            im.setFrameEnabled(True); im.setBackgroundColor(QColor("#ffffff")); lay.addLayoutItem(im)
        ex = QgsLayoutExporter(lay)
        fname = OVR.get("fname", fname) if OVR else fname
        pdf = os.path.join(OUT, fname + ".pdf")
        s = QgsLayoutExporter.PdfExportSettings(); s.dpi = 300; s.rasterizeWholeImage = False
        r = ex.exportToPdf(pdf, s)
        ps = QgsLayoutExporter.ImageExportSettings(); ps.dpi = 110
        ex.exportToImage(os.path.join(OUT, "nahlad", fname + ".png"), ps)
        print("exported", fname, r)
        for l in self.layers:
            prj.removeMapLayer(l.id()) if prj.mapLayer(l.id()) else None
        if self.inset:
            for l in self.inset["layers"]:
                prj.removeMapLayer(l.id()) if prj.mapLayer(l.id()) else None

os.makedirs(os.path.join(OUT, "nahlad"), exist_ok=True)
