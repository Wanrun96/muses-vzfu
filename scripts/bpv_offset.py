# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Step bpv: representative ellipsoidal-to-Bpv offset from the official DVRM05 grid.
import io
import os
import sys
import zipfile

import numpy as np
from osgeo import gdal, osr


DVRM05_URL = "https://www.skgeodesy.sk/files/gku/produkty-sluzby/na-stiahnutie/slovakia_etrs89h_to_baltic1957.zip"
DVRM05_FILENAME = "Slovakia_ETRS89h_to_Baltic1957.gtx"
# Rovnaká mriežka GKÚ distribuovaná v PROJ-data (GeoTIFF); záloha, keď web ÚGKK neodpovedá (12/2026: 404).
DVRM05_PROJ_URL = "https://cdn.proj.org/sk_gku_Slovakia_ETRS89h_to_Baltic1957.tif"
DVRM05_PROJ_FILENAME = "sk_gku_Slovakia_ETRS89h_to_Baltic1957.tif"


def sample_dvrm05(grid, extent, samples_per_axis=5):
    x0, y0, x1, y1 = extent
    src = osr.SpatialReference()
    src.ImportFromEPSG(5514)
    src.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    dst = osr.SpatialReference()
    dst.ImportFromEPSG(4326)
    dst.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    transform = osr.CoordinateTransformation(src, dst)

    gt = grid.GetGeoTransform()
    band = grid.GetRasterBand(1)
    nodata = band.GetNoDataValue()
    values = []
    for row in range(samples_per_axis):
        y = y0 + (row + 0.5) * (y1 - y0) / samples_per_axis
        for col in range(samples_per_axis):
            x = x0 + (col + 0.5) * (x1 - x0) / samples_per_axis
            lon, lat, _ = transform.TransformPoint(x, y)
            pixel = int((lon - gt[0]) / gt[1])
            line = int((lat - gt[3]) / gt[5])
            if not (0 <= pixel < grid.RasterXSize and 0 <= line < grid.RasterYSize):
                continue
            value = float(band.ReadAsArray(pixel, line, 1, 1)[0, 0])
            if not np.isfinite(value) or (nodata is not None and value == nodata):
                continue
            values.append(value)
    if not values:
        raise RuntimeError("DVRM05 contains no valid samples in the cadastral-area extent")
    return values


def main():
    sys.path.insert(0, os.path.dirname(__file__))
    from fetch import get
    from site_cfg import EXT, RAW, ROOT, cfg

    if cfg("bpv_offset") is not None:
        print("bpv_offset in sites/*.yaml:", cfg("bpv_offset"))
        return
    if EXT is None:
        raise RuntimeError("Area extent is unavailable; run the boundary and preparation steps first")

    # spoločná cache pre všetky územia (work/_cache), aby sa mriežka nesťahovala pre každé k. ú.
    grid_dir = os.path.join(os.path.dirname(os.path.abspath(ROOT)), "_cache", "dvrm05")
    grid_path = os.path.join(grid_dir, DVRM05_FILENAME)
    proj_path = os.path.join(grid_dir, DVRM05_PROJ_FILENAME)
    if not os.path.exists(grid_path) and not os.path.exists(proj_path):
        os.makedirs(grid_dir, exist_ok=True)
        try:
            with zipfile.ZipFile(io.BytesIO(get(DVRM05_URL, timeout=120))) as archive:
                member = next((name for name in archive.namelist() if name.lower().endswith(".gtx")), None)
                if member is None:
                    raise RuntimeError("Official DVRM05 archive did not contain a GTX grid")
                with open(grid_path, "wb") as output:
                    output.write(archive.read(member))
        except Exception as error:
            print("WARNING: DVRM05 from ÚGKK failed (%s); using the PROJ-data copy %s" % (error, DVRM05_PROJ_URL))
            data = get(DVRM05_PROJ_URL, timeout=120)
            with open(proj_path, "wb") as output:
                output.write(data)
    if not os.path.exists(grid_path):
        grid_path = proj_path

    grid = gdal.Open(grid_path)
    if grid is None:
        raise RuntimeError("Could not open official DVRM05 grid: " + grid_path)
    values = sample_dvrm05(grid, EXT)
    offset = float(np.median(values))
    out = os.path.join(ROOT, "data", "bpv_offset.txt")
    with open(out, "w", encoding="ascii") as output:
        output.write("%.3f %d DVRM05\n" % (offset, len(values)))
    print("Bpv offset %.3f m from official DVRM05; %d samples, range %.3f – %.3f m" %
          (offset, len(values), min(values), max(values)))


if __name__ == "__main__":
    main()
