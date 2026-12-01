# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Chránené územia a zlúčenie plôch VM 1 podľa kategórií využitia.
from common import *
obv = next(gpkg_layer("obvod").getFeatures()).geometry()
ps = QgsVectorLayer(os.path.join(RAW, "wms-ps_ProtectedSite.geojson"), "ps", "ogr")
psl = QgsVectorLayer("MultiPolygon?crs=EPSG:5514&field=nazov:string&field=kategoria:string&field=v_obvode:int&field=vymera_ha:double&field=vzdialenost_m:double", "chranene", "memory")
for f in ps.getFeatures():
    g = f.geometry(); q = QgsFeature(psl.fields()); q.setGeometry(g)
    q.setAttributes([f["SITENAME"], f["kategoria"], int(g.intersects(obv)), g.area() / 1e4, g.distance(obv)]); psl.dataProvider().addFeatures([q])
save(psl, "chranene")
for f in sorted(psl.getFeatures(), key=lambda f: f["vzdialenost_m"]):
    print("%-40s %-30s in=%d dist=%.0f m" % (f["nazov"], f["kategoria"], f["v_obvode"], f["vzdialenost_m"]))
vm1d = processing.run("native:dissolve", {"INPUT": gpkg_layer("vm1_raw"), "FIELD": ["kod"], "OUTPUT": "memory:"})["OUTPUT"]
save(vm1d, "vm1")
