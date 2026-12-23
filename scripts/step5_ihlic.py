# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Step 5: conifer stands inside forests from the orthophoto (orto.jpg, 2 m/px): dark, bluish-green, fine texture
# shadow check: share of detected cells on N-facing slopes vs. all forest – if conifers were only shadows, they would be
# concentrated on N slopes. Output: data/raster/ihlic_mask.tif, layer `les_ihlicnate` (cells 20 m), area per MBc / RBk.
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from osgeo import gdal, ogr, osr
from common import *

X0, Y0, X1, Y1 = BBOX
rgb = np.asarray(Image.open(os.path.join(RAW, "img", "orto.jpg")).convert("RGB"))
H, W, _ = rgb.shape; PX = (X1 - X0) / W
srs = osr.SpatialReference(); srs.ImportFromEPSG(5514)
def rast(layer, where):
    ds = gdal.GetDriverByName("MEM").Create("", W, H, 1, gdal.GDT_Byte); ds.SetGeoTransform((X0, PX, 0, Y1, 0, -PX)); ds.SetProjection(srs.ExportToWkt())
    src = ogr.Open(GPKG); l = src.GetLayerByName(layer); l.SetAttributeFilter(where)
    gdal.RasterizeLayer(ds, [1], l, burn_values=[1]); return ds.ReadAsArray().astype(bool)
les = rast("vm1", "kod = 5") & rast("obvod", "1=1")
r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
bright = (np.add(r, g, dtype=np.float64) + b) / 3
# 10 x 10 px (20 m) cells: mean brightness and blue/green ratio
k = 10
def blk(a): return ndi.uniform_filter(a, size=k)
if les.any():
    mb = blk(bright)
    bg = blk(b / np.maximum(g, 1))
    thr = np.percentile(mb[les], 25)
    con = les & (mb < thr) & (bg > np.percentile(bg[les], 50))
    del mb, bg
    con = ndi.binary_opening(con, iterations=3); con = ndi.binary_closing(con, iterations=3) & les
    lab, n = ndi.label(con)
    keep = np.bincount(lab.ravel(), minlength=n + 1) >= 0.5e4 / PX ** 2
    keep[0] = False
    con = keep[lab]
    del lab, keep
else:
    # no forest (VM 1 code 5) in the obvod, e.g. Malý Čepčín: nothing to classify
    print("WARNING: no forest in obvod - conifer mask is empty")
    con = np.zeros(les.shape, bool)
# shadow check with aspect (expozicia_10m.tif: 1 = S ... 8 = SZ, classes N = 1, NE = 2, NW = 8)
ex = gdal.Open(os.path.join(RAST, "expozicia_10m.tif")); eg = ex.GetGeoTransform(); ea = ex.ReadAsArray()
del bright
ey = ((Y1 - np.arange(H) * PX - eg[3]) / eg[5]).astype(int)
exx = ((X0 + np.arange(W) * PX - eg[0]) / eg[1]).astype(int)
valid_y = (ey >= 0) & (ey < ea.shape[0])
valid_x = (exx >= 0) & (exx < ea.shape[1])
north = np.zeros(les.shape, bool)
north[np.ix_(valid_y, valid_x)] = np.isin(ea[np.ix_(ey[valid_y], exx[valid_x])], [1, 2, 8])
A = PX * PX / 1e4
print("forest ha", round(les.sum() * A, 1), "conifer-like ha", round(con.sum() * A, 1),
      "N-facing share: forest %.0f %%, conifer-like %.0f %%" % (100 * north[les].mean() if les.any() else 0, 100 * north[con].mean() if con.sum() else 0))
out = os.path.join(RAST, "ihlic_mask.tif")
d = gdal.GetDriverByName("GTiff").Create(out, W, H, 1, gdal.GDT_Byte); d.SetGeoTransform((X0, PX, 0, Y1, 0, -PX)); d.SetProjection(srs.ExportToWkt())
d.GetRasterBand(1).WriteArray(con.astype(np.uint8)); d.GetRasterBand(1).SetNoDataValue(0); d = None
ov = rgb.copy(); ov[con] = (0.4 * ov[con] + 0.6 * np.array([255, 0, 255])).astype(np.uint8)
Image.fromarray(ov).resize((1300, int(1300 * H / W))).save(os.path.join(RAW, "img", "ihlic_kontrola.png"))
