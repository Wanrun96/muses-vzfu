# SPDX-License-Identifier: GPL-3.0-only
"""Self-contained calculation folders. Only the installed plugin supplies executable code."""
from pathlib import Path
import re
import tempfile

import yaml


def validated_boundary(path):
    from osgeo import ogr
    from qgis.core import Qgis, QgsVectorLayer

    path = Path(path).resolve(strict=True)
    if path.suffix.lower() not in (".shp", ".gpkg"):
        raise ValueError("Vyberte SHP alebo GeoPackage.")
    source = ogr.Open(str(path))
    if source is None or source.GetLayerCount() != 1:
        raise ValueError("Súbor musí obsahovať práve jednu vrstvu obvodu.")
    layer = QgsVectorLayer(str(path), "Obvod PPÚ", "ogr")
    if (not layer.isValid() or layer.featureCount() <= 0
            or layer.geometryType() not in (Qgis.GeometryType.Polygon, Qgis.GeometryType.Line)
            or layer.crs().authid() != "EPSG:5514"):
        raise ValueError("Vyžaduje sa neprázdna polygónová alebo líniová vrstva v EPSG:5514.")
    return path


def copy_boundary(path, target):
    """Convert the single source layer, including any SHP sidecars, to a standalone GeoPackage."""
    from osgeo import ogr

    source = ogr.Open(str(validated_boundary(path)))
    dest = ogr.GetDriverByName("GPKG").CreateDataSource(str(target))
    if source is None or dest is None:
        raise OSError("Nepodarilo sa otvoriť alebo uložiť obvod.")
    original = source.GetLayer(0)
    copied = dest.CopyLayer(original, "obvod_ppu")
    if copied is None or copied.GetFeatureCount() != original.GetFeatureCount():
        raise OSError("Kópia obvodu nie je úplná.")


def create_site(config, output_dir, boundary=None):
    """Write relative settings and a boundary in a new, movable directory."""
    parent = Path(output_dir).resolve(strict=True)
    code = str(config["ku"]["kod"])
    if not re.fullmatch(r"[0-9]{6}", code):
        raise ValueError("Kód katastrálneho územia musí mať šesť číslic.")
    base = f"ku_{code}"
    settings = {key: config[key] for key in ("ku", "autor", "datum", "datum_text", "rok")}
    settings["pracovny_priecinok"] = ".."
    with tempfile.TemporaryDirectory(dir=parent, prefix=".muses-") as tmp:
        staging = Path(tmp) / "projekt"
        inputs = staging / "nastavenia"
        inputs.mkdir(parents=True)
        if boundary:
            copy_boundary(boundary, inputs / "obvod.gpkg")
            settings["obvod_shp"] = "obvod.gpkg"
        number = 1
        while True:
            slug = base if number == 1 else f"{base}_{number}"
            root = parent / slug
            if not root.exists():
                break
            number += 1
        name = slug + ".yaml"
        with (inputs / name).open("x", encoding="utf-8") as file:
            yaml.safe_dump(settings, file, allow_unicode=True, sort_keys=False)
        staging.rename(root)
    return root / "nastavenia" / name


def saved_site(directory):
    """Find a calculation by its output folder, even after it was moved or renamed."""
    directory = Path(directory).resolve(strict=True)
    candidates = list((directory / "nastavenia").glob("ku_*.yaml"))
    if len(candidates) == 1:
        return candidates[0]
    # Also recognise a pre-0.2 work/<site> next to the original sites directory.
    legacy = directory.parent.parent / "sites" / (directory.name + ".yaml")
    if directory.parent.name == "work" and legacy.is_file():
        return legacy
    raise ValueError("Vyberte priečinok jedného výpočtu, napríklad ku_828459.")


def read_site(path):
    path = Path(path).resolve(strict=True)
    config = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    if not isinstance(config, dict) or not isinstance(config.get("ku"), dict):
        raise TypeError("Nastavenia územia nie sú platné.")
    root = (path.parent / config.get("pracovny_priecinok", "../work/" + path.stem)).resolve()
    if path.parent.name == "nastavenia":
        if (root != path.parents[1] or "gpkg" in config
                or not re.fullmatch(r"ku_[0-9]{6}(?:_[0-9]+)?", path.stem)
                or config.get("obvod_shp") not in (None, "obvod.gpkg")):
            raise ValueError("Neplatné cesty v nastaveniach výpočtu.")
    elif path.parent.name != "sites" or root != path.parents[1] / "work" / path.stem:
        raise ValueError("Nepodarilo sa overiť pracovný priečinok výpočtu.")
    return config, root
