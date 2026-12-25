# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Step bpv: representative ellipsoidal-to-Bpv offset from the official DVRM05 grid.
import io
import json
import os
import sys
import tempfile
import urllib.error
import urllib.parse
import zipfile
from pathlib import Path

import numpy as np
from osgeo import gdal, osr
from source_catalog import (
    DMR_UNAVAILABLE,
    DVRM05_PROJ_URL,
    DVRM05_URL,
    NETWORK_UNAVAILABLE,
    OSM_UNAVAILABLE,
    ServiceUnavailable,
    stop_for_service,
)

DVRM05_FILENAME = "Slovakia_ETRS89h_to_Baltic1957.gtx"
# Rovnaká mriežka GKÚ distribuovaná v PROJ-data (GeoTIFF); záloha, keď web ÚGKK neodpovedá (12/2026: 404).
DVRM05_PROJ_FILENAME = "sk_gku_Slovakia_ETRS89h_to_Baltic1957.tif"


class InsufficientPeaks(SystemExit):
    """A valid OSM query supplied too few reference heights."""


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
            response = get(DVRM05_URL, timeout=120)
        except RuntimeError as error:
            # The old ÚGKK endpoint may be retired. A failed PROJ request then
            # determines availability of the equivalent official grid.
            if not isinstance(error, ServiceUnavailable) and not (
                    isinstance(error.__cause__, urllib.error.HTTPError) and error.__cause__.code in (404, 410)):
                raise
            print(f"WARNING: DVRM05 from ÚGKK failed ({error}); using the PROJ-data copy {DVRM05_PROJ_URL}")
            data = get(DVRM05_PROJ_URL, timeout=120)
            grid_path = proj_path
        else:
            with zipfile.ZipFile(io.BytesIO(response)) as archive:
                member = next((name for name in archive.namelist() if name.lower().endswith(".gtx")), None)
                if member is None:
                    raise ValueError("Official DVRM05 archive did not contain a GTX grid")
                data = archive.read(member)
        with tempfile.TemporaryDirectory(dir=grid_dir) as tmp:
            staged = Path(tmp) / Path(grid_path).name
            staged.write_bytes(data)
            grid = gdal.Open(str(staged))
            if grid is None:
                raise ValueError("Neplatná výšková mriežka DVRM05.")
            try:
                values = sample_dvrm05(grid, extent)
            finally:
                if hasattr(grid, "Close"):
                    grid.Close()
                grid = None
            staged.replace(grid_path)
            return values
    if not os.path.exists(grid_path):
        grid_path = proj_path

    grid = gdal.Open(grid_path)
    if grid is None:
        raise RuntimeError("Could not open official DVRM05 grid: " + grid_path)
    return sample_dvrm05(grid, extent)


def _peaks(path):
    """Distinct OSM peak locations with a numeric elevation in metres."""
    peaks = {}
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict) or data.get("remark") or not isinstance(data.get("elements"), list):
        raise ValueError(f"Neúplný súbor s kótami OSM: {path.name}")
    for node in data["elements"]:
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
             ("subset", f"E({x - 30:f},{x + 30:f})"), ("subset", f"N({y - 30:f},{y + 30:f})")]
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
            cache = Path(raw) / f"osm_ele_{km}km.json"
            if not cache.exists():
                query = '[out:json][timeout:120];node["natural"="peak"]["ele"](around:%d,%f,%f);out;'
                try:
                    data = overpass_query(query % (km * 1000, lat0, lon0))
                except ServiceUnavailable as exc:
                    stop_for_service(OSM_UNAVAILABLE, "OpenStreetMap (Overpass) neodpovedá. Chýbajú kóty.", exc)
                staged = cache.with_suffix(".json.part")
                staged.write_bytes(data)
                staged.replace(cache)
            peaks = _peaks(cache)
            if len(peaks) >= 5:
                break
        nearest = sorted(peaks.keys() - samples.keys(),
                         key=lambda p: ((p[0] - lon0) ** 2 + ((p[1] - lat0) * 1.5) ** 2, p))
        outage = None
        for lon, lat in nearest[:12]:
            x, y, _ = to_utm.TransformPoint(lon, lat)
            try:
                delta = _peak_tile_height(get, x, y) - peaks[lon, lat]
            except ServiceUnavailable as exc:
                outage = exc
                print("  peak tile failed", exc)
                break
            if 30 < delta < 60:
                samples[lon, lat] = delta
        if len(samples) < 3 and outage is not None:
            stop_for_service(DMR_UNAVAILABLE, "Služba výškového modelu ÚGKK (WCS) neodpovedá.", outage)
    if len(samples) < 3:
        raise InsufficientPeaks(f"Málo kót OSM ({len(samples)}) na odhad výškového posunu Bpv.")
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
    except RuntimeError as exc:
        if not isinstance(exc, ServiceUnavailable) and not (
                isinstance(exc.__cause__, urllib.error.HTTPError) and exc.__cause__.code in (404, 410)):
            raise
        print("WARNING: DVRM05 unavailable. Estimating Bpv from OSM peaks and DMR:", exc)
        try:
            values = peak_samples(RAW, RAST, get, overpass_query)
        except InsufficientPeaks:
            if isinstance(exc, ServiceUnavailable):
                stop_for_service(NETWORK_UNAVAILABLE, "Model DVRM05 je nedostupný a v OSM je málo kót.", exc)
            raise
        source = "OSM"
    offset = float(np.median(values))
    out = Path(ROOT) / "data/bpv_offset.txt"
    temp = out.with_suffix(".txt.part")
    temp.write_text(f"{offset:.3f} {len(values)} {source}\n", encoding="ascii")
    temp.replace(out)
    print(f"Bpv offset {offset:.3f} m from {source}; {len(values)} samples, "
          f"range {min(values):.3f} – {max(values):.3f} m")


if __name__ == "__main__":
    main()
