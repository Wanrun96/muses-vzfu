# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Rasterize individual ZBGIS WMS layers (transparent PNG) -> mask GeoTIFF -> polygons
import sys
import urllib.parse
from functools import partial
from pathlib import Path

import numpy as np
from fetch import RAW, cached_tile, clear_tiles, get
from osgeo import gdal, ogr, osr
from run_checks import digest
from site_cfg import BBOX, ZBGIS_GPKG
from source_catalog import WMS_UNAVAILABLE, ServiceUnavailable, stop_for_service

WMSD = Path(RAW) / "wms"
WMSD.mkdir(exist_ok=True)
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
srs = osr.SpatialReference()
srs.ImportFromEPSG(5514)


def tile_mask(data, w, h):
    path = "/vsimem/wms_tile.png"
    gdal.FileFromMemBuffer(path, data)
    try:
        ds = gdal.Open(path)
        if (ds is None or ds.GetDriver().ShortName != "PNG"
                or (ds.RasterXSize, ds.RasterYSize) != (w, h) or not ds.RasterCount):
            raise ValueError(f"WMS: neplatná dlaždica PNG, očakávané rozmery {w} × {h}.")
        if ds.RasterCount in (2, 4):
            return ds.GetRasterBand(ds.RasterCount).ReadAsArray() > 40
        band = ds.GetRasterBand(1)
        values = band.ReadAsArray()
        if values is None:
            raise ValueError("WMS: neúplná dlaždica PNG.")
        palette = band.GetColorTable()
        if palette is not None:
            alpha = np.array([palette.GetColorEntry(i)[3] for i in range(palette.GetCount())])
            return alpha[values] > 40
        nodata = band.GetNoDataValue()
        return values != (nodata if nodata is not None else 255)
    finally:
        ds = None
        gdal.Unlink(path)


def fetch_layer(svc, lid, name):
    tif = Path(WMSD) / (name + ".tif")
    tiles = tif.parent / (name + ".tiles")
    W, H = int((X1 - X0) / RES), int((Y1 - Y0) / RES)
    transform = (X0, RES, 0, Y1, 0, -RES)
    if tif.is_file():
        cached = gdal.Open(str(tif))
        if (not cached or cached.RasterCount != 1 or cached.GetDriver().ShortName != "GTiff"
                or not cached.GetSpatialRef() or not cached.GetSpatialRef().IsSame(srs)):
            raise ValueError(f"WMS: neplatná uložená maska {tif.name}.")
        if (cached.RasterXSize, cached.RasterYSize) == (W, H) and cached.GetGeoTransform() == transform:
            return str(tif)
        cached = None
    mask = np.zeros((H, W), np.uint8)
    for ty in range(0, H, TILE):
        for tx in range(0, W, TILE):
            w, h = min(TILE, W - tx), min(TILE, H - ty)
            bx0, by1 = X0 + tx * RES, Y1 - ty * RES
            q = {"SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap", "LAYERS": str(lid), "STYLES": "",
                 "SRS": "EPSG:5514", "BBOX": f"{bx0:f},{by1 - h * RES:f},{bx0 + w * RES:f},{by1:f}",
                 "WIDTH": w, "HEIGHT": h, "FORMAT": "image/png", "TRANSPARENT": "TRUE"}
            url = (B % ("vegetacia" if svc == "veg" else svc)) + "?" + urllib.parse.urlencode(q)
            mask[ty:ty + h, tx:tx + w] = cached_tile(tiles, url, get, partial(tile_mask, w=w, h=h))
    temp = tif.with_suffix(".tif.part")
    out = gdal.GetDriverByName("GTiff").Create(str(temp), W, H, 1, gdal.GDT_Byte, ["COMPRESS=DEFLATE"])
    out.SetGeoTransform(transform)
    out.SetProjection(srs.ExportToWkt())
    out.GetRasterBand(1).WriteArray(mask)
    out.GetRasterBand(1).SetNoDataValue(0)
    out.FlushCache()
    out = None
    temp.replace(tif)
    clear_tiles(tiles)
    print(name, "pixels", int(mask.sum()))
    return str(tif)


def previous_layer(gp, name, checksum):
    """Reuse only a committed layer made from this exact mask, including an empty one."""
    if not Path(gp).is_file():
        return None
    ds = ogr.GetDriverByName("GPKG").Open(gp, 0)
    if ds is None:
        raise RuntimeError(f"WMS: nečitateľný GeoPackage {gp}.")
    layer = ds.GetLayerByName(name)
    if layer is None or layer.GetMetadataItem("MUSES_MASK_SHA256") != checksum:
        return None
    count = layer.GetFeatureCount()
    if (str(count) != layer.GetMetadataItem("MUSES_FEATURES") or layer.GetGeomType() != ogr.wkbPolygon
            or layer.FindFieldIndex("v", 1) < 0 or not layer.GetSpatialRef() or not layer.GetSpatialRef().IsSame(srs)):
        raise ValueError("WMS: neúplná uložená vrstva " + name)
    return count


def polygonize(tif, name, geopackage=None):
    """Commit empty and populated layers alike and verify them after reopening."""
    gp = str(geopackage or GP)
    checksum = digest(Path(tif))
    previous = previous_layer(gp, name, checksum)
    if previous is not None:
        print("verified", name, previous)
        return previous
    ds = gdal.Open(str(tif))
    band = ds.GetRasterBand(1)
    drv = ogr.GetDriverByName("GPKG")
    out = drv.Open(gp, 1) if Path(gp).exists() else drv.CreateDataSource(gp)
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
        lyr.SetMetadataItem("MUSES_MASK_SHA256", checksum)
        lyr.SetMetadataItem("MUSES_FEATURES", str(count))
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


def main(sel):
    for svc, items in JOBS.items():
        for lid, name in items:
            if sel and name not in sel:
                continue
            try:
                tif = fetch_layer(svc, lid, name)
            except ServiceUnavailable as exc:
                stop_for_service(WMS_UNAVAILABLE, f"ZBGIS (WMS) neodpovedá. Chýba vrstva {name}.", exc)
            polygonize(tif, name)


if __name__ == "__main__":
    gdal.UseExceptions()
    main(sys.argv[1:])
