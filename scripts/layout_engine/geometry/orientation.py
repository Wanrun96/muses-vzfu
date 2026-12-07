# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Page orientation rules."""

from __future__ import annotations

from ..models import LayoutConfig, Orientation, Template


def template_orientation(template: Template) -> Orientation:
    """Orientation a template's page always has."""
    return (
        Orientation.PORTRAIT if template == Template.VERTICAL else Orientation.LANDSCAPE
    )


def orientation_allowed(template: Template, config: LayoutConfig) -> bool:
    """True if the configured page orientation permits ``template``."""
    if config.orientation == Orientation.AUTO:
        return True
    return config.orientation == template_orientation(template)


def page_orientation(page_width: float, page_height: float) -> Orientation:
    return Orientation.PORTRAIT if page_height > page_width else Orientation.LANDSCAPE
