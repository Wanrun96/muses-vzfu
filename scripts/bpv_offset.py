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
src_txt = "peaks in the DMR"

# Lowlands (Podunajsko, Východoslovenská nížina …) have no peaks in the obvod: search OSM peaks further away
# (15 / 30 / 60 km) and download a small DMR 5.0 tile (WCS) around each of the nearest ones.
if len(ok) < 3:
    import urllib.parse
    from fetch import get, overpass_query
    wgs_c = osr.CoordinateTransformation(dst, src)
    cx, cy = gt[0] + gt[1] * a.shape[1] / 2, gt[3] + gt[5] * a.shape[0] / 2
    lon0, lat0, _ = wgs_c.TransformPoint(cx, cy)
    utm = osr.SpatialReference(); utm.ImportFromEPSG(3046); utm.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    to_utm = osr.CoordinateTransformation(src, utm)
    far = []
    for km in (15, 30, 60):
        cache = os.path.join(RAW, "osm_ele_%dkm.json" % km)
        if not os.path.exists(cache):
            data = overpass_query('[out:json][timeout:120];node["natural"="peak"]["ele"](around:%d,%f,%f);out;' % (km * 1000, lat0, lon0))
            open(cache, "wb").write(data)
        pk = []
        for e in json.load(open(cache, encoding="utf8"))["elements"]:
            try: pk.append(((e["lon"] - lon0) ** 2 + ((e["lat"] - lat0) * 1.5) ** 2, e["lon"], e["lat"], float(str(e["tags"]["ele"]).replace(",", ".").split()[0])))
            except Exception: continue
        if len(pk) >= 5: break
    for _, lon, lat, ele in sorted(pk)[:12]:
        x, y, _ = to_utm.TransformPoint(lon, lat)
        q = [("service", "WCS"), ("version", "2.0.1"), ("request", "GetCoverage"), ("coverageId", "el__EL.GridCoverage"),
             ("format", "image/tiff"), ("subset", "E(%f,%f)" % (x - 30, x + 30)), ("subset", "N(%f,%f)" % (y - 30, y + 30))]
        try:
            gdal.FileFromMemBuffer("/vsimem/pk.tif", get("https://inspirews.skgeodesy.sk/geoserver/el/ows?" + urllib.parse.urlencode(q), tries=2, timeout=120))
            t = gdal.Open("/vsimem/pk.tif").ReadAsArray().astype(float); t = t[t > -9000]
            if t.size: far.append(t.max() - ele)
        except Exception as ex:
            print("  peak tile failed", ex)
    far = np.array(far); far = far[(far > 30) & (far < 60)]
    print("peaks near the obvod: %d, farther peaks used: %d (search radius %d km)" % (len(ok), len(far), km))
    ok = np.concatenate([ok, far]); src_txt = "peaks within %d km (DMR tiles around each peak)" % km
if len(ok) < 3:
    raise SystemExit("Málo kót OSM (%d) – zadaj bpv_offset ručne v sites/*.yaml (pre SR typicky 40 – 46 m)" % len(ok))
v = float(np.median(ok))
open(os.path.join(ROOT, "data", "bpv_offset.txt"), "w").write("%.1f %d\n" % (v, len(ok)))
print("Bpv offset %.1f m (median of %d peaks, spread %.1f – %.1f; %s)" % (v, len(ok), ok.min(), ok.max(), src_txt))
