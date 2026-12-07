# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Rendering context objects passed explicitly through the pipeline.

The module is QGIS-free: layers, extents and layout objects are carried as
opaque values (typed ``Any``) so pure modules can depend on these types.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional, Sequence, Tuple

from .models import (
    Bounds,
    CheckResult,
    LayoutConfig,
    SheetConfig,
    SiteMetadata,
    TypographyConfig,
)


@dataclass(frozen=True)
class InsetConfig:
    """Locator inset: its own layers and fixed ground extent (a QgsRectangle)."""

    layers: Tuple[Any, ...]
    extent: Any


@dataclass(frozen=True)
class SheetContent:
    """Immutable snapshot of a ``Sheet`` taken when rendering starts."""

    identity: SheetConfig
    layers: Tuple[Any, ...]
    legend_layers: Tuple[Any, ...]
    notes: Tuple[str, ...]
    source: str
    requested_scale: int
    requested_bounds: Optional[Bounds]
    inset: Optional[InsetConfig]


@dataclass(frozen=True)
class LayoutContext:
    """Everything the renderer needs for one sheet, resolved before layout starts."""

    content: SheetContent
    config: LayoutConfig
    site: SiteMetadata
    typography: TypographyConfig
    bounds: Bounds
    territory_area_m2: float


@dataclass
class BuiltLayout:
    """A fully built QGIS layout plus what was checked while building it."""

    layout: Any
    page_size_mm: Tuple[float, float]
    components: List[str] = field(default_factory=list)
    checks: List[CheckResult] = field(default_factory=list)
    has_notes: bool = False
    has_inset: bool = False

    def record(self, component: str) -> None:
        self.components.append(component)

    def record_checks(self, checks: Sequence[CheckResult]) -> None:
        self.checks.extend(checks)
