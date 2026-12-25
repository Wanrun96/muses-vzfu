# SPDX-License-Identifier: GPL-3.0-only
"""Local, generalised GKÚ district coverage for the A_UM-1 and B_UM-1 inset."""
from pathlib import Path

from layout_engine.styling.symbols import fill_sym, marker_sym, single
from qgis.core import QgsFeature, QgsGeometry, QgsVectorLayer

DATA = Path(__file__).with_suffix(".geojson")
CREDIT = "Prehľad SR: GKÚ Bratislava, ZBGIS 31.12.2024 a 30.6.2026 (úprava, CC BY 4.0)."


def _polygons(name, kind, expected):
    layer = QgsVectorLayer(str(DATA), name, "ogr")
    if (not layer.isValid() or layer.crs().authid() != "EPSG:5514"
            or not layer.setSubsetString(f"\"kind\" = '{kind}'")
            or layer.featureCount() != expected or layer.extent().isEmpty()):
        raise RuntimeError(f"Chýba alebo je poškodená prehľadová mapa SR ({name}): {DATA}")
    return layer


def slovakia_inset(center):
    """Return layers in drawing order and a padded extent in S-JTSK."""
    districts = _polygons("Okresy", "okres", 79)
    single(districts, fill_sym("#e2efee", "#87a5ac", 0.09))
    outline = _polygons("Slovensko", "sr", 1)
    single(outline, fill_sym("#ffffff", "#284d60", 0.25, alpha=0))

    point = QgsVectorLayer("Point?crs=EPSG:5514", "Poloha obvodu PPÚ", "memory")
    feature = QgsFeature()
    feature.setGeometry(QgsGeometry.fromPointXY(center))
    point.dataProvider().addFeatures([feature])
    star = marker_sym("#db241c", 3.8, "star", "#ffffff")
    star.symbolLayer(0).setStrokeWidth(0.16)
    single(point, star)
    extent = outline.extent()
    extent.grow(18000)
    return {"layers": [point, outline, districts], "extent": extent}
