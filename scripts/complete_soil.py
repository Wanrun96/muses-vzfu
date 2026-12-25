# SPDX-License-Identifier: GPL-3.0-only
"""Complete a staged VÚPOP working copy without redesigning roads or field boundaries."""
import json
import os
from pathlib import Path

from build_design import steep_arable_land
from build_helpers import add_feature
from build_vzfu import (
    RoadNetwork,
    assign_hon_functions,
    build_land_type_balance,
    build_soil_layers,
    vm1_union,
)
from common import GPKG, WITHOUT_VUPOP, gpkg_layer
from prep1 import import_layers
from qgis.core import QgsGeometry, QgsVectorLayer
from run_checks import write_json
from source_catalog import GROUPS


def append_op6(arable: QgsGeometry) -> None:
    """Apply the standard OP 6 rule to the existing VM 1 and leave OP 1–5 intact."""
    layer = gpkg_layer("opatrenia")
    if any(f["kod"] == "OP 6" for f in layer.getFeatures()):
        raise ValueError("OP 6 already exists in the working project")
    geometry = steep_arable_land(arable)
    if geometry.lastError():
        raise ValueError(geometry.lastError())
    if geometry.isEmpty():
        return
    attributes = {
        "kod": "OP 6",
        "typ": "zatrávnenie ornej pôdy na svahoch > 12° (5. číslica BPEJ 6 – 9)",
        "vymera_ha": geometry.area() / 1e4,
    }
    # The stored layer includes a provider-managed FID in addition to the design fields.
    add_feature(layer, geometry, [attributes.get(field.name()) for field in layer.fields()])
    if not any(f["kod"] == "OP 6" for f in layer.getFeatures()):
        raise RuntimeError("OP 6 was not saved")


def classify_existing_fields() -> QgsVectorLayer:
    """Reuse the original classification rules, retaining the exact IDs and polygons."""
    fields = sorted(gpkg_layer("hony").getFeatures(), key=lambda feature: feature.id())
    if any(f["funkcia"] != "neurčená" for f in fields):
        raise ValueError("Expected unclassified field blocks")
    polygons = [f.geometry() for f in fields]
    # assign_hon_functions recognises isolated pieces by object identity.
    isolated = [polygon for f, polygon in zip(fields, polygons) if f["kod"].startswith("Z ")]
    classified = assign_hon_functions(polygons, isolated)
    stored = sorted(gpkg_layer("hony").getFeatures(), key=lambda feature: feature.id())
    if len(fields) != len(stored):
        raise ValueError("Field count changed during soil classification")
    for before, after in zip(fields, stored):
        if (before.id() != after.id() or before["kod"] != after["kod"]
                or before["vymera_ha"] != after["vymera_ha"]
                or before.geometry().asWkb() != after.geometry().asWkb()):
            raise ValueError(f"Field identity or geometry changed: {before['kod']}")
    return classified


def main() -> None:
    if os.environ.get("KP_COMPLETE_VUPOP") != "1" or WITHOUT_VUPOP:
        raise ValueError("Soil completion requires a staged project with VÚPOP enabled")
    qa = Path(GPKG).with_name("source_qa.json")
    counts = json.loads(qa.read_text(encoding="utf-8-sig"))
    counts.update(import_layers(GROUPS["vupop"]))
    obvod = next(gpkg_layer("obvod").getFeatures()).geometry()
    build_soil_layers(obvod)
    arable = vm1_union(1).intersection(obvod)
    append_op6(arable)
    hony = classify_existing_fields()
    # The balance uses only existing road geometries, widths and construction status.
    roads = RoadNetwork(gpkg_layer("cesty_navrh"), QgsGeometry(), QgsGeometry())
    build_land_type_balance(roads, hony, arable)
    write_json(qa, counts)


if __name__ == "__main__":
    main()
