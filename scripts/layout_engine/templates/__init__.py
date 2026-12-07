# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Sheet templates: page geometry and text arrangement per ``Template``.

Pure Python; the rendering layer turns the returned ``TextBlock`` objects
into QGIS layout items.
"""

from __future__ import annotations

from typing import List

from ..models import LayoutConfig, Rect, Template
from . import horizontal, side_panel
from .blocks import Align, HeaderText, TemplateGeometry, TextBlock

_GEOMETRY = {
    Template.CLASSIC: side_panel.classic_geometry,
    Template.HORIZONTAL: horizontal.horizontal_geometry,
    Template.VERTICAL: side_panel.vertical_geometry,
    Template.LEGACY: side_panel.legacy_geometry,
}


def template_geometry(
    template: Template, config: LayoutConfig, legend_width: float = 50.0
) -> TemplateGeometry:
    """Fixed regions of ``template`` for a legend of the measured width."""
    try:
        build = _GEOMETRY[template]
    except KeyError:
        raise ValueError("unsupported template %s" % template) from None
    return build(config, legend_width)


def _module(template: Template):
    return horizontal if template == Template.HORIZONTAL else side_panel


def header_blocks(
    template: Template, header: Rect, content: HeaderText
) -> List[TextBlock]:
    return _module(template).header_blocks(header, content)


def metadata_blocks(
    template: Template, info: Rect, info_text: str, source: str
) -> List[TextBlock]:
    return _module(template).metadata_blocks(info, info_text, source)


__all__ = [
    "Align",
    "HeaderText",
    "TemplateGeometry",
    "TextBlock",
    "header_blocks",
    "metadata_blocks",
    "template_geometry",
]
