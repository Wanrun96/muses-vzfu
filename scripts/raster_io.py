# SPDX-License-Identifier: GPL-3.0-only
"""Write a byte classification without losing all-zero GeoTIFF strips."""
import os
from pathlib import Path

import numpy as np
from osgeo import gdal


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
