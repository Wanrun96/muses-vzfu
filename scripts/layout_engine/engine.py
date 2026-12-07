# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Layout engine entry points.

Candidate planning lives in ``candidates``; it is re-exported here because
``layout_engine.engine.create_candidates`` is the established import path.
"""

from __future__ import annotations

from .candidates import create_candidates, select_candidate
from .templates.side_panel import LEGACY_MAP, LEGACY_PANEL, PAGE_A3

__all__ = [
    "LEGACY_MAP",
    "LEGACY_PANEL",
    "PAGE_A3",
    "create_candidates",
    "select_candidate",
]
