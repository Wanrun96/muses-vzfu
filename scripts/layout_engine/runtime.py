# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""QGIS wiring of the layout engine.

This is the only package module that reads the pipeline's site globals
(``common``); everything else receives its dependencies explicitly.
"""

from __future__ import annotations

import os
from typing import Any, Optional, Tuple

from qgis.core import QgsApplication, QgsFeatureRequest, QgsGeometry, QgsProject, QgsRectangle

from .engine import EngineSettings, LayoutEngine
from .export.manager import ExportManager
from .export.pdf import write_pdf
from .export.png import write_png
from .models import SiteMetadata
from .rendering.renderer import LayoutRenderer
from .rendering.resources import ProjectResources
from .report import ReportWriter
from .styling.layers import LayerSource

NORTH_ARROW = ("svg", "arrows", "NorthArrow_02.svg")

_DEFAULT_ENGINE: Optional[LayoutEngine] = None


def create_engine(
    settings: EngineSettings,
    layer_source: LayerSource,
    crs: Any,
    qgis_root: str,
    project: Any = None,
) -> LayoutEngine:
    """A fully wired QGIS engine for one site."""
    project = project or QgsProject.instance()
    return LayoutEngine(
        settings=settings,
        resources=ProjectResources(project),
        renderer=LayoutRenderer(
            project, crs, north_arrow_path(qgis_root), settings.typography
        ),
        exporter=ExportManager(write_pdf, write_png),
        reporter=ReportWriter(),
        boundary_loader=lambda: layer_source.vector("obvod"),
        tile_filter=boundary_intersects,
    )


def north_arrow_path(qgis_root: str) -> str:
    """QGIS north arrow SVG.

    Taken from the QGIS data directory (``pkgDataPath``), which is right on Windows and on Linux;
    ``<qgis_root>/apps/qgis`` exists only in Windows installations and is the fallback.
    """
    path = os.path.join(QgsApplication.pkgDataPath(), *NORTH_ARROW)
    if os.path.isfile(path):
        return path
    return os.path.join(qgis_root, "apps", "qgis", *NORTH_ARROW)


def boundary_intersects(boundary: Any, bounds: Tuple[float, ...]) -> bool:
    """True if any study-area polygon intersects the rectangle ``bounds``."""
    rectangle = QgsGeometry.fromRect(QgsRectangle(*bounds))
    request = QgsFeatureRequest().setFilterRect(QgsRectangle(*bounds))
    return any(
        feature.geometry().intersects(rectangle)
        for feature in boundary.getFeatures(request)
    )


def engine_from_common() -> LayoutEngine:
    """Engine configured from the site loaded by ``common`` (``KP_SITE``)."""
    import common  # deferred: importing it starts QGIS and loads the site

    settings = EngineSettings(
        output_dir=common.OUT,
        layout_section=common.cfg("layout", {}),
        site=SiteMetadata.from_site(
            common.KU, common.cfg("datum", ""), common.cfg("autor", "")
        ),
    )
    return create_engine(
        settings, LayerSource(common.GPKG, common.ZBGIS_GPKG), common.CRS, common.QGIS
    )


def default_engine() -> LayoutEngine:
    """Process-wide engine (one site per process, selected by ``KP_SITE``)."""
    global _DEFAULT_ENGINE
    if _DEFAULT_ENGINE is None:
        _DEFAULT_ENGINE = engine_from_common()
    return _DEFAULT_ENGINE
