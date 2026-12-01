# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Referenčný obrázok na ručnú digitalizáciu: WMS + obvod + mriežka 250/500 m s popisom súradníc.
#   set KP_SITE=modra & python-qgis tools/render_ref.py hm3 x0 y0 x1 y1 [px] [vrstvy z gpkg ...]
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
from layout import *
from qgis.PyQt.QtGui import QImage, QPainter, QColor
from qgis.PyQt.QtCore import QSize
key = sys.argv[1]; x0, y0, x1, y1 = [float(v) for v in sys.argv[2:6]]; px = int(sys.argv[6]) if len(sys.argv) > 6 else 2400
url = {"hm3": ("https://zbgisws.skgeodesy.sk/hm_III_vm/service.svc/get", "1"),
       "orto": ("https://zbgisws.skgeodesy.sk/zbgis_ortofoto_wms/service.svc/get", "1"),
       "zmsr": ("https://zbgisws.skgeodesy.sk/zmsr_wms/service.svc/get", "1")}[key]
w = wms(url[0], url[1], key)
grid = QgsVectorLayer("LineString?crs=EPSG:5514&field=t:string", "g", "memory")
pts = QgsVectorLayer("Point?crs=EPSG:5514&field=t:string", "p", "memory")
fs, ps = [], []
step = 250 if (x1 - x0) < 3000 else 500
import math
gx = math.ceil(x0 / step) * step
while gx < x1:
    f = QgsFeature(grid.fields()); f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(gx, y0), QgsPointXY(gx, y1)])); fs.append(f)
    p = QgsFeature(pts.fields()); p.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(gx, y1 - (y1 - y0) * 0.01))); p.setAttributes(["%d" % gx]); ps.append(p)
    gx += step
gy = math.ceil(y0 / step) * step
while gy < y1:
    f = QgsFeature(grid.fields()); f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x0, gy), QgsPointXY(x1, gy)])); fs.append(f)
    p = QgsFeature(pts.fields()); p.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x0 + (x1 - x0) * 0.03, gy))); p.setAttributes(["%d" % gy]); ps.append(p)
    gy += step
grid.dataProvider().addFeatures(fs); pts.dataProvider().addFeatures(ps)
single(grid, line_sym("#ff00ff", 0.25))
single(pts, marker_sym("#ff00ff", 0.1)); label(pts, "t", 9, "#c000c0", True, bold=True)
ob = vlayer("obvod"); ob.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#ff0000", "outline_width": "0.6"})))
extra = []
for n in sys.argv[7:]:
    l = vlayer(n); l.setRenderer(QgsSingleSymbolRenderer(QgsFillSymbol.createSimple({"color": "0,0,255,60", "outline_color": "#0000ff", "outline_width": "0.5"}))); extra.append(l)
    label(l, "kat", 8, "#0000c0", True)
for l in [w, grid, pts, ob] + extra: QgsProject.instance().addMapLayer(l, False)
ms = QgsMapSettings(); ms.setLayers([pts] + extra + [ob, grid, w]); ms.setDestinationCrs(CRS)
h = int(px * (y1 - y0) / (x1 - x0)); ms.setOutputSize(QSize(px, h)); ms.setExtent(QgsRectangle(x0, y0, x1, y1))
ms.setBackgroundColor(QColor("white")); ms.setOutputDpi(96)
job = QgsMapRendererSequentialJob(ms); job.start(); job.waitForFinished()
out = os.path.join(ROOT, "data", "raw", "img", "ref_%s_%d_%d.png" % (key, x0, y0))
job.renderedImage().save(out); print(out, px, h)
