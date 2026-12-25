# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# LS factor (USLE) and slope length from DMR 10 m – GRASS r.watershed.
# Runs inside GRASS (run.py step "ls"):  grass85.bat --tmp-project EPSG:5514 --exec python scripts/ls_grass.py
import os, sys
from osgeo import gdal
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from site_cfg import RAST
import grass.script as gs
# Windows GRASS modules can transliterate accents in absolute command arguments.
# This script runs in its own process. Pass only ASCII filenames to the modules.
os.chdir(RAST)
gs.run_command("r.in.gdal", input="dmr_10m.tif", output="dmr", overwrite=True)
gs.run_command("g.region", raster="dmr")
gs.run_command("r.watershed", elevation="dmr", threshold=50, max_slope_length=2000, flags="s", length_slope="ls", slope_steepness="sf", overwrite=True)
ls_path = "dlzka_svahu.tif"
# LS and S are Float64 rasters. GTiff stores colour tables only for Byte/UInt16
# bands, so GRASS's default colour table would fail with "ERROR 6: SetColorTable()".
# Flag "c" skips the colour table; pixel values, grid, CRS and NoData stay the same.
gs.run_command("r.out.gdal", input="ls", output=ls_path, format="GTiff", flags="c", overwrite=True)
gs.run_command("r.out.gdal", input="sf", output="S_factor.tif", format="GTiff", flags="c", overwrite=True)
ls_ds = gdal.Open(ls_path)
if ls_ds is None:
    raise RuntimeError("GRASS did not produce " + ls_path)
stats = ls_ds.GetRasterBand(1).ComputeStatistics(False)
if stats is None:
    raise RuntimeError("Could not calculate LS raster statistics")
print("LS min/max/mean/stddev", stats)
