# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Overlap validation of the built layout and protection of map content."""

from __future__ import annotations

from typing import Iterable, List, Mapping, Sequence, Tuple

from ..geometry.placement import FREE_SHARE
from ..models import CheckResult, CheckStatus, Rect

# Placed boxes may touch; an overlap below this (mm) is drawing noise.
OVERLAP_TOLERANCE_MM = 0.05


def count_overlaps(rectangles: Sequence[Rect]) -> int:
    """Count intersecting pairs; fully contained labels/backgrounds are not passed."""
    return sum(
        1
        for index, first in enumerate(rectangles)
        for second in rectangles[index + 1 :]
        if first.overlaps(second)
    )


def layout_overlaps(
    elements: Sequence[Tuple[str, Rect, str]], containers: Mapping[str, Rect]
) -> List[str]:
    """Every invalid overlap among placed elements, as readable issues.

    ``elements`` are ``(name, rect, container)``. An element must lie inside
    its container (the page, the information panel or the map frame) and
    must not overlap any other element of the same container.
    """
    issues = []
    for name, rect, container in elements:
        region = containers.get(container)
        if region is not None and not region.contains(rect, OVERLAP_TOLERANCE_MM):
            issues.append("%s extends outside the %s" % (name, container))
    for index, (name, rect, container) in enumerate(elements):
        for other, other_rect, other_container in elements[index + 1 :]:
            if container == other_container and rect.overlaps(
                other_rect, OVERLAP_TOLERANCE_MM
            ):
                issues.append("%s overlaps %s" % (name, other))
    return issues


def check_layout_overlaps(
    elements: Sequence[Tuple[str, Rect, str]], containers: Mapping[str, Rect]
) -> Tuple[CheckResult, int]:
    """Overlap check over all placed elements and the number of violations."""
    if not elements:
        return (
            CheckResult(
                "layout_overlap",
                CheckStatus.NOT_CHECKED,
                ("no placed layout elements were recorded",),
            ),
            0,
        )
    issues = layout_overlaps(elements, containers)
    status = CheckStatus.FAILED if issues else CheckStatus.PASSED
    details = tuple(issues) or ("%d elements checked" % len(elements),)
    return CheckResult("layout_overlap", status, details), len(issues)


def check_content_protection(decorations: Iterable) -> CheckResult:
    """Decorations must not cover map content when a free position existed.

    ``decorations`` are ``geometry.placement.PlacedDecoration`` objects. A
    decoration over content is accepted only when every anchor was occupied
    (e.g. a background layer filling the whole frame).
    """
    placed = list(decorations)
    if not placed:
        return CheckResult(
            "content_protection",
            CheckStatus.NOT_CHECKED,
            ("map decorations were not placed by occupancy analysis",),
        )
    issues = [
        "%s covers %.0f %% content although a free position existed"
        % (item.name, 100 * item.occupied_share)
        for item in placed
        if item.occupied_share > FREE_SHARE and item.free_position_available
    ]
    unavoidable = [
        "%s: no content-free position, %.0f %% covered (least possible)"
        % (item.name, 100 * item.occupied_share)
        for item in placed
        if item.occupied_share > FREE_SHARE and not item.free_position_available
    ]
    status = CheckStatus.FAILED if issues else CheckStatus.PASSED
    return CheckResult("content_protection", status, tuple(issues + unavoidable))
