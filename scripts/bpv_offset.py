# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Step bpv: representative ellipsoidal-to-Bpv offset from the official DVRM05 grid.
import io
import json
import os
import sys
import urllib.parse
import zipfile
from pathlib import Path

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


def official_samples(raw, extent, get):
    # All sites in a working directory share the same official grid.
    grid_dir = str(Path(raw).resolve().parents[2] / "_cache" / "dvrm05")
    local = Path(raw) / "dvrm05_gtx" / DVRM05_FILENAME
    if local.is_file():
        grid_dir = str(local.parent)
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
    return sample_dvrm05(grid, extent)


def _peaks(path):
    """Distinct OSM peak locations with a numeric elevation in metres."""
    peaks = {}
    for node in json.loads(path.read_bytes())["elements"]:
        try:
            elevation = float(str(node["tags"]["ele"]).replace(",", ".").split()[0])
            peaks[node["lon"], node["lat"]] = elevation
        except (ValueError, KeyError, IndexError, TypeError):
            continue
    return peaks


def _crs(code):
    ref = osr.SpatialReference()
    ref.ImportFromEPSG(code)
    ref.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return ref


def _peak_tile_height(get, x, y):
    query = [("service", "WCS"), ("version", "2.0.1"), ("request", "GetCoverage"),
             ("coverageId", "el__EL.GridCoverage"), ("format", "image/tiff"),
             ("subset", "E(%f,%f)" % (x - 30, x + 30)), ("subset", "N(%f,%f)" % (y - 30, y + 30))]
    url = "https://inspirews.skgeodesy.sk/geoserver/el/ows?" + urllib.parse.urlencode(query)
    path = "/vsimem/bpv_peak.tif"
    gdal.FileFromMemBuffer(path, get(url, tries=2, timeout=120))
    try:
        tile = gdal.Open(path)
        if tile is None:
            raise RuntimeError("Invalid DMR peak tile")
        return float(tile.ReadAsArray().max())
    finally:
        tile = None
        gdal.Unlink(path)


def peak_samples(raw, raster, get, overpass_query):
    """Estimate DMR minus OSM elevation, extending the search in lowlands."""
    dmr = gdal.Open(str(Path(raster) / "dmr_2m.tif"))
    if dmr is None:
        raise RuntimeError("Missing dmr_2m.tif for the OSM peak estimate")
    gt = dmr.GetGeoTransform()
    wgs, sjtsk = _crs(4326), _crs(5514)
    project = osr.CoordinateTransformation(wgs, sjtsk)
    samples = {}
    local = Path(raw) / "osm_ele.json"
    for (lon, lat), elevation in (_peaks(local) if local.exists() else {}).items():
        x, y, _ = project.TransformPoint(lon, lat)
        col, row = int((x - gt[0]) / gt[1]), int((y - gt[3]) / gt[5])
        if 2 <= col < dmr.RasterXSize - 2 and 2 <= row < dmr.RasterYSize - 2:
            delta = float(dmr.ReadAsArray(col - 2, row - 2, 5, 5).max()) - elevation
            if 30 < delta < 60:
                samples[lon, lat] = delta
    if len(samples) < 3:
        centre = osr.CoordinateTransformation(sjtsk, wgs)
        lon0, lat0, _ = centre.TransformPoint(gt[0] + gt[1] * dmr.RasterXSize / 2,
                                             gt[3] + gt[5] * dmr.RasterYSize / 2)
        to_utm = osr.CoordinateTransformation(wgs, _crs(3046))
        for km in (15, 30, 60):
            cache = Path(raw) / ("osm_ele_%dkm.json" % km)
            if not cache.exists():
                query = '[out:json][timeout:120];node["natural"="peak"]["ele"](around:%d,%f,%f);out;'
                cache.write_bytes(overpass_query(query % (km * 1000, lat0, lon0)))
            peaks = _peaks(cache)
            if len(peaks) >= 5:
                break
        nearest = sorted(peaks.keys() - samples.keys(),
                         key=lambda p: ((p[0] - lon0) ** 2 + ((p[1] - lat0) * 1.5) ** 2, p))
        for lon, lat in nearest[:12]:
            x, y, _ = to_utm.TransformPoint(lon, lat)
            try:
                delta = _peak_tile_height(get, x, y) - peaks[lon, lat]
            except (OSError, RuntimeError) as exc:
                print("  peak tile failed", exc)
                continue
            if 30 < delta < 60:
                samples[lon, lat] = delta
    if len(samples) < 3:
        raise SystemExit("Málo kót OSM (%d) – zadaj bpv_offset ručne v sites/*.yaml" % len(samples))
    return list(samples.values())


def main():
    sys.path.insert(0, os.path.dirname(__file__))
    from fetch import get, overpass_query
    from site_cfg import EXT, RAST, RAW, ROOT, cfg

    if cfg("bpv_offset") is not None:
        print("bpv_offset in sites/*.yaml:", cfg("bpv_offset"))
        return
    if EXT is None:
        raise RuntimeError("Area extent is unavailable; run the boundary and preparation steps first")

    try:
        values = official_samples(RAW, EXT, get)
        source = "DVRM05"
    except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
        print("WARNING: DVRM05 unavailable. Estimating Bpv from OSM peaks and DMR:", exc)
        values = peak_samples(RAW, RAST, get, overpass_query)
        source = "OSM"
    offset = float(np.median(values))
    out = os.path.join(ROOT, "data", "bpv_offset.txt")
    with open(out, "w", encoding="ascii") as output:
        output.write("%.3f %d %s\n" % (offset, len(values), source))
    print("Bpv offset %.3f m from %s; %d samples, range %.3f – %.3f m" %
          (offset, source, len(values), min(values), max(values)))


if __name__ == "__main__":
    main()
