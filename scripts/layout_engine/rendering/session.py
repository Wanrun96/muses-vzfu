# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""State of one layout under construction, shared by the components."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..context import BuiltLayout
from .factory import LayoutItemFactory


@dataclass
class RenderSession:
    """Items created before the candidate is known (needed for measurement)."""

    layout: Any
    factory: LayoutItemFactory
    map_item: Any
    legend: Any
    legend_root: Any  # must stay referenced: the legend model does not own it
    render_context: Any
    built: BuiltLayout
