# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# B_UM-7: semi-automatic vectorisation of the III. military survey (hm3.jpg, 2 m/px, bbox of getimg.py)
# map signs are detected as connected components of dark pixels:
#   open circle (Laubwald)            -> les        (round ring, w ~ h ~ 10 - 20 px, large hole)
#   small "a"-shaped sign with a tail -> lúky a pasienky (ring with a tail: hole + elongated bbox)
#   solid black blocks (houses)       -> zastavané (settlement, yards)
# density surfaces (10 m grid) are thresholded, cleaned morphologically and polygonised; wide areas densely covered by
# hachures or lettering are class 4 "unreadable". Class 0 means no sign detected.
import os, sys, json
import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from osgeo import osr
from raster_io import save_classes

sys.path.insert(0, os.path.dirname(__file__))
from site_cfg import ROOT, RAW, RAST, BBOX, cfg
X0, Y0, X1, Y1 = BBOX
with Image.open(os.path.join(RAW, "img", "hm3.jpg")) as source:
    im = np.asarray(source.convert("L"), dtype=np.uint8)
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
# Unreadable areas (class 4): where relief hachures, rock drawing or lettering cover the sheet, a missing sign says
# nothing, so these cells must not default to arable land (errors/E11: mountains came out 95 % arable in 1880).
# Measure: share of dark pixels in a 100 m window; dense areas that are also wide (opening removes roads, streams and
# single lines) are unreadable. Calibrated 12/2026 on Bučany (7 % of the sheet), Žolná (47 %), Sebechleby (69 %),
# Tatranská Javorina (94 %) with threshold 0.30 and opening 80 m.
U_THR = float(cfg("historia.necitatelne_prah") or 0.30)
U_OPEN_M = float(cfg("historia.necitatelne_otvorenie_m") or 80)
win = max(3, int(round(100 / PX)))
dens_dark = ndi.uniform_filter(dark.astype(np.float32), size=win)[::cell, ::cell][:cls.shape[0], :cls.shape[1]]
unread = np.zeros(cls.shape, bool); unread[:dens_dark.shape[0], :dens_dark.shape[1]] = dens_dark > U_THR
unread = ndi.binary_opening(unread, ndi.generate_binary_structure(2, 1), iterations=max(1, int(round(U_OPEN_M / (PX * cell)))))
cls[unread & (cls == 0)] = 4
print("History scan: %.1f %% dark pixels (<160), %.1f %% in densely hatched areas "
      "(threshold %.2f, opening %d m, whole sheet including margins)" %
      (100 * dark.mean(), 100 * unread.mean(), U_THR, U_OPEN_M))
srs = osr.SpatialReference(); srs.ImportFromEPSG(5514)
out = os.path.join(RAST, "hist_trieda.tif")
save_classes(out, cls, (X0, PX * cell, 0, Y1, 0, -PX * cell), srs.ExportToWkt())
with open(os.path.join(RAST, "hist_znacky.json"), "w", encoding="utf-8") as file:
    json.dump({"circles": circles, "coniferous": coniferous, "signs": signs, "houses": houses}, file)
# overlay for visual control
rgb = np.stack([im] * 3, -1).copy()
up = lambda m: np.kron(m, np.ones((cell, cell), bool))[:H, :W]
# Keep the underlying hachures visible for inspection. This tint only affects the preview.
for code, col in enumerate(((40, 140, 40), (200, 200, 60), (200, 60, 60), (200, 80, 200)), start=1):
    m = up(cls == code)
    opacity = 0.15 if code == 4 else 0.45
    rgb[m] = ((1 - opacity) * rgb[m] + opacity * np.array(col)).astype(np.uint8)
Image.fromarray(rgb).resize((1600, int(1600 * H / W))).save(os.path.join(RAW, "img", "hist_kontrola.png"))
print("saved", out)
