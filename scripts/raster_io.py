# SPDX-License-Identifier: GPL-3.0-only
"""Write and verify raster products on the original project grids."""
import math
import os
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
from osgeo import gdal, ogr


def portable_history_vrt(vrt, scan):
    """Keep the one source mosaic addressable after a project folder is copied."""
    path = Path(vrt)
    tree = ElementTree.parse(path)
    refs = tree.findall(".//SourceFilename")
    if not refs or not Path(scan).is_file():
        raise ValueError("Chýba zdroj historickej mapy.")
    relative = Path(os.path.relpath(scan, path.parent)).as_posix()
    for ref in refs:
        ref.set("relativeToVRT", "1")
        ref.text = relative
    temp = path.with_suffix(".vrt.tmp")
    tree.write(temp, encoding="utf-8")
    temp.replace(path)


def check_history_grid(src, gpkg):
    """Reject missing observations inside the project, allowing NoData in the WMS margin."""
    data = src.GetRasterBand(1).ReadAsArray()
    nodata = src.GetRasterBand(1).GetNoDataValue()
    if data.dtype != np.uint8 or (nodata is not None and nodata in range(5)):
        raise ValueError("Invalid history grid or ambiguous NoData value")
    invalid = data > 4
    if invalid.any() and (nodata is None or np.any(data[invalid] != nodata)):
        raise ValueError("Unknown historical class")
    db = ogr.Open(str(gpkg))
    layer = db.GetLayerByName("obvod")
    for crs in (src.GetSpatialRef(), layer.GetSpatialRef()):
        if crs is None or crs.GetAuthorityCode(None) != "5514":
            raise ValueError("Expected historical grid and boundary in EPSG:5514")
    x, dx, rx, y, ry, dy = src.GetGeoTransform()
    x0, x1, y0, y1 = layer.GetExtent()
    if (rx or ry or dx <= 0 or dy >= 0 or x0 < x or y1 > y or
            x1 > x + src.RasterXSize * dx or y0 < y + src.RasterYSize * dy):
        raise ValueError("Boundary outside historical raster")
    if invalid.any():
        mask = gdal.GetDriverByName("MEM").Create("", src.RasterXSize, src.RasterYSize, 1, gdal.GDT_Byte)
        mask.SetProjection(src.GetProjection())
        mask.SetGeoTransform(src.GetGeoTransform())
        layer.ResetReading()
        if gdal.RasterizeLayer(mask, [1], layer, burn_values=[1], options=["ALL_TOUCHED=TRUE"]) != 0:
            raise ValueError("Cannot verify historical grid coverage")
        if np.any(mask.ReadAsArray()[invalid]):
            raise ValueError("Missing historical observations in project. Regenerate with hist_detect.py.")
    return int(invalid.sum())


def clip_to_boundary(source, output, gpkg):
    """Clip an aligned single-band grid to the exact EPSG:5514 polygon.

    Warp can turn a valid, narrow ring into an invalid cutline in pixel
    coordinates. Rasterize the original geometry directly on the native grid
    instead. Neither elevations nor aspect classes need resampling.
    """
    src = gdal.Open(str(source))
    db = ogr.Open(str(gpkg))
    layer = db.GetLayerByName("obvod") if db is not None else None
    if src is None or src.RasterCount != 1 or layer is None or layer.GetFeatureCount() == 0:
        raise ValueError(f"{source}: missing single-band raster or boundary")
    for crs in (src.GetSpatialRef(), layer.GetSpatialRef()):
        if crs is None or crs.GetAuthorityCode(None) != "5514":
            raise ValueError(f"{source}: expected EPSG:5514")
    x, dx, rx, y, ry, dy = src.GetGeoTransform()
    if rx or ry or dx <= 0 or dy >= 0:
        raise ValueError(f"{source}: expected a north-up raster")
    xmin, xmax, ymin, ymax = layer.GetExtent()
    left, right = math.floor((xmin - x) / dx), math.ceil((xmax - x) / dx)
    top, bottom = math.floor((ymax - y) / dy), math.ceil((ymin - y) / dy)
    if not (0 <= left < right <= src.RasterXSize and 0 <= top < bottom <= src.RasterYSize):
        raise ValueError(f"{source}: boundary outside raster")
    width, height = right - left, bottom - top
    gt = (x + left * dx, dx, 0, y + top * dy, 0, dy)
    mask = gdal.GetDriverByName("MEM").Create("", width, height, 1, gdal.GDT_Byte)
    mask.SetProjection(src.GetProjection())
    mask.SetGeoTransform(gt)
    layer.ResetReading()
    if gdal.RasterizeLayer(mask, [1], layer, burn_values=[1]) != 0:
        raise RuntimeError(f"{source}: mask rasterization failed")
    inside = mask.ReadAsArray().astype(bool)
    mask = None
    band = src.GetRasterBand(1)
    nodata = band.GetNoDataValue()
    if nodata is None or not math.isfinite(nodata):
        if band.DataType not in (gdal.GDT_Float32, gdal.GDT_Float64):
            raise ValueError(f"{source}: integer raster without NoData")
        nodata = -9999
    data = band.ReadAsArray(left, top, width, height)
    if not inside.any() or np.any(inside & ((data == nodata) | ~np.isfinite(data))):
        raise ValueError(f"{source}: empty or incomplete grid inside boundary")
    data[~inside] = nodata
    target = Path(output)
    tmp = target.with_suffix(".tmp.tif")
    result = gdal.GetDriverByName("GTiff").Create(str(tmp), width, height, 1, band.DataType)
    result.SetProjection(src.GetProjection())
    result.SetGeoTransform(gt)
    out = result.GetRasterBand(1)
    if out.SetNoDataValue(nodata) != 0 or out.WriteArray(data) != 0:
        raise RuntimeError(f"{output}: clip write failed")
    out = result = None
    check = gdal.Open(str(tmp))
    if (check is None or check.GetGeoTransform() != gt or check.GetRasterBand(1).GetNoDataValue() != nodata
            or not np.array_equal(check.ReadAsArray(), data, equal_nan=True)):
        raise RuntimeError(f"{output}: raster content changed after writing")
    check = None
    os.replace(tmp, target)
    return int(inside.sum())


def save_classes(path, values, transform, projection, nodata=255):
    path = Path(path)
    if values.ndim != 2 or values.dtype != np.uint8 or np.any(values == nodata):
        raise ValueError(f"{path.name}: expected byte classes distinct from NoData")
    tmp = path.with_suffix(".tmp.tif")
    ds = gdal.GetDriverByName("GTiff").Create(str(tmp), values.shape[1], values.shape[0], 1, gdal.GDT_Byte)
    ds.SetGeoTransform(transform)
    ds.SetProjection(projection)
    # A strip containing only zeroes can otherwise be skipped by GTiff. If the
    # NoData value is changed later, that whole strip reads back as NoData.
    band = ds.GetRasterBand(1)
    if band.SetNoDataValue(nodata) != 0 or band.WriteArray(values) != 0:
        raise RuntimeError(f"{path.name}: failed to write raster classes")
    band = None
    ds = None
    check = gdal.Open(str(tmp))
    if (check is None or check.GetRasterBand(1).GetNoDataValue() != nodata
            or not np.array_equal(check.ReadAsArray(), values)):
        raise RuntimeError(f"{path.name}: class values changed during raster export")
    check = None
    os.replace(tmp, path)
