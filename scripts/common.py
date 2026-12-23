# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# QGIS bez grafického rozhrania + nastavenia územia. Skripty pipeline robia `from common import *`.
import os, sys
from site_cfg import *          # SITE, cfg(), ROOT, RAW, RAST, GPKG, OUT, TAB, SRC_OBVOD, EXT, BBOX, DMR_EXT, text(), fnum(), qgis_paths()

QGIS_PREFIX, QGIS_PLUGINS = qgis_paths()
# Koreň inštalácie QGIS (vo Windows <root>\apps\qgis = QGIS_PREFIX); používa ho layout_engine.runtime (severka).
QGIS = os.path.dirname(os.path.dirname(QGIS_PREFIX)) if os.path.normcase(QGIS_PREFIX).endswith(os.path.join("apps", "qgis")) else QGIS_PREFIX

from qgis.core import *
QgsApplication.setPrefixPath(QGIS_PREFIX, True)
_app = QgsApplication([], False)
_app.initQgis()
import atexit
atexit.register(_app.exitQgis)   # bez exitQgis() QGIS na Linuxe pri skončení padá (návratový kód -11)
sys.path.append(QGIS_PLUGINS)
import processing
from processing.core.Processing import Processing
Processing.initialize()
CRS = QgsCoordinateReferenceSystem("EPSG:5514")
QgsProject.instance().setCrs(CRS)


def gpkg_layer(name):
    l = QgsVectorLayer(GPKG + "|layername=" + name, name, "ogr")
    if not l.isValid():
        raise RuntimeError("missing layer " + name)
    return l


def raster_mask_layer(name="obvod"):
    """Mask layer for gdal:cliprasterbymasklayer. GDAL checks the cutline after converting it to pixel
    coordinates; near-touching vertices of a valid obvod then become a self-intersection and the clip
    comes out empty (Žolná, Pečovská Nová Ves). Simplifying by 1 m keeps the area and avoids that."""
    from build_helpers import add_feature
    src = gpkg_layer(name)
    mask = QgsVectorLayer("MultiPolygon?crs=" + src.crs().authid(), name + "_mask", "memory")
    for f in src.getFeatures():
        g = f.geometry().simplify(1.0).makeValid()
        if g.isEmpty() or g.area() <= 0:
            raise ValueError(f"{name}: mask geometry lost during simplification")
        add_feature(mask, g, [])
    if not mask.featureCount() or mask.featureCount() != src.featureCount():
        raise RuntimeError(f"{name}: incomplete raster cutline")
    return mask


def save(layer_or_path, name, overwrite=True):
    o = QgsVectorFileWriter.SaveVectorOptions()
    o.driverName = "GPKG"; o.layerName = name
    o.actionOnExistingFile = (QgsVectorFileWriter.CreateOrOverwriteLayer if os.path.exists(GPKG)
                              else QgsVectorFileWriter.CreateOrOverwriteFile)
    lyr = layer_or_path if isinstance(layer_or_path, QgsVectorLayer) else QgsVectorLayer(layer_or_path, name, "ogr")
    err = QgsVectorFileWriter.writeAsVectorFormatV3(lyr, GPKG, QgsProject.instance().transformContext(), o)
    if err[0] != 0:
        raise RuntimeError(str(err))
    expected = lyr.featureCount()
    stored = gpkg_layer(name).featureCount()
    if expected >= 0 and expected != stored:
        raise RuntimeError(f"{name}: wrote {stored} of {expected} features")
    print("saved", name, stored)
