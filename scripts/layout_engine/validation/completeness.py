# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Required-element completeness of a rendered sheet."""

from __future__ import annotations

from typing import Iterable, Tuple

from ..models import CheckResult, CheckStatus

REQUIRED_ELEMENTS = (
    "frame",
    "map",
    "header",
    "legend",
    "metadata",
    "north_arrow",
    "scale_bar",
)


def missing_elements(
    built: Iterable[str], has_notes: bool, has_inset: bool
) -> Tuple[str, ...]:
    """Required (and requested optional) components absent from ``built``."""
    required = list(REQUIRED_ELEMENTS)
    if has_notes:
        required.append("notes")
    if has_inset:
        required.append("inset_map")
    present = set(built)
    return tuple(name for name in required if name not in present)


def check_completeness(missing: Tuple[str, ...]) -> CheckResult:
    if not missing:
        return CheckResult("required_elements", CheckStatus.PASSED)
    return CheckResult(
        "required_elements",
        CheckStatus.FAILED,
        tuple("missing %s" % name for name in missing),
    )
