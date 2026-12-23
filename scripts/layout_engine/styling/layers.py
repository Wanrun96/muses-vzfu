# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Layer loading from the site GeoPackages and WMS services."""

from __future__ import annotations

from typing import Callable, List, Optional

from qgis.core import (
    QgsFeatureRequest,
    QgsFillSymbol,
    QgsRasterLayer,
    QgsSingleSymbolRenderer,
    QgsVectorLayer,
)

from .labels import label
from .symbols import fill_sym, single

BOUNDARY_COLOR = "#e00000"


class LayerSource:
    """Loads named layers from the site GeoPackage, falling back to the ZBGIS one."""

    def __init__(self, gpkg: str, fallback_gpkg: str) -> None:
        self.gpkg = gpkg
        self.fallback_gpkg = fallback_gpkg

    def vector(
        self, name: str, alias: Optional[str] = None, subset: Optional[str] = None
    ) -> QgsVectorLayer:
        """Valid layers are copied into memory to limit open GeoPackage handles."""
        layer = QgsVectorLayer(self.gpkg + "|layername=" + name, alias or name, "ogr")
        if not layer.isValid():
            layer = QgsVectorLayer(
                self.fallback_gpkg + "|layername=" + name, alias or name, "ogr"
            )
        if subset:
            layer.setSubsetString(subset)
        if layer.isValid():
            memory_layer = layer.materialize(QgsFeatureRequest())
            memory_layer.setName(alias or name)
            return memory_layer
        return layer


def wms(
    url: str,
    layers: str,
    name: str,
    fmt: str = "image/png",
    crs: str = "EPSG:5514",
    opacity: float = 1.0,
) -> QgsRasterLayer:
    uri = "crs=%s&format=%s&layers=%s&styles=&url=%s&dpiMode=7" % (
        crs,
        fmt,
        layers,
        url,
    )
    layer = QgsRasterLayer(uri, name, "wms")
    if layer.isValid():
        layer.renderer().setOpacity(opacity)
    return layer


def _boundary_outline() -> QgsFillSymbol:
    return QgsFillSymbol.createSimple(
        {"color": "0,0,0,0", "outline_color": BOUNDARY_COLOR, "outline_width": "0.8"}
    )


def _area_ha(layer: QgsVectorLayer) -> float:
    return sum(feature.geometry().area() for feature in layer.getFeatures()) / 1e4


def build_obvod_layers(
    source: LayerSource,
    municipality: str,
    format_number: Callable[..., str],
) -> List[QgsVectorLayer]:
    """Study-area boundary, excluded territory and detached parts (top first)."""
    boundary = source.vector("obvod", "Hranica obvodu PPÚ")
    boundary.setRenderer(QgsSingleSymbolRenderer(_boundary_outline()))
    excluded = source.vector("vylucene", "x")
    excluded_ha = _area_ha(excluded)
    excluded.setName(
        "Územie vylúčené z obvodu PPÚ (intravilán a enklávy, %s ha)"
        % format_number(excluded_ha)
    )
    single(excluded, fill_sym("#ffffff", BOUNDARY_COLOR, 0.3))
    label(
        excluded,
        "if($area > 200000, '%s', '')" % municipality.replace("'", "''"),
        8,
        "#555555",
        True,
        bold=True,
    )
    parts = source.vector("obvod_cast", "x")
    parts.setName(
        "Samostatná časť obvodu PPÚ (%s ha)" % format_number(_area_ha(parts), 2)
    )
    parts.setRenderer(QgsSingleSymbolRenderer(_boundary_outline()))
    label(parts, "'časť obvodu PPÚ'", 6.5, "#b00000", True, italic=True)
    layers = (
        [parts, boundary, excluded] if parts.featureCount() else [boundary, excluded]
    )
    # nothing excluded (shown as "0,0 ha" before 12/2026): no legend item for it
    return [layer for layer in layers if layer is not excluded or excluded_ha >= 0.05]
