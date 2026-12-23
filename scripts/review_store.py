# SPDX-License-Identifier: GPL-3.0-only
"""Retain specialist decisions separately from recalculated features."""
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import uuid

from qgis.core import (
    Qgis, QgsFeature, QgsGeometry, QgsProject, QgsVectorFileWriter, QgsVectorLayer,
)

REVIEWABLE = {"biocentra", "biokoridory", "interakcne", "opatrenia", "hony", "cesty_navrh"}


def signature(geometry):
    canonical = QgsGeometry(geometry)
    canonical.normalize()
    return hashlib.sha256(bytes(canonical.asWkb())).hexdigest()


def open_layer(path, name):
    return QgsVectorLayer(f"{path}|layername={name}", name, "ogr")


def record(path, layer, selected, note):
    """Create editable copies of explicitly selected objects, each with a persistent UUID."""
    key = layer.customProperty("muses/source")
    if key not in REVIEWABLE or not selected or not note.strip() or layer.crs().authid() != "EPSG:5514":
        raise ValueError("Vyberte návrhový prvok a uveďte dôvod rozhodnutia.")
    kind = "MultiLineString" if layer.geometryType() == Qgis.GeometryType.Line else "MultiPolygon"
    target = open_layer(path, key) if path.is_file() else None
    if not target or not target.isValid():
        fields = "&".join("field=" + field + ":string" for field in
                          ("uid", "kod", "zdroj", "datum_utc", "poznamka", "odtlacok"))
        source = QgsVectorLayer(f"{kind}?crs=EPSG:5514&{fields}", key, "memory")
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName = "GPKG"
        options.layerName = key
        if path.exists():
            from osgeo import ogr
            db = ogr.Open(str(path))
            if db is None or db.GetLayerByName(key) is not None:
                raise RuntimeError(f"Nedá sa otvoriť existujúca vrstva {path} / {key}")
            db = None
            options.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteLayer
        result = QgsVectorFileWriter.writeAsVectorFormatV3(
            source, str(path), QgsProject.instance().transformContext(), options
        )
        if result[0] != QgsVectorFileWriter.NoError:
            raise RuntimeError(str(result))
        target = open_layer(path, key)
    if not target.isValid() or not target.startEditing():
        raise RuntimeError(f"Nedá sa upraviť {path} / {key}")
    try:
        for original in selected:
            shape = original.geometry()
            if shape.isEmpty() or not shape.isGeosValid():
                raise ValueError("Neplatná geometria")
            if not shape.isMultipart() and not shape.convertToMultiType():
                raise ValueError("Nedá sa uložiť geometria")
            feature = QgsFeature(target.fields())
            feature.setGeometry(shape)
            feature["uid"] = str(uuid.uuid4())
            feature["kod"] = str(original["kod"] or "")
            feature["zdroj"] = key
            feature["datum_utc"] = datetime.now(timezone.utc).isoformat()
            feature["poznamka"] = note
            feature["odtlacok"] = signature(shape)
            if not target.addFeature(feature):
                raise RuntimeError("Neúspešný zápis prvku")
        if not target.commitChanges():
            raise RuntimeError(str(target.commitErrors()))
    except Exception:
        target.rollBack()
        raise
    return target


def compare(work, gpkg):
    """Report changed automatic and manual variants without merging by mutable feature IDs."""
    path = Path(work) / "data/posudene.gpkg"
    if not path.exists():
        return []
    from osgeo import ogr
    db = ogr.Open(str(path))
    changes = []
    for item in db:
        key = item.GetName()
        if key not in REVIEWABLE:
            continue
        candidates = open_layer(gpkg, key)
        signatures = {}
        for feature in candidates.getFeatures():
            signatures.setdefault(str(feature["kod"] or ""), set()).add(signature(feature.geometry()))
        saved = open_layer(path, key)
        for feature in saved.getFeatures():
            current = signatures.get(str(feature["kod"] or ""), set())
            base = feature["odtlacok"]
            changes.append(dict(
                uid=feature["uid"], layer=key, fid=feature.id(), code=str(feature["kod"] or ""),
                automatic_changed=base not in current,
                manual_changed=signature(feature.geometry()) != base,
                note=str(feature["poznamka"] or ""),
            ))
    return changes
