# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# B_UM-7: semi-automatic vectorisation of the III. military survey (hm3.jpg, 2 m/px, bbox of getimg.py)
# map signs are detected as connected components of dark pixels:
#   open circle (Laubwald)            -> les        (round ring, w ~ h ~ 10 - 20 px, large hole)
#   small "a"-shaped sign with a tail -> lúky a pasienky (ring with a tail: hole + elongated bbox)
#   solid black blocks (houses)       -> zastavané (settlement, yards)
# density surfaces (10 m grid) are thresholded, cleaned morphologically and polygonised; the rest of the obvod is arable
# (blank parcels). Result is a raster mask `data/raster/hist_*.tif` and polygons used by build_hist.py.
import os, sys, json
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from osgeo import gdal, osr

sys.path.insert(0, os.path.dirname(__file__))
from site_cfg import ROOT, RAW, RAST, BBOX
X0, Y0, X1, Y1 = BBOX
im = np.array(Image.open(os.path.join(RAW, "img", "hm3.jpg")).convert("L")).astype(np.uint8)
H, W = im.shape; PX = (X1 - X0) / W
dark = im < 160
lab, n = ndi.label(dark, structure=np.ones((3, 3)))
objs = ndi.find_objects(lab)
circles, signs, houses, cand_signs, coniferous = [], [], [], [], []
for i, sl in enumerate(objs, 1):
    if sl is None: continue
    h = sl[0].stop - sl[0].start; w = sl[1].stop - sl[1].start
    if h > 46 or w > 46 or h < 6 or w < 6: continue
    m = lab[sl] == i
    filled = ndi.binary_fill_holes(m)
    hole = filled.sum() - m.sum()
    cy = (sl[0].start + sl[0].stop) / 2; cx = (sl[1].start + sl[1].stop) / 2
    ar = max(h, w) / min(h, w)
    fill_ratio = m.sum() / (h * w)
    px_ = m.sum()
    # deciduous: open circle with large hole
    if (12 <= max(h, w) <= 32 and ar <= 1.45 and hole >= 6 and 120 <= px_ <= 460) or        (9 <= max(h, w) <= 18 and ar <= 1.3 and hole >= 0.15 * filled.sum() and 30 <= px_ < 120):
        circles.append((cy, cx))
    # coniferous: solid circle, smaller and denser
    elif 8 <= max(h, w) <= 24 and ar <= 1.5 and 20 <= px_ <= 180 and fill_ratio > 0.6 and hole < 3:
        coniferous.append((cy, cx))
    # pasture/meadow: small isolated bush-like sign
    elif 9 <= max(h, w) <= 20 and min(h, w) >= 6 and 1.1 <= ar <= 2.4 and 35 <= px_ <= 130 and 0.3 <= fill_ratio <= 0.85:
        cand_signs.append((cy, cx, sl))
    # houses: solid blocks
    elif hole < 3 and fill_ratio > 0.7 and 12 <= max(h, w) <= 46 and min(h, w) >= 9 and px_ >= 90:
        houses.append((cy, cx))
# meadow / pasture signs: thin dotted contour lines and hatching touch the signs – remove them by a morphological opening first (signs are solid)
dopen = ndi.binary_opening(dark, structure=np.ones((3, 3)), iterations=1)
labo, no = ndi.label(dopen, structure=np.ones((3, 3))); objo = ndi.find_objects(labo)
signs = []
for j, sl in enumerate(objo, 1):
    if sl is None: continue
    hh = sl[0].stop - sl[0].start; ww = sl[1].stop - sl[1].start
    if not (11 <= hh <= 27 and 18 <= ww <= 42 and 1.2 <= ww / hh <= 2.6): continue
    m = labo[sl] == j; px_ = m.sum(); hole = ndi.binary_fill_holes(m).sum() - px_
    if 140 <= px_ <= 560 and px_ / (hh * ww) >= 0.42 and hole <= 0.15 * (px_ + hole):
        signs.append(((sl[0].start + sl[0].stop) / 2, (sl[1].start + sl[1].stop) / 2))
print("circles (deciduous)", len(circles), "coniferous", len(coniferous), "signs", len(signs), "houses", len(houses))

def density(pts, radius_m, cell=5):
    g = np.zeros((H // cell + 1, W // cell + 1))
    for y, x in pts: g[int(y // cell), int(x // cell)] += 1
    r = radius_m / PX / cell
    yy, xx = np.mgrid[-int(r):int(r) + 1, -int(r):int(r) + 1]
    k = (xx ** 2 + yy ** 2 <= r * r).astype(float)
    return ndi.convolve(g, k, mode="constant"), cell

def clean(mask, close_r, open_r, min_px):
    st = ndi.generate_binary_structure(2, 1)
    m = ndi.binary_closing(mask, st, iterations=close_r)
    m = ndi.binary_opening(m, st, iterations=open_r)
    lab2, n2 = ndi.label(m)
    if n2:
        sz = ndi.sum(m, lab2, range(1, n2 + 1)); keep = np.zeros(n2 + 1, bool); keep[1:] = sz >= min_px; m = keep[lab2]
    return m

dc, cell = density(circles, 150)
dconif, _ = density(coniferous, 100)
ds, _ = density(signs, 200)
dh, _ = density(houses, 80)
les = clean((dc >= 2) | (dconif >= 3), 8, 4, 120)   # >= 2 deciduous OR >= 3 coniferous within radius
luky = clean((ds >= 2) & ~les, 6, 3, 120)           # >= 2 signs within 200 m, not forest
zast = clean((dh >= 3) & ~les, 2, 1, 8)             # >= 3 houses within 80 m, not forest
cls = np.zeros(les.shape, np.uint8)
cls[luky] = 2; cls[les] = 1; cls[zast] = 3
srs = osr.SpatialReference(); srs.ImportFromEPSG(5514)
out = os.path.join(RAST, "hist_trieda.tif")
ds_ = gdal.GetDriverByName("GTiff").Create(out, cls.shape[1], cls.shape[0], 1, gdal.GDT_Byte)
ds_.SetGeoTransform((X0, PX * cell, 0, Y1, 0, -PX * cell)); ds_.SetProjection(srs.ExportToWkt())
ds_.GetRasterBand(1).WriteArray(cls); ds_.GetRasterBand(1).SetNoDataValue(255); ds_ = None
json.dump({"circles": circles, "coniferous": coniferous, "signs": signs, "houses": houses}, open(os.path.join(RAST, "hist_znacky.json"), "w"))
# overlay for visual control
rgb = np.stack([im] * 3, -1).copy()
up = lambda m: np.kron(m, np.ones((cell, cell), bool))[:H, :W]
for m, col in ((up(cls == 1), (40, 140, 40)), (up(cls == 2), (200, 200, 60)), (up(cls == 3), (200, 60, 60))):
    rgb[m] = (0.55 * rgb[m] + 0.45 * np.array(col)).astype(np.uint8)
Image.fromarray(rgb).resize((1600, int(1600 * H / W))).save(os.path.join(RAW, "img", "hist_kontrola.png"))
print("saved", out)
