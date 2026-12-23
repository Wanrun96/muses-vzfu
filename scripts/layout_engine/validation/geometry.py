# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Geometric validation of planned and rendered layouts, independent of PyQGIS."""

from __future__ import annotations

from typing import List, Sequence

from ..geometry.extent import extent_covers
from ..geometry.scale import scale_matches
from ..models import Bounds, CheckResult, CheckStatus, LayoutCandidate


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


def check_candidate_geometry(candidate: LayoutCandidate, bounds: Bounds) -> CheckResult:
    issues = validate_candidate(candidate, bounds)
    status = CheckStatus.FAILED if issues else CheckStatus.PASSED
    return CheckResult("candidate_geometry", status, tuple(issues))


def check_rendered_extent(rendered: Bounds, required: Bounds) -> CheckResult:
    """QGIS may adjust a map item's extent; the territory must stay fully visible."""
    if extent_covers(rendered, required):
        return CheckResult("territory_extent", CheckStatus.PASSED)
    return CheckResult(
        "territory_extent",
        CheckStatus.FAILED,
        ("QGIS adjusted the map extent and clipped the requested territory",),
    )


def check_rendered_scale(rendered: float, expected: int) -> CheckResult:
    if scale_matches(rendered, expected):
        return CheckResult("map_scale", CheckStatus.PASSED)
    return CheckResult(
        "map_scale",
        CheckStatus.FAILED,
        ("QGIS rendered scale differs from the selected scale",),
    )
