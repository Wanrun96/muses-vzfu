# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Structured layout validation (pure Python).

Checks that need QGIS measurements are executed by the rendering layer while
it builds the layout (see ``BuiltLayout.checks``); ``LayoutValidator``
combines them with the final geometric and completeness checks into one
``ValidationResult``.
"""

from __future__ import annotations

from typing import Optional

from ..context import BuiltLayout
from ..models import Bounds, CheckStatus, LayoutCandidate, Rect, ValidationResult
from .completeness import check_completeness, missing_elements
from .geometry import check_candidate_geometry, validate_candidate
from .overlap import check_content_protection, check_layout_overlaps, count_overlaps


def panel_fill_ratio(built: BuiltLayout, panel: Rect) -> Optional[float]:
    """Share of the information panel covered by its placed content boxes."""
    if panel.area <= 0:
        return None
    total = 0.0
    for item in built.elements:
        if item.container == "panel":
            total = total + item.rect.area
    return min(1.0, total / panel.area)


def layout_diagnostics(built: BuiltLayout, candidate: LayoutCandidate) -> dict:
    """Measured quality figures of the built layout for the sheet report."""
    return {
        "panel_fill_ratio": panel_fill_ratio(built, candidate.panel_rect),
        "map_content_share": built.content_share,
        "decorations": {
            name: {
                "anchor": item.anchor,
                "rect_mm": [
                    round(value, 2)
                    for value in (
                        item.rect.x,
                        item.rect.y,
                        item.rect.width,
                        item.rect.height,
                    )
                ],
                "content_share": round(item.occupied_share, 4),
                "default_position_content_share": round(item.default_share, 4),
            }
            for name, item in built.decorations.items()
        },
    }


class LayoutValidator:
    """Final validation of a built layout before it is exported."""

    def validate(
        self, built: BuiltLayout, candidate: LayoutCandidate, bounds: Bounds
    ) -> ValidationResult:
        missing = missing_elements(built.components, built.has_notes, built.has_inset)
        containers = {
            "page": candidate.page_rect,
            "panel": candidate.panel_rect,
            "map": candidate.map_rect,
        }
        overlap, overlap_count = check_layout_overlaps(
            [(item.name, item.rect, item.container) for item in built.elements],
            containers,
        )
        checks = (
            *built.checks,
            check_candidate_geometry(candidate, bounds),
            check_completeness(missing),
            overlap,
            check_content_protection(built.decorations.values()),
        )
        return ValidationResult(
            checks=checks,
            diagnostics=layout_diagnostics(built, candidate),
            missing_required_elements=missing,
            invalid_overlaps=(
                None if overlap.status == CheckStatus.NOT_CHECKED else overlap_count
            ),
        )


__all__ = ["LayoutValidator", "count_overlaps", "validate_candidate"]
