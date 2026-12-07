# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Structured layout validation (pure Python).

Checks that need QGIS measurements are executed by the rendering layer while
it builds the layout (see ``BuiltLayout.checks``); ``LayoutValidator``
combines them with the final geometric and completeness checks into one
``ValidationResult``.
"""

from __future__ import annotations

from ..context import BuiltLayout
from ..models import Bounds, LayoutCandidate, ValidationResult
from .completeness import check_completeness, missing_elements
from .geometry import check_candidate_geometry, validate_candidate
from .overlap import auxiliary_overlap_not_checked, count_overlaps


class LayoutValidator:
    """Final validation of a built layout before it is exported."""

    def validate(
        self, built: BuiltLayout, candidate: LayoutCandidate, bounds: Bounds
    ) -> ValidationResult:
        missing = missing_elements(built.components, built.has_notes, built.has_inset)
        checks = (
            *built.checks,
            check_candidate_geometry(candidate, bounds),
            check_completeness(missing),
            auxiliary_overlap_not_checked(),
        )
        return ValidationResult(
            checks=checks, missing_required_elements=missing, invalid_overlaps=None
        )


__all__ = ["LayoutValidator", "count_overlaps", "validate_candidate"]
