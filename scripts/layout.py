# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Compatibility facade of the common A3 layout for all MÚSES and VZFU maps.

The implementation lives in the ``layout_engine`` package. Map scripts use
``from layout import *`` and rely on this module's namespace also carrying
everything from ``common`` (site settings, PyQGIS classes, ``processing``),
as it did before the refactoring; that wildcard re-export is the one
deliberate exception to explicit imports. New code should import from
``layout_engine`` directly.
"""

import os
import textwrap  # noqa: F401  (historical re-export)

from common import *  # noqa: F401,F403  (historical namespace contract)
from common import GPKG, KU, OUT, ZBGIS_GPKG, cfg, fnum
from qgis.PyQt.QtCore import QPointF, QSizeF, Qt  # noqa: F401
from qgis.PyQt.QtGui import QColor, QFont, QFontDatabase, QFontMetrics  # noqa: F401

from layout_engine.sheet import (  # noqa: F401
    PART_A,
    PART_C,
    VZFU_HEAD,
    Sheet,
    clear_sheet_overrides,
    queue_sheet_overrides,
)
from layout_engine.styling.labels import label  # noqa: F401
from layout_engine.styling.layers import LayerSource, build_obvod_layers, wms  # noqa: F401
from layout_engine.styling.symbols import (  # noqa: F401
    categorized,
    col,
    fill_sym,
    line_sym,
    marker_sym,
    single,
)
from layout_engine.text import wrap_legend_label as wrap  # noqa: F401


def require_slovak_font():
    """Reject headless runs that would render square placeholders for letters."""
    sample = "MÚSES Žilina ľščťžýáíéôäň ĽŠČŤŽÝÁÍÉÔÄŇ 0123456789"

    def supported():
        metrics = QFontMetrics(QFont("Arial", 10))
        return all(metrics.inFont(character) for character in sample)

    if not supported() and os.name == "nt":
        folder = os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts")
        for file in ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"):
            QFontDatabase.addApplicationFont(os.path.join(folder, file))
    if not supported():
        raise RuntimeError("Qt has no font for Slovak text. Check QT_QPA_FONTDIR.")


require_slovak_font()

KU_KOD = KU["kod"]
# Fixed geometry of the legacy template (see layout_engine.templates.side_panel).
PAGE_W, PAGE_H = 420, 297
MAP_X, MAP_Y, MAP_W, MAP_H = 10, 10, 285, 277
RIGHT_X = 300
RIGHT_W = 110

_LAYER_SOURCE = LayerSource(GPKG, ZBGIS_GPKG)


def vlayer(name, alias=None, subset=None):
    """Layer ``name`` from the site GeoPackage (ZBGIS GeoPackage as fallback)."""
    return _LAYER_SOURCE.vector(name, alias, subset)


def obvod_layers():
    """Study-area boundary, excluded territory and detached parts, styled."""
    layers = build_obvod_layers(_LAYER_SOURCE, KU["obec"], fnum)
    if not cfg("obvod_shp"):
        for layer in layers:
            if layer.name() == "Hranica obvodu PPÚ":
                layer.setName("Odvodená hranica obvodu PPÚ")
    return layers


os.makedirs(os.path.join(OUT, "nahlad"), exist_ok=True)
