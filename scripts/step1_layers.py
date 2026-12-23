# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Chránené územia a zlúčenie plôch VM 1 podľa kategórií využitia.
from common import *
from build_helpers import add_feature
from source_catalog import read_collection
from pathlib import Path
obv = next(gpkg_layer("obvod").getFeatures()).geometry()
source = Path(RAW) / "wms-ps_ProtectedSite.geojson"
features = read_collection(source)
ps = QgsVectorLayer(str(source), "ps", "ogr")
if features and (not ps.isValid() or ps.featureCount() != len(features)):
    raise RuntimeError("Cannot read protected sites")
psl = QgsVectorLayer("MultiPolygon?crs=EPSG:5514&field=nazov:string&field=kategoria:string&field=v_obvode:int&field=vymera_ha:double&field=vzdialenost_m:double", "chranene", "memory")
for f in ps.getFeatures():
    g = f.geometry().makeValid()
    add_feature(psl, g, [f["SITENAME"], f["kategoria"], int(g.intersects(obv)), g.area() / 1e4, g.distance(obv)])
if psl.featureCount() != len(features):
    raise RuntimeError("Protected site geometry lost")
save(psl, "chranene")
for f in sorted(psl.getFeatures(), key=lambda f: f["vzdialenost_m"]):
    print("%-40s %-30s in=%d dist=%.0f m" % (f["nazov"], f["kategoria"], f["v_obvode"], f["vzdialenost_m"]))
vm1d = processing.run("native:dissolve", {"INPUT": gpkg_layer("vm1_raw"), "FIELD": ["kod"], "OUTPUT": "memory:"})["OUTPUT"]
save(vm1d, "vm1")
