# SPDX-License-Identifier: GPL-3.0-only
"""Create review-only projects beside B_UM-7 exports, never replace an existing project or hand edits."""
from pathlib import Path
import os
import sys
import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
from history_review import TYPES  # noqa: E402


def make_project(root, name):
    from osgeo import ogr, osr
    from qgis.core import (Qgis, QgsCategorizedSymbolRenderer, QgsEditorWidgetSetup, QgsFillSymbol,
                           QgsProject, QgsRasterLayer, QgsRendererCategory, QgsSingleSymbolRenderer,
                           QgsVectorLayer, QgsReferencedRectangle)
    cfg = yaml.safe_load((REPO / "sites" / (name + ".yaml")).read_text(encoding="utf-8-sig"))
    folder = root / name
    data = folder / "data"
    edits = data / "hist_overene.gpkg"
    gpkg = data / (name + ".gpkg")
    project = QgsProject()
    qgz = folder / "kontrola_B_UM_7.qgz"
    if qgz.exists():
        raise FileExistsError(qgz)
    if not edits.exists():
        crs = osr.SpatialReference()
        crs.ImportFromEPSG(5514)
        db = ogr.GetDriverByName("GPKG").CreateDataSource(str(edits))
        layer = db.CreateLayer("hist_overene", crs, ogr.wkbMultiPolygon)
        for key in ("kat", "zdroj"):
            field = ogr.FieldDefn(key, ogr.OFTString)
            field.SetNullable(False)
            if layer.CreateField(field):
                raise ValueError(f"{name}: {key}")
        layer = db = None
    scan = QgsRasterLayer(str(data / "raster/hist_podklad.vrt"), "III. vojenské mapovanie")
    auto = QgsVectorLayer(str(gpkg) + "|layername=hist_vyuzitie", "Výsledok B_UM-7", "ogr")
    border = QgsVectorLayer(str(gpkg) + "|layername=obvod", "Obvod", "ogr")
    hand = QgsVectorLayer(str(edits) + "|layername=hist_overene", "Ručné opravy · kat a zdroj", "ogr")
    for layer in (scan, auto, border, hand):
        if not layer.isValid() or layer.crs().authid() != "EPSG:5514":
            raise ValueError(f"{name}: {layer.name()}")
    border.setReadOnly(True)
    auto.setReadOnly(True)
    def fill(color, outline, width):
        return QgsFillSymbol.createSimple({"color": color, "outline_color": outline, "outline_width": str(width)})
    border.setRenderer(QgsSingleSymbolRenderer(fill("0,0,0,0", "#b90021", .5)))
    hand.setRenderer(QgsSingleSymbolRenderer(fill("240,134,0,80", "#c95700", .5)))
    hand.setEditorWidgetSetup(hand.fields().indexOf("kat"),
                              QgsEditorWidgetSetup("ValueMap", {"map": [{key: key} for key in TYPES]}))
    categories = [QgsRendererCategory(key, fill(color, color, .1), key) for key, color in zip(
        TYPES, ("#26743a", "#9dca4d", "#f7e291", "#2587bc", "#b57f67", "#975eab"))]
    auto.setRenderer(QgsCategorizedSymbolRenderer("kat", categories))
    auto.setOpacity(.38)
    project.setTitle(f"{cfg['ku']['nazov']} · kontrola B_UM-7")
    project.setCrs(border.crs())
    project.setFilePathStorage(Qgis.FilePathType.Relative)
    for layer in (scan, auto, border, hand):
        project.addMapLayer(layer)
    box = border.extent()
    box.scale(1.12)
    project.viewSettings().setDefaultViewExtent(QgsReferencedRectangle(box, border.crs()))
    if not project.write(str(qgz)):
        raise RuntimeError(project.error())
    project.clear()
    if not project.read(str(qgz)) or len(project.mapLayers()) != 4:
        raise ValueError(f"Cannot reopen {name}")
    if not all(layer.isValid() for layer in project.mapLayers().values()):
        raise ValueError(f"Missing layers for {name}")
    project.clear()


def main():
    from qgis.core import QgsApplication
    app = QgsApplication([], False)
    app.setPrefixPath(os.environ["QGIS_PREFIX_PATH"], True)
    app.initQgis()
    try:
        root = Path(sys.argv[1]).resolve(strict=True)
        for name in (sys.argv[2:] or (REPO / "sites/t_order.txt").read_text().split()):
            if Path(name).name != name or not name.startswith("t_"):
                raise ValueError(name)
            make_project(root, name)
            print("OK", name, flush=True)
    finally:
        app.exitQgis()


if __name__ == "__main__":
    main()
