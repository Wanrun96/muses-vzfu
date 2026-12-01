# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# DMR derivatives: DMR 2 m / 10 m, hillshade, slope, aspect classes; LS factor via GRASS (see run.py, step "ls")
import numpy as np
from osgeo import gdal
from common import *

# obvod / vylucene: built by step0_obvod.py

# DMR
dmr_raw = os.path.join(RAW, "dmr.tif")
dmr = os.path.join(RAST, "dmr_2m.tif")
if not os.path.exists(dmr):
    processing.run("gdal:warpreproject", {"INPUT": dmr_raw, "SOURCE_CRS": "EPSG:3046", "TARGET_CRS": "EPSG:5514",
                                          "RESAMPLING": 1, "TARGET_RESOLUTION": 2, "NODATA": -9999, "DATA_TYPE": 6,
                                          "TARGET_EXTENT": "%d,%d,%d,%d [EPSG:5514]" % (DMR_EXT[0], DMR_EXT[2], DMR_EXT[1], DMR_EXT[3]),
                                          "OUTPUT": dmr})
r = QgsRasterLayer(dmr, "dmr")
st = r.dataProvider().bandStatistics(1, QgsRasterBandStats.All)
print("DMR", r.width(), r.height(), st.minimumValue, st.maximumValue, st.mean)

hs = os.path.join(RAST, "hillshade.tif")
if not os.path.exists(hs):
    processing.run("gdal:hillshade", {"INPUT": dmr, "BAND": 1, "Z_FACTOR": 8, "AZIMUTH": 315, "ALTITUDE": 40,
                                      "MULTIDIRECTIONAL": True, "OUTPUT": hs})
sl = os.path.join(RAST, "sklon_deg.tif")
dmr10 = os.path.join(RAST, "dmr_10m.tif")
if not os.path.exists(dmr10):
    processing.run("gdal:warpreproject", {"INPUT": dmr, "RESAMPLING": 5, "TARGET_RESOLUTION": 10, "NODATA": -9999,
                                          "OUTPUT": dmr10})
if not os.path.exists(sl):
    # slope from 10 m DEM (DMR 2 m gives micro-noise on field edges)
    processing.run("gdal:slope", {"INPUT": dmr10, "BAND": 1, "SCALE": 1, "AS_PERCENT": False, "OUTPUT": sl})
_l = QgsRasterLayer(sl, "s"); s = _l.dataProvider().bandStatistics(1, QgsRasterBandStats.All)
print("slope", s.minimumValue, s.maximumValue, s.mean)

# aspect: 0 = flat (slope < 1°), 1 = S(ever) ... 8 = SZ, 255 = nodata (A_UM-3b, conifer shadow check)
asp_raw = os.path.join(RAST, "aspect_10m.tif")
asp_cls = os.path.join(RAST, "expozicia_10m.tif")
if not os.path.exists(asp_raw):
    processing.run("gdal:aspect", {"INPUT": dmr10, "BAND": 1, "TRIG_ANGLE": False, "ZERO_FLAT": True, "OUTPUT": asp_raw})
ds = gdal.Open(dmr10); a = ds.GetRasterBand(1).ReadAsArray(); nd = ds.GetRasterBand(1).GetNoDataValue()
def rarr(p):
    d = gdal.Open(p); return d.GetRasterBand(1).ReadAsArray()   # keep the dataset alive while reading
asp = rarr(asp_raw)
sla = rarr(sl)
cls = np.zeros(asp.shape, "uint8")
for i, (lo, hi) in enumerate([(337.5, 22.5), (22.5, 67.5), (67.5, 112.5), (112.5, 157.5), (157.5, 202.5), (202.5, 247.5), (247.5, 292.5), (292.5, 337.5)], 1):
    m = ((asp >= lo) | (asp < hi)) if lo > hi else ((asp >= lo) & (asp < hi))
    cls[m] = i
cls[(sla < 1) | (asp < 0)] = 0
cls[a == nd] = 255
drv = gdal.GetDriverByName("GTiff")
o = drv.Create(asp_cls, ds.RasterXSize, ds.RasterYSize, 1, gdal.GDT_Byte); o.SetGeoTransform(ds.GetGeoTransform()); o.SetProjection(ds.GetProjection())
o.GetRasterBand(1).SetNoDataValue(255); o.GetRasterBand(1).WriteArray(cls); o = None

lsl = os.path.join(RAST, "dlzka_svahu.tif")
if os.path.exists(lsl):
    _l2 = QgsRasterLayer(lsl, "l"); s = _l2.dataProvider().bandStatistics(1, QgsRasterBandStats.All)
    print("slope length (LS)", s.minimumValue, s.maximumValue, s.mean)
else:
    print("LS factor not computed yet – run.py runs GRASS r.watershed in step 'ls'")
