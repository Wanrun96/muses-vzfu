# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# QGIS bez grafického rozhrania + nastavenia územia. Skripty pipeline robia `from common import *`.
import os, sys
from site_cfg import *          # SITE, cfg(), ROOT, RAW, RAST, GPKG, OUT, TAB, SRC_OBVOD, EXT, BBOX, DMR_EXT, text(), fnum(), qgis_paths()

QGIS_PREFIX, QGIS_PLUGINS = qgis_paths()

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


def save(layer_or_path, name, overwrite=True):
    o = QgsVectorFileWriter.SaveVectorOptions()
    o.driverName = "GPKG"; o.layerName = name
    o.actionOnExistingFile = (QgsVectorFileWriter.CreateOrOverwriteLayer if os.path.exists(GPKG)
                              else QgsVectorFileWriter.CreateOrOverwriteFile)
    lyr = layer_or_path if isinstance(layer_or_path, QgsVectorLayer) else QgsVectorLayer(layer_or_path, name, "ogr")
    err = QgsVectorFileWriter.writeAsVectorFormatV3(lyr, GPKG, QgsProject.instance().transformContext(), o)
    if err[0] != 0:
        raise RuntimeError(str(err))
    print("saved", name, lyr.featureCount())
