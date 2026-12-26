# SPDX-License-Identifier: GPL-3.0-only
"""B_UM-7 coverage and map annotations, including results from older projects."""
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
from xml.etree import ElementTree as ET


def unknown_class(name):
    # Older GeoPackages store the explanation in the category name.
    return name.startswith("nerozpoznané")


def amount(value):
    """Keep small positive areas distinguishable from a measured zero."""
    return "< 0,1" if 0 < value < 0.05 else f"{value:.1f}".replace(".", ",")


def share(value):
    return "> 99,9" if 99.95 <= value < 100 else amount(value)


def coverage(areas):
    """Areas are hectares measured from the displayed features, including gaps."""
    total = sum(areas.values())
    if total <= 0:
        raise ValueError("Chýbajú plochy historického využitia.")
    unknown = sum(v for k, v in areas.items() if unknown_class(k))
    return unknown, 100 * (unknown / total)


def incomplete_notes(unknown, percent, current_trees):
    notes = [
        f"Neurčené využitie pôdy na {amount(unknown)} ha ({share(percent)} % obvodu).",
        "Zmeny výmer za celý obvod nemožno spoľahlivo vyčísliť.",
        "Fialové plochy zostali neurčené. Odhady treba overiť na pôvodnej mape.",
    ]
    if current_trees:
        notes.append("Zelený obrys označuje dnešné lesy a NDV.")
    return notes


def meadow_note(fraction):
    if fraction <= 0:
        return "Na B_UM-7 sa na hone nepodarilo rozpoznať lúky ani pasienky."
    return f"Na B_UM-7 sú lúky a pasienky rozpoznané na {share(100 * fraction)} % honu."


@contextmanager
def masked_backdrop(vrt, gpkg):
    """Mask the scan on its native grid for display only.

    An inverted white overlay paints even the empty margins of the sheet.
    The layout engine needs those margins transparent to place the scale
    and north arrow. Keep the saved, portable VRT independent of this mask.
    """
    from osgeo import gdal, ogr

    name = "/vsimem/history_" + uuid4().hex
    mask_name, view = name + ".tif", name + ".vrt"
    try:
        src = gdal.Open(str(vrt))
        db = ogr.Open(str(gpkg))
        boundary = db.GetLayerByName("obvod")
        mask = gdal.GetDriverByName("GTiff").Create(
            mask_name, src.RasterXSize, src.RasterYSize, 1, gdal.GDT_Byte,
            options=["COMPRESS=DEFLATE", "TILED=YES"],
        )
        mask.SetProjection(src.GetProjection())
        mask.SetGeoTransform(src.GetGeoTransform())
        if gdal.RasterizeLayer(mask, [1], boundary, burn_values=[255]) != 0:
            raise RuntimeError("Cannot mask the historical mosaic")
        mask = boundary = db = src = None

        # Relative scan references are relative to the original VRT, not /vsimem.
        tree = ET.parse(vrt)
        for ref in tree.findall(".//SourceFilename"):
            if ref.get("relativeToVRT") == "1":
                ref.text = (Path(vrt).parent / ref.text).resolve().as_posix()
                ref.set("relativeToVRT", "0")
        band = str(len(tree.findall("VRTRasterBand")) + 1)
        alpha = ET.SubElement(tree.getroot(), "VRTRasterBand", dataType="Byte", band=band)
        ET.SubElement(alpha, "ColorInterp").text = "Alpha"
        source = ET.SubElement(alpha, "SimpleSource")
        ET.SubElement(source, "SourceFilename", relativeToVRT="0").text = mask_name
        ET.SubElement(source, "SourceBand").text = "1"
        gdal.FileFromMemBuffer(view, ET.tostring(tree.getroot(), encoding="utf-8"))
        yield view, int(band)
    finally:
        for filename in (view, mask_name):
            if gdal.VSIStatL(filename):
                gdal.Unlink(filename)
