# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Step bpv: offset between the ellipsoidal heights of DMR 5.0 (ETRS89, INSPIRE WCS) and Bpv, estimated from OSM peaks with "ele":
# median of (DMR - ele) at peaks inside the DMR. Writes data/bpv_offset.txt (used when sites/*.yaml has no bpv_offset).
# Typical values in Slovakia 40 – 46 m; check the result on a few elevation points of ZM SR.
import os, sys, json
import numpy as np
from osgeo import gdal, osr
sys.path.insert(0, os.path.dirname(__file__))
from site_cfg import RAW, RAST, ROOT, cfg
if cfg("bpv_offset") is not None:
    print("bpv_offset in sites/*.yaml:", cfg("bpv_offset")); sys.exit(0)
ds = gdal.Open(os.path.join(RAST, "dmr_2m.tif")); gt = ds.GetGeoTransform(); a = ds.ReadAsArray().astype(float)
src = osr.SpatialReference(); src.ImportFromEPSG(4326); src.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
dst = osr.SpatialReference(); dst.ImportFromEPSG(5514); dst.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
ct = osr.CoordinateTransformation(src, dst)
diff = []
for e in json.load(open(os.path.join(RAW, "osm_ele.json"), encoding="utf8"))["elements"]:
    try: ele = float(str(e["tags"]["ele"]).replace(",", ".").split()[0])
    except Exception: continue
    x, y, _ = ct.TransformPoint(e["lon"], e["lat"])
    c = int((x - gt[0]) / gt[1]); r = int((y - gt[3]) / gt[5])
    if 2 <= r < a.shape[0] - 2 and 2 <= c < a.shape[1] - 2:
        z = a[r - 2:r + 3, c - 2:c + 3].max()          # peak = local maximum (OSM points are a few m off)
        if z > -9000: diff.append(z - ele)
diff = np.array(diff)
ok = diff[(diff > 30) & (diff < 60)]                  # outliers: wrong ele tags
if len(ok) < 3:
    raise SystemExit("Málo kót OSM (%d) – zadaj bpv_offset ručne v sites/*.yaml (pre SR typicky 40 – 46 m)" % len(ok))
v = float(np.median(ok))
open(os.path.join(ROOT, "data", "bpv_offset.txt"), "w").write("%.1f %d\n" % (v, len(ok)))
print("Bpv offset %.1f m (median of %d peaks, spread %.1f – %.1f)" % (v, len(ok), ok.min(), ok.max()))
