# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Readability checks: text boxes and legend/notes space.

The predicates are pure; the rendering layer measures QGIS items and passes
the measured sizes in.
"""

from __future__ import annotations

from ..models import CheckResult, CheckStatus, Rect

TEXT_FIT_TOLERANCE_MM = 1.0
LEGEND_FIT_TOLERANCE_MM = 0.5
NOTES_GAP_MM = 2.0


def text_fits(required_width: float, required_height: float, box: Rect) -> bool:
    """True if rendered text needs at most 1 mm more than its box in each direction."""
    return (
        required_width <= box.width + TEXT_FIT_TOLERANCE_MM
        and required_height <= box.height + TEXT_FIT_TOLERANCE_MM
    )


def notes_top(legend_rect: Rect, legend_height: float) -> float:
    """Top of the notes block placed under the rendered legend."""
    return legend_rect.y + legend_height + NOTES_GAP_MM


def legend_fits(
    legend_width: float, legend_height: float, notes_height: float, legend_rect: Rect
) -> bool:
    """True if the rendered legend and the notes below it fit the legend region.

    Without notes in the panel (none, or drawn on the map) the gap reserved
    above the notes is not needed: the legend alone must fit. Counting the gap
    rejected every candidate whose panel was planned exactly to the legend
    height (errors/E10: Herľany B_UM-4a, legend 59.0 mm in a 59.0 mm panel).
    """
    if notes_height <= 0:
        return not (
            legend_width > legend_rect.width + LEGEND_FIT_TOLERANCE_MM
            or legend_height > legend_rect.height + LEGEND_FIT_TOLERANCE_MM
        )
    return not (
        legend_width > legend_rect.width + LEGEND_FIT_TOLERANCE_MM
        or notes_top(legend_rect, legend_height) + notes_height
        > legend_rect.bottom + LEGEND_FIT_TOLERANCE_MM
    )


def check_legend_fit(
    legend_width: float, legend_height: float, notes_height: float, legend_rect: Rect
) -> CheckResult:
    if legend_fits(legend_width, legend_height, notes_height, legend_rect):
        return CheckResult("legend_fit", CheckStatus.PASSED)
    return CheckResult(
        "legend_fit",
        CheckStatus.FAILED,
        ("rendered legend or notes overflow the selected panel",),
    )


def check_minimum_font(font_size: float, minimum: float) -> CheckResult:
    if font_size + 1e-9 >= minimum:
        return CheckResult("legend_font_size", CheckStatus.PASSED)
    return CheckResult(
        "legend_font_size",
        CheckStatus.FAILED,
        ("legend font %.1f pt is below the %.1f pt minimum" % (font_size, minimum),),
    )
