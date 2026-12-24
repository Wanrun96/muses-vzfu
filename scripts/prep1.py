# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Import vstupných vrstiev GeoJSON a údajov OSM do GeoPackage.
from common import *

from pathlib import Path
from qgis.PyQt.QtCore import QVariant
from prep_base import import_base
from source_catalog import GROUPS, LAYERS, read_collection
from run_checks import write_json

# Validate every response before replacing layers in a previous project.
fields = {
    "bpej": "BPEJ TPK Skupina Podne_typy Popis_Zrnitost Popis_Klima",
    "lpis": "KULTURA_SK", "veterna_erozia": "Erozia BPEJ",
    "geologia50": "in_tl popis utv", "igr50": "rajon_symb rajon_nazo",
    "hgr": "hgr utp",
}
required = GROUPS["geology"] if WITHOUT_VUPOP else LAYERS
counts = {n: len(read_collection(Path(RAW) / f"{n}.geojson")) for n in required}
for n, count in counts.items():
    expected = fields.get(n, "").split()
    if count:
        source = QgsVectorLayer(os.path.join(RAW, n + ".geojson"), n, "ogr")
        if not source.isValid() or source.featureCount() != count:
            raise RuntimeError(f"{n}: invalid source or feature count")
        missing = [key for key in expected if source.fields().lookupField(key) < 0]
        if missing:
            raise ValueError(f"{n}: missing attributes {missing}")
        layer = processing.run("native:fixgeometries", {"INPUT": source, "OUTPUT": "memory:"})["OUTPUT"]
        if layer.featureCount() != count or any(not f.hasGeometry() or f.geometry().isEmpty()
                                               for f in layer.getFeatures()):
            raise RuntimeError(f"{n}: features lost during geometry repair")
    else:
        # Only a successful query may return an empty layer. Clear old data on rerun.
        geom = "MultiLineString" if n == "geologia50_linie" else "MultiPolygon"
        layer = QgsVectorLayer(geom + "?crs=EPSG:5514", n, "memory")
        layer.dataProvider().addAttributes([
            QgsField(key, QVariant.Int if key in ("Skupina", "Erozia") else QVariant.String)
            for key in expected
        ])
        layer.updateFields()
        print(f"{n}: empty FeatureCollection from service")
    layer.setCrs(CRS)
    save(layer, n)
write_json(Path(GPKG).with_name("source_qa.json"), counts)

if not WITHOUT_VUPOP:
    import_base()
else:
    # The independent preview has already imported the fresh cadastre and OSM.
    for key in ("obvod", "katastre", "osm_water_l", "osm_landuse", "osm_roads", "chranene"):
        gpkg_layer(key)
