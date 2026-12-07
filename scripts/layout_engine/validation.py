"""Geometric validation independent of PyQGIS."""

from __future__ import annotations

from typing import List, Sequence

from .models import LayoutCandidate, Rect


def validate_candidate(
    candidate: LayoutCandidate, bounds: Sequence[float], tolerance: float = 1e-6
) -> List[str]:
    """Return all page, extent, and required-component geometry failures."""
    issues = []
    if not candidate.page_rect.contains(candidate.map_rect, tolerance):
        issues.append("map frame extends outside page")
    if not candidate.page_rect.contains(candidate.panel_rect, tolerance):
        issues.append("information panel extends outside page")
    if candidate.map_rect.overlaps(candidate.panel_rect, tolerance):
        issues.append("map frame overlaps information panel")
    for name, item in (
        ("header", candidate.header_rect),
        ("legend", candidate.legend_rect),
        ("information", candidate.info_rect),
    ):
        if not candidate.page_rect.contains(item, tolerance):
            issues.append("%s extends outside page" % name)
        if not candidate.panel_rect.contains(item, tolerance):
            issues.append("%s extends outside information panel" % name)
    if candidate.header_rect.overlaps(candidate.legend_rect, tolerance):
        issues.append("header overlaps legend")
    if candidate.header_rect.overlaps(candidate.info_rect, tolerance):
        issues.append("header overlaps information block")
    if candidate.legend_rect.overlaps(candidate.info_rect, tolerance):
        issues.append("legend overlaps information block")
    xmin, ymin, xmax, ymax = bounds
    exmin, eymin, exmax, eymax = candidate.extent
    if exmin > xmin + tolerance or eymin > ymin + tolerance:
        issues.append("extent clips the study-area minimum")
    if exmax < xmax - tolerance or eymax < ymax - tolerance:
        issues.append("extent clips the study-area maximum")
    if candidate.scale <= 0:
        issues.append("scale denominator must be positive")
    return issues


def count_overlaps(rectangles: Sequence[Rect]) -> int:
    """Count intersecting pairs; fully contained labels/backgrounds are not passed."""
    return sum(
        1
        for index, first in enumerate(rectangles)
        for second in rectangles[index + 1 :]
        if first.overlaps(second)
    )
