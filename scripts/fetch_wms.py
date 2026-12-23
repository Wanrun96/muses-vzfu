# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Rasterize individual ZBGIS WMS layers (transparent PNG) -> mask GeoTIFF -> polygons
import os, sys, urllib.parse, io
import numpy as np
from osgeo import gdal, ogr, osr
sys.path.insert(0, os.path.dirname(__file__))
from fetch import get, RAW
from site_cfg import BBOX, ZBGIS_GPKG
WMSD = os.path.join(RAW, "wms"); os.makedirs(WMSD, exist_ok=True)
GP = ZBGIS_GPKG
X0, Y0, X1, Y1 = BBOX
RES = 1.0
TILE = 2000
B = "https://zbgisws.skgeodesy.sk/zbgis_%s_wms_featureinfo/service.svc/get"
JOBS = {
    "veg": [(1, "uzitkova_zelen"), (2, "les"), (3, "kroviny"), (5, "travnaty_krovinaty"), (6, "luka"), (9, "sad_zahrada"),
            (10, "orna"), (11, "stromoradie"), (13, "strom")],
    "vodstvo": [(4, "mociar"), (5, "vodna_plocha"), (6, "plocha_toku"), (7, "vodny_tok"), (2, "hradza")],
    "antropogenne_prvky": [(17, "sidla"), (20, "budova"), (25, "polna_cesta"), (26, "ulica"), (29, "cesta123"),
                           (33, "el_vedenie"), (5, "skladka_mat"), (10, "parkovisko"), (7, "skladisko"), (6, "silo"),
                           (54, "cesta2_lab")],
}
srs = osr.SpatialReference(); srs.ImportFromEPSG(5514)

def fetch_layer(svc, lid, name):
    tif = os.path.join(WMSD, name + ".tif")
    W = int((X1 - X0) / RES); H = int((Y1 - Y0) / RES)
    if os.path.exists(tif):
        cached = gdal.Open(tif)
        if (cached and (cached.RasterXSize, cached.RasterYSize) == (W, H)
                and cached.GetGeoTransform() == (X0, RES, 0, Y1, 0, -RES)):
            return tif
        cached = None
    mask = np.zeros((H, W), np.uint8)
    for ty in range(0, H, TILE):
        for tx in range(0, W, TILE):
            w = min(TILE, W - tx); h = min(TILE, H - ty)
            bx0 = X0 + tx * RES; by1 = Y1 - ty * RES
            q = {"SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap", "LAYERS": str(lid), "STYLES": "",
                 "SRS": "EPSG:5514", "BBOX": "%f,%f,%f,%f" % (bx0, by1 - h * RES, bx0 + w * RES, by1),
                 "WIDTH": w, "HEIGHT": h, "FORMAT": "image/png", "TRANSPARENT": "TRUE"}
            data = get((B % ("vegetacia" if svc == "veg" else svc)) + "?" + urllib.parse.urlencode(q), timeout=300)
            gdal.FileFromMemBuffer("/vsimem/t.png", data)
            ds = gdal.Open("/vsimem/t.png")
            if ds is None or (ds.RasterXSize, ds.RasterYSize) != (w, h):
                gdal.Unlink("/vsimem/t.png")
                raise RuntimeError(f"Invalid WMS tile {name} ({tx}, {ty})")
            if ds.RasterCount >= 4:
                a = ds.GetRasterBand(4).ReadAsArray()
                m = a > 40
            else:
                # paletted png with transparency
                b = ds.GetRasterBand(1); arr = b.ReadAsArray(); ct = b.GetColorTable()
                nd = b.GetNoDataValue()
                if ct is not None:
                    alpha = np.array([ct.GetColorEntry(i)[3] for i in range(ct.GetCount())] + [0] * 256)
                    m = alpha[arr] > 40
                else:
                    m = arr != (nd if nd is not None else 255)
            mask[ty:ty + h, tx:tx + w] = m.astype(np.uint8)
            ds = None; gdal.Unlink("/vsimem/t.png")
    drv = gdal.GetDriverByName("GTiff")
    o = drv.Create(tif + ".part", W, H, 1, gdal.GDT_Byte, ["COMPRESS=DEFLATE"])
    o.SetGeoTransform((X0, RES, 0, Y1, 0, -RES)); o.SetProjection(srs.ExportToWkt())
    o.GetRasterBand(1).WriteArray(mask); o.GetRasterBand(1).SetNoDataValue(0); o = None
    os.replace(tif + ".part", tif)
    print(name, "pixels", int(mask.sum()))
    return tif

def polygonize(tif, name, geopackage=None):
    """Commit empty and populated layers alike and verify them after reopening."""
    gp = geopackage or GP
    ds = gdal.Open(tif); band = ds.GetRasterBand(1)
    drv = ogr.GetDriverByName("GPKG")
    out = drv.Open(gp, 1) if os.path.exists(gp) else drv.CreateDataSource(gp)
    if out is None or out.StartTransaction() != ogr.OGRERR_NONE:
        raise RuntimeError("Cannot start GeoPackage transaction for " + name)
    try:
        if out.GetLayerByName(name) is not None and out.DeleteLayer(name) != ogr.OGRERR_NONE:
            raise RuntimeError("Cannot replace " + name)
        lyr = out.CreateLayer(name, srs, ogr.wkbPolygon)
        if lyr is None or lyr.CreateField(ogr.FieldDefn("v", ogr.OFTInteger)) != ogr.OGRERR_NONE:
            raise RuntimeError("Cannot create " + name)
        # GDAL's own periodic transactions may stay open on an all-zero mask.
        if gdal.Polygonize(band, band, lyr, 0, ["COMMIT_INTERVAL=0"]) != 0:
            raise RuntimeError("GDAL failed to polygonize " + name)
        count = lyr.GetFeatureCount()
        if out.CommitTransaction() != ogr.OGRERR_NONE:
            raise RuntimeError("Cannot commit " + name)
    except Exception:
        out.RollbackTransaction()
        raise
    lyr = out = None
    check = drv.Open(gp, 0)
    saved = check.GetLayerByName(name) if check is not None else None
    if saved is None or saved.GetFeatureCount() != count or not saved.GetSpatialRef().IsSame(srs):
        raise RuntimeError("Incomplete WMS layer after write: " + name)
    print("  polys", name, count)
    return count

if __name__ == "__main__":
    gdal.UseExceptions()
    failed = []
    sel = sys.argv[1:]
    for svc, items in JOBS.items():
        for lid, name in items:
            if sel and name not in sel: continue
            try:
                t = fetch_layer(svc, lid, name); polygonize(t, name)
            except Exception as e:
                print("FAIL", name, e)
                failed.append(name)
    if failed:
        raise SystemExit("Missing WMS layers: " + ", ".join(failed))
