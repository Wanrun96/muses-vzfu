# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Compare pipeline outputs of two snapshots of a territory work folder (regression check).

    python tools/compare_outputs.py BASE_DIR NEW_DIR [--area-tolerance M2]

BASE_DIR and NEW_DIR are copies of work/<site> taken before and after a code change on the same input data.
Only GDAL/OGR and numpy are needed, not QGIS.

Vector features are matched by their order in the layer (the pipeline writes them deterministically).
Two features are equal when their attributes are equal and their geometries differ by at most
``--area-tolerance`` (m² for polygons, m for lines and points). Exit code 0 when everything is equal.
"""
import argparse
import difflib
import functools
import glob
import os
import sys
from dataclasses import dataclass

import numpy as np
from osgeo import gdal, ogr

gdal.UseExceptions()
ogr.UseExceptions()

MAX_PRINTED_DIFFERENCES = 10   # per file


# ------------------------------------------------------------ text files
def read_bytes(path):
    with open(path, "rb") as file:
        return file.read()


def compare_text(base_path, new_path):
    """Differences between two text files: empty when byte-identical, otherwise unified diff lines."""
    base_bytes = read_bytes(base_path)
    new_bytes = read_bytes(new_path)
    if base_bytes == new_bytes:
        return []
    base_lines = base_bytes.decode("utf-8-sig", errors="replace").splitlines()
    new_lines = new_bytes.decode("utf-8-sig", errors="replace").splitlines()
    return list(difflib.unified_diff(base_lines, new_lines, "base", "new", lineterm="", n=0))


# ------------------------------------------------------------ rasters
def compare_band(band_number, base_band, new_band):
    """Differences in NoData, data type and pixel values of one band."""
    differences = []
    if base_band.GetNoDataValue() != new_band.GetNoDataValue():
        differences.append(f"band {band_number}: NoData {base_band.GetNoDataValue()} vs {new_band.GetNoDataValue()}")

    base_pixels = base_band.ReadAsArray()
    new_pixels = new_band.ReadAsArray()
    if base_pixels.dtype != new_pixels.dtype:
        differences.append(f"band {band_number}: data type {base_pixels.dtype} vs {new_pixels.dtype}")
        return differences

    changed = base_pixels != new_pixels
    if changed.any():
        absolute_difference = np.abs(base_pixels.astype("float64") - new_pixels.astype("float64"))
        largest = absolute_difference[changed].max()
        differences.append(f"band {band_number}: {changed.sum()} pixels differ, largest difference {largest:g}")
    return differences


def compare_raster(base_path, new_path):
    """Differences in grid, CRS, NoData and pixel values of two rasters."""
    base = gdal.Open(base_path)
    new = gdal.Open(new_path)

    base_size = (base.RasterXSize, base.RasterYSize, base.RasterCount)
    new_size = (new.RasterXSize, new.RasterYSize, new.RasterCount)
    if base_size != new_size:
        return [f"size (columns, rows, bands) {base_size} vs {new_size}"]

    differences = []
    if base.GetGeoTransform() != new.GetGeoTransform():
        differences.append(f"geotransform {base.GetGeoTransform()} vs {new.GetGeoTransform()}")
    if base.GetProjection() != new.GetProjection():
        differences.append("projection differs")
    for band_number in range(1, base.RasterCount + 1):
        base_band = base.GetRasterBand(band_number)
        new_band = new.GetRasterBand(band_number)
        differences.extend(compare_band(band_number, base_band, new_band))
    return differences


# ------------------------------------------------------------ vector layers
@dataclass
class Feature:
    attributes: tuple
    geometry: object      # ogr.Geometry, or None for a feature without geometry


def read_features(layer):
    """All features of an OGR layer in layer order."""
    features = []
    layer.ResetReading()
    for ogr_feature in layer:
        attributes = tuple(ogr_feature.GetField(index) for index in range(ogr_feature.GetFieldCount()))
        geometry = ogr_feature.GetGeometryRef()
        if geometry is not None:
            geometry = geometry.Clone()
        features.append(Feature(attributes, geometry))
    return features


def layer_schema(layer):
    """Geometry type name and the list of (field name, field type name)."""
    definition = layer.GetLayerDefn()
    fields = []
    for index in range(definition.GetFieldCount()):
        field = definition.GetFieldDefn(index)
        fields.append((field.GetName(), field.GetTypeName()))
    return ogr.GeometryTypeToName(layer.GetGeomType()), fields


def geometry_difference(base, new):
    """How much two geometries differ: area of the symmetric difference for polygons (m²),
    length difference plus distance for lines (m), distance for points (m)."""
    if base is None and new is None:
        return 0.0
    if base is None or new is None:
        return float("inf")
    if base.IsEmpty() and new.IsEmpty():
        return 0.0

    dimension = max(base.GetDimension(), new.GetDimension())
    if dimension == 2:
        return base.SymDifference(new).GetArea()
    if dimension == 1:
        return abs(base.Length() - new.Length()) + base.Distance(new)
    return base.Distance(new)


def compare_layer(base_layer, new_layer, tolerance):
    """Differences between two layers: schema, feature count, then feature by feature."""
    base_schema = layer_schema(base_layer)
    new_schema = layer_schema(new_layer)
    if base_schema != new_schema:
        return [f"schema {base_schema} vs {new_schema}"]

    base_features = read_features(base_layer)
    new_features = read_features(new_layer)
    if len(base_features) != len(new_features):
        return [f"feature count {len(base_features)} vs {len(new_features)}"]

    differences = []
    for index in range(len(base_features)):
        base = base_features[index]
        new = new_features[index]
        if base.attributes != new.attributes:
            differences.append(f"feature {index}: attributes {base.attributes} vs {new.attributes}")
            continue
        geometry_change = geometry_difference(base.geometry, new.geometry)
        if geometry_change > tolerance:
            differences.append(f"feature {index}: geometry differs by {geometry_change:.4g}")
    return differences


def layer_names(datasource):
    names = set()
    for index in range(datasource.GetLayerCount()):
        names.add(datasource.GetLayerByIndex(index).GetName())
    return names


def compare_geopackage(base_path, new_path, tolerance):
    """One line per layer that is missing on one side or differs."""
    base = ogr.Open(base_path)
    new = ogr.Open(new_path)
    base_layers = layer_names(base)
    new_layers = layer_names(new)

    differences = []
    for name in sorted(base_layers | new_layers):
        if name not in new_layers:
            differences.append(f"layer {name}: only in base")
            continue
        if name not in base_layers:
            differences.append(f"layer {name}: only in new")
            continue
        layer_differences = compare_layer(base.GetLayerByName(name), new.GetLayerByName(name), tolerance)
        if layer_differences:
            differences.append(f"layer {name}: {len(layer_differences)} differences, first: {layer_differences[0]}")
    return differences


# ------------------------------------------------------------ folders
def relative_files(root, pattern):
    """Paths under ``root`` matching ``pattern``, relative to ``root`` and with forward slashes."""
    paths = set()
    for path in glob.glob(os.path.join(root, pattern)):
        paths.add(os.path.relpath(path, root).replace("\\", "/"))
    return paths


def compare_folders(base_root, new_root, pattern, compare):
    """[(status, relative path, differences), ...] for files matching ``pattern`` in either folder."""
    base_files = relative_files(base_root, pattern)
    new_files = relative_files(new_root, pattern)

    results = []
    for name in sorted(base_files | new_files):
        if name not in new_files:
            results.append(("only in base", name, []))
            continue
        if name not in base_files:
            results.append(("only in new", name, []))
            continue
        differences = compare(os.path.join(base_root, name), os.path.join(new_root, name))
        status = "DIFFERS" if differences else "same"
        results.append((status, name, differences))
    return results


def print_report(results):
    for status, name, differences in results:
        print(f"{status:<12} {name}")
        for line in differences[:MAX_PRINTED_DIFFERENCES]:
            print(" " * 13 + line)
        if len(differences) > MAX_PRINTED_DIFFERENCES:
            print(" " * 13 + f"... {len(differences) - MAX_PRINTED_DIFFERENCES} more")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("base_dir")
    parser.add_argument("new_dir")
    parser.add_argument("--area-tolerance", type=float, default=0.01,
                        help="largest accepted geometry difference per feature: m² for polygons, m otherwise")
    args = parser.parse_args()

    compare_geopackages = functools.partial(compare_geopackage, tolerance=args.area_tolerance)
    checks = [
        ("data/*.json", compare_text),
        ("tabulky/*.csv", compare_text),
        ("tabulky/*.txt", compare_text),
        ("data/raster/*.tif", compare_raster),
        ("data/*.gpkg", compare_geopackages),
    ]
    results = []
    for pattern, compare in checks:
        results.extend(compare_folders(args.base_dir, args.new_dir, pattern, compare))

    print_report(results)
    unequal = [result for result in results if result[0] != "same"]
    print(f"\n{len(results)} files compared, {len(results) - len(unequal)} same, {len(unequal)} different or missing")
    return 1 if unequal else 0


if __name__ == "__main__":
    sys.exit(main())
