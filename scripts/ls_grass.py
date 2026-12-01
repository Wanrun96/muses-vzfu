# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# LS factor (USLE) and slope length from DMR 10 m – GRASS r.watershed.
# Runs inside GRASS (run.py step "ls"):  grass85.bat --tmp-project EPSG:5514 --exec python scripts/ls_grass.py
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from site_cfg import RAST
import grass.script as gs
R = RAST
gs.run_command("r.in.gdal", input=os.path.join(R, "dmr_10m.tif"), output="dmr", overwrite=True)
gs.run_command("g.region", raster="dmr")
gs.run_command("r.watershed", elevation="dmr", threshold=50, max_slope_length=2000, flags="s", length_slope="ls", slope_steepness="sf", overwrite=True)
gs.run_command("r.out.gdal", input="ls", output=os.path.join(R, "dlzka_svahu.tif"), format="GTiff", overwrite=True)
gs.run_command("r.out.gdal", input="sf", output=os.path.join(R, "S_factor.tif"), format="GTiff", overwrite=True)
print(gs.read_command("r.univar", map="ls", flags="g"))
