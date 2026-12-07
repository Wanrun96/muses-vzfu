# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Overlap detection between layout element boxes."""

from __future__ import annotations

from typing import Sequence

from ..models import CheckResult, CheckStatus, Rect


def count_overlaps(rectangles: Sequence[Rect]) -> int:
    """Count intersecting pairs; fully contained labels/backgrounds are not passed."""
    return sum(
        1
        for index, first in enumerate(rectangles)
        for second in rectangles[index + 1 :]
        if first.overlaps(second)
    )


def auxiliary_overlap_not_checked() -> CheckResult:
    """Extension point: overlaps of map decorations (north arrow, scale bar,
    inset) with each other and with map content are not analysed yet."""
    return CheckResult(
        "auxiliary_overlap",
        CheckStatus.NOT_CHECKED,
        ("auxiliary element overlap validation is not comprehensive",),
    )
