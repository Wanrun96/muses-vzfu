# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Import vstupných vrstiev GeoJSON a údajov OSM do GeoPackage.
import json
from collections.abc import Iterable
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from common import (
    CRS,
    GPKG,
    RAW,
    TERRAIN_WITHOUT_VUPOP,
    WITHOUT_VUPOP,
    gpkg_layer,
    processing,
    save,
)
from prep_base import import_base
from qgis.core import QgsField, QgsVectorLayer
from qgis.PyQt.QtCore import QVariant
from run_checks import write_json
from source_catalog import GROUPS, LAYERS, distinct_lines, read_collection

fields = {
    "bpej": "BPEJ TPK Skupina Podne_typy Popis_Zrnitost Popis_Klima",
    "lpis": "KULTURA_SK", "veterna_erozia": "Erozia BPEJ",
    "geologia50": "in_tl popis utv", "igr50": "rajon_symb rajon_nazo",
    "hgr": "hgr utp",
}


@contextmanager
def _source_path(name, count):
    """Deduplicate identical geology lines before OGR assigns new feature IDs.

    Never modify a downloaded file or its checksum. Preserve all collection metadata.
    """
    path = Path(RAW) / f"{name}.geojson"
    if name != "geologia50_linie" or not count:
        yield str(path), count
        return
    data = json.loads(path.read_bytes())
    unique = distinct_lines(data["features"])
    if len(unique) == count:
        yield str(path), count
        return
    from osgeo import gdal

    print(f"{name}: {count} prvkov zo služby, vynechané úplné duplicity – {count - len(unique)}")
    data["features"] = unique
    temporary = f"/vsimem/{uuid4().hex}.geojson"
    gdal.FileFromMemBuffer(temporary, json.dumps(data, ensure_ascii=False).encode("utf-8"))
    try:
        yield temporary, len(unique)
    finally:
        gdal.Unlink(temporary)


def _import_layer(n: str, count: int, path: str) -> None:
    expected = fields.get(n, "").split()
    if count:
        source = QgsVectorLayer(path, n, "ogr")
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


def import_layers(required: Iterable[str]) -> dict[str, int]:
    """Validate all responses before replacing only the requested source layers."""
    counts = {n: len(read_collection(Path(RAW) / f"{n}.geojson")) for n in required}
    for name, count in counts.items():
        with _source_path(name, count) as (path, imported):
            _import_layer(name, imported, path)
            counts[name] = imported
    return counts


def main() -> None:
    counts = import_layers(GROUPS["geology"] if WITHOUT_VUPOP else LAYERS)
    write_json(Path(GPKG).with_name("source_qa.json"), counts)
    if not TERRAIN_WITHOUT_VUPOP:
        import_base()
    else:
        # The independent preview has already imported the fresh cadastre and OSM.
        for key in ("obvod", "katastre", "osm_water_l", "osm_landuse", "osm_roads", "chranene"):
            gpkg_layer(key)


if __name__ == "__main__":
    main()
