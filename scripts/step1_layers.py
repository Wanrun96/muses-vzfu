# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Chránené územia a zlúčenie plôch VM 1 podľa kategórií využitia.
from common import *
from prep_base import import_protected
from pathlib import Path
from osgeo import gdal
from vm1_grid import check_areas, counts
from run_checks import write_json

import_protected()
vm1d = processing.run("native:dissolve", {"INPUT": gpkg_layer("vm1_raw"), "FIELD": ["kod"], "OUTPUT": "memory:"})["OUTPUT"]
save(vm1d, "vm1")
grid = gdal.Open(os.path.join(RAST, "vm1_landuse.tif"))
cells = counts(grid.ReadAsArray(), 19)
areas = check_areas(cells, ((f["kod"], f.geometry().area()) for f in gpkg_layer("vm1").getFeatures()))
write_json(Path(TAB) / "vm1_qa.json", dict(cells=cells.tolist(), area_m2=areas, passed=True))
