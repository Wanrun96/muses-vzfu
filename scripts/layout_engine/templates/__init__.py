# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Sheet templates: page geometry and text arrangement per ``Template``.

Pure Python; the rendering layer turns the returned ``TextBlock`` objects
into QGIS layout items.
"""

from __future__ import annotations

from typing import List, Optional

from ..geometry.page import DEFAULT_FORMAT
from ..models import LayoutConfig, Rect, Template
from ..text_fit import TextMetrics
from . import horizontal, side_panel
from .blocks import (
    Align,
    HeaderText,
    PanelInput,
    PanelText,
    TemplateGeometry,
    TextBlock,
)

_GEOMETRY = {
    Template.CLASSIC: side_panel.classic_geometry,
    Template.HORIZONTAL: horizontal.horizontal_geometry,
    Template.VERTICAL: side_panel.vertical_geometry,
    Template.LEGACY: side_panel.legacy_geometry,
}


def template_geometry(
    template: Template,
    config: LayoutConfig,
    legend_width: float = 50.0,
    legend_height: Optional[float] = None,
    panel: Optional[PanelInput] = None,
    page_format: str = DEFAULT_FORMAT,
    wide_panel: bool = False,
) -> TemplateGeometry:
    """Regions of ``template`` for a legend of the measured size.

    With ``panel`` the header and information boxes (and the horizontal band)
    are sized to their measured text; otherwise the fixed historical sizes
    are used. ``wide_panel`` lifts the side panel's width limit (a
    readability concession for multi-column legends).
    """
    try:
        build = _GEOMETRY[template]
    except KeyError:
        raise ValueError("unsupported template %s" % template) from None
    return build(
        config,
        legend_width,
        legend_height,
        panel,
        page_format=page_format,
        wide_panel=wide_panel,
    )


def _module(template: Template):
    return horizontal if template == Template.HORIZONTAL else side_panel


def header_blocks(
    template: Template,
    header: Rect,
    content: HeaderText,
    metrics: Optional[TextMetrics] = None,
) -> List[TextBlock]:
    return _module(template).header_blocks(header, content, metrics)


def metadata_blocks(
    template: Template,
    info: Rect,
    info_text: str,
    source: str,
    metrics: Optional[TextMetrics] = None,
) -> List[TextBlock]:
    return _module(template).metadata_blocks(info, info_text, source, metrics)


__all__ = [
    "Align",
    "HeaderText",
    "PanelInput",
    "PanelText",
    "TemplateGeometry",
    "TextBlock",
    "header_blocks",
    "metadata_blocks",
    "template_geometry",
]
