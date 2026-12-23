# SPDX-License-Identifier: GPL-3.0-only
"""Independent audit of fresh cadastral boundaries, elevation grids and historical rasters."""
import argparse
import csv
from pathlib import Path
import tempfile
import time

import numpy as np
from osgeo import ogr, gdal

from terrain_sources import WORK, sites
from terrain_audit import read_json
from terrain_batch import metadata
from raster_io import clip_to_boundary

gdal.UseExceptions()
ogr.UseExceptions()


def grid_summary(layer, path):
    grid = gdal.Open(str(path))
    sr = grid.GetSpatialRef()
    if not sr or sr.GetAuthorityCode(None) != "5514":
        raise ValueError(f"{path.name}: wrong CRS")
    x0, x1, y0, y1 = layer.GetExtent()
    inverse = gdal.InvGeoTransform(grid.GetGeoTransform())
    for x in (x0, x1):
        for y in (y0, y1):
            column, row = gdal.ApplyGeoTransform(inverse, x, y)
            if not (0 <= column <= grid.RasterXSize and 0 <= row <= grid.RasterYSize):
                raise ValueError(f"{path.name}: grid does not cover the whole boundary")
    mask = gdal.GetDriverByName("MEM").Create("", grid.RasterXSize, grid.RasterYSize, 1, gdal.GDT_Byte)
    mask.SetProjection(grid.GetProjection())
    mask.SetGeoTransform(grid.GetGeoTransform())
    layer.ResetReading()
    gdal.RasterizeLayer(mask, [1], layer, burn_values=[1])
    inside = mask.ReadAsArray().astype(bool)
    if not inside.any():
        raise ValueError(f"{path.name}: boundary outside grid")
    band = grid.GetRasterBand(1)
    values = band.ReadAsArray()[inside]
    good = np.isfinite(values) & (values > -9000)
    if band.GetNoDataValue() is not None:
        good &= values != band.GetNoDataValue()
    if not good.any():
        raise ValueError(f"{path.name}: empty raster inside project")
    return round(100 * good.mean(), 4), values[good]


def check_clips(root):
    """Compare every clipped pixel to an independent mask of the full source raster."""
    gpkg = root / "data" / (root.name + ".gpkg")
    db = ogr.Open(str(gpkg))
    layer = db.GetLayerByName("obvod")
    names = ("dmr_10m", "expozicia_10m", "dlzka_svahu", "sklon_deg", "hillshade")
    sizes = {}
    with tempfile.TemporaryDirectory(dir=WORK / "_tests") as tmp:
        for name in names:
            src = root / "data/raster" / (name + ".tif")
            dst = Path(tmp) / (name + ".tif")
            sizes[name] = clip_to_boundary(src, dst, gpkg)
            coverage, full = grid_summary(layer, src)
            clipped = gdal.Open(str(dst))
            band = clipped.GetRasterBand(1)
            data = band.ReadAsArray()
            values = data[data != band.GetNoDataValue()]
            band = clipped = None
            if coverage != 100 or full.size != sizes[name] or not np.array_equal(full, values):
                raise ValueError(f"{name}: clipped values differ from full raster")
    if len({sizes[name] for name in names[:-1]}) != 1:
        raise ValueError("10 m masks have different cell counts")
    return sizes


def inspect(root, kod):
    raw = root / "data/raw"
    raster = root / "data/raster"
    features = read_json(raw / "ku_hranica.geojson")["features"]
    if not features or any(str(f["properties"]["nationalCadastalZoningReference"]) != kod for f in features):
        raise ValueError("cadastral reference mismatch")
    ds = ogr.Open(str(root / "data" / (root.name + ".gpkg")))
    layer = ds.GetLayerByName("obvod")
    if layer.GetFeatureCount() != 1 or layer.GetSpatialRef().GetAuthorityCode(None) != "5514":
        raise ValueError("invalid project boundary/CRS")
    layer.ResetReading()
    feature = layer.GetNextFeature()
    shape = feature.GetGeometryRef()
    if not shape.IsValid() or shape.GetArea() <= 0:
        raise ValueError("empty or invalid geometry")
    area = shape.GetArea() / 10000
    with (root / "tabulky/obvod_vymery.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = dict(csv.reader(stream, delimiter=";"))
    reported = float(rows["výmera obvodu netto (ha)"])
    gross = float(rows["výmera obvodu po vonkajšej hranici (ha)"])
    excluded = float(rows["výmera vylúčených plôch (ha)"])
    if abs(area - reported) > 0.0051 or abs(area - gross + excluded) > 0.0101:
        raise ValueError("boundary areas differ from the table")
    row = {"area_ha": round(area, 4), "valid": True}
    if (root / "terrain.ready").is_file():
        offset, _, source = (root / "data/bpv_offset.txt").read_text().split()
        row["offset_m"] = float(offset)
        row["offset_source"] = source
        for key, name in (("dmr", "dmr_10m.tif"), ("slope", "sklon_deg.tif"), ("ls", "dlzka_svahu.tif")):
            coverage, cells = grid_summary(layer, raster / name)
            row[key + "_pct"] = coverage
            if key == "dmr":
                row["median_bpv_m"] = round(float(np.median(cells)) - float(offset), 2)
    if (root / "history.ready").is_file():
        coverage, classes = grid_summary(layer, raster / "hist_trieda.tif")
        if not set(np.unique(classes)).issubset({0, 1, 2, 3, 4}):
            raise ValueError("unknown historical class")
        row["hist_grid_pct"] = coverage
        row["hist_unknown_pct"] = round(100 * (classes == 4).mean(), 2)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--verify-clips", action="store_true",
                        help="After preparation, compare every clipped grid to its source")
    args = parser.parse_args()
    order = sites()
    out = WORK / "_tests" / "terrain.csv"
    out.parent.mkdir(exist_ok=True, parents=True)
    if args.verify_clips:
        if args.watch:
            parser.error("Use --verify-clips after --watch has finished")
        destination = out.with_name("clip_checks.csv")
        errors = []
        with destination.with_suffix(".tmp").open("w", encoding="utf-8-sig", newline="") as stream:
            names = ["site", "dmr_10m", "expozicia_10m", "dlzka_svahu", "sklon_deg", "hillshade", "error"]
            writer = csv.DictWriter(stream, fieldnames=names, delimiter=";")
            writer.writeheader()
            for site in order:
                try:
                    row = dict(site=site, **check_clips(WORK / site))
                except (OSError, ValueError, RuntimeError, AttributeError) as exc:
                    errors.append(site)
                    row = dict(site=site, error=str(exc))
                writer.writerow(row)
                print(row, flush=True)
        destination.with_suffix(".tmp").replace(destination)
        print("Verified clips", len(order) - len(errors), "failures", errors)
        return int(bool(errors))
    records = {site: {"site": site, "ku": metadata(site)["ku"], "kod": metadata(site)["kod"]} for site in order}
    previous = {}
    while not (WORK / "PAUSE_inspect").exists():
        changed = False
        for site in order:
            root = WORK / site
            flags = [root / name for name in ("tabulky/obvod_vymery.csv", "terrain.ready", "history.ready")]
            stamp = [p.stat().st_mtime_ns if p.exists() else None for p in flags]
            if not stamp[0] or stamp == previous.get(site):
                continue
            row = records[site]
            try:
                row.update(inspect(root, row["kod"]))
                row.pop("error", None)
                previous[site] = stamp
            except (OSError, ValueError, RuntimeError, AttributeError, KeyError) as exc:
                row.update(valid=False, error=str(exc))
            print(site, {k: v for k, v in row.items() if k not in ("ku", "kod", "site")}, flush=True)
            changed = True
        if changed or not out.exists():
            fields = ["site", "ku", "kod", "valid", "area_ha", "offset_m", "offset_source", "median_bpv_m",
                      "dmr_pct", "slope_pct", "ls_pct", "hist_grid_pct", "hist_unknown_pct", "error"]
            with out.with_suffix(".tmp").open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields, delimiter=";")
                writer.writeheader()
                writer.writerows(records.values())
            out.with_suffix(".tmp").replace(out)
        done = sum(1 for row in records.values() if row.get("valid") and "ls_pct" in row and "hist_grid_pct" in row)
        if done == len(order) or not args.watch:
            print("Verified boundaries", len(previous), "complete grids", done, flush=True)
            return int(done != len(order))
        time.sleep(45)


if __name__ == "__main__":
    raise SystemExit(main())
