# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""``Sheet``: content and configuration of one map sheet (no rendering logic).

Map scripts fill a sheet (layers, notes, source, inset) and call
``render(filename)``, which delegates to a ``LayoutEngine``.
"""

from __future__ import annotations

import logging
from contextvars import ContextVar
from typing import Any, List, Mapping, Optional, Tuple

from .context import InsetConfig, SheetContent
from .models import SheetConfig
from .rendering.study_area import rectangle_bounds

MUSES_HEAD = "Miestny územný systém ekologickej stability"
VZFU_HEAD = "Všeobecné zásady funkčného usporiadania územia"
PART_A = "Časť A – Prieskumy a rozbory"
PART_C = "Časť C – Návrh"
DETACHED_PART_PREFIX = "Samostatná časť obvodu"

_LOGGER = logging.getLogger(__name__)

# Kept for backward compatibility: maps_vzfu.py re-labels sheets that
# maps_all.py constructs internally, so the overrides cannot be passed to
# the constructor and are queued for the next Sheet in this context instead.
_PENDING_SHEET_OVERRIDES: ContextVar[Optional[dict]] = ContextVar(
    "layout_sheet_overrides", default=None
)


def queue_sheet_overrides(overrides: Mapping[str, Any]) -> None:
    """Apply per-sheet metadata to the next ``Sheet`` in this execution context."""
    _PENDING_SHEET_OVERRIDES.set(dict(overrides))


def clear_sheet_overrides() -> None:
    """Clear pending metadata after an interrupted sheet setup."""
    _PENDING_SHEET_OVERRIDES.set(None)


def take_sheet_overrides() -> dict:
    overrides = _PENDING_SHEET_OVERRIDES.get()
    _PENDING_SHEET_OVERRIDES.set(None)
    return overrides or {}


def resolve_sheet_config(
    code: str, title: str, kind: str, overrides: Mapping[str, Any]
) -> SheetConfig:
    """Sheet identity; any override switches the header to the VZFU series."""
    if not overrides:
        return SheetConfig(code, title, kind, MUSES_HEAD, None, None)
    return SheetConfig(
        code=overrides.get("code", code),
        title=overrides.get("title", title),
        kind=overrides.get("kind", kind),
        head=VZFU_HEAD,
        part=overrides.get("part", PART_A),
        output_filename=overrides.get("fname"),
    )


class Sheet:
    """One A3 map sheet. Public attributes are set directly by map scripts."""

    def __init__(
        self,
        code: str,
        title: str,
        kind: str = "Účelová mapa",
        scale: int = 25000,
        extent: Any = None,
        overrides: Optional[Mapping[str, Any]] = None,
        engine: Any = None,
    ) -> None:
        options = dict(overrides) if overrides is not None else take_sheet_overrides()
        identity = resolve_sheet_config(code, title, kind, options)
        self.code, self.title, self.kind = identity.code, identity.title, identity.kind
        self.head, self.part = identity.head, identity.part
        self.output_filename = identity.output_filename
        self.scale = scale
        self.extent = extent  # QgsRectangle or None (whole study area)
        self.layers: List[Any] = []  # top first
        self.legend_layers: List[Any] = []
        self.extra_legend: List[Any] = []
        self.legend_picture: Optional[Tuple[str, float]] = None
        self.notes: List[str] = []
        self.source = ""
        self.inset: Optional[Mapping[str, Any]] = None  # {"layers": [...], "extent": r}
        self._engine = engine

    @property
    def engine(self) -> Any:
        """The rendering engine; the site's default engine unless one was given."""
        if self._engine is None:
            from .runtime import default_engine  # deferred: needs PyQGIS and site

            self._engine = default_engine()
        return self._engine

    def add(self, layer: Any, legend: bool = True) -> Any:
        """Register a valid layer (top first); invalid layers are skipped."""
        if layer is None or not layer.isValid():
            _LOGGER.warning(
                "  !! invalid layer %s",
                layer.name() if layer else None,
                extra={"sheet": self.code},
            )
            return layer
        if legend and layer.name().startswith(DETACHED_PART_PREFIX):
            legend = False
        self.engine.resources.register(layer)
        self.layers.append(layer)
        if legend:
            self.legend_layers.append(layer)
        return layer

    def owned_layers(self) -> List[Any]:
        """Layers removed from the project after rendering (sheet and inset)."""
        inset_layers = list(self.inset["layers"]) if self.inset else []
        return list(self.layers) + inset_layers

    def config(self) -> SheetConfig:
        return SheetConfig(
            self.code, self.title, self.kind, self.head, self.part, self.output_filename
        )

    def snapshot(self) -> SheetContent:
        """Immutable copy of the current content for one rendering run."""
        inset = None
        if self.inset:
            inset = InsetConfig(tuple(self.inset["layers"]), self.inset["extent"])
        return SheetContent(
            identity=self.config(),
            layers=tuple(self.layers),
            legend_layers=tuple(self.legend_layers),
            notes=tuple(str(note) for note in self.notes),
            source=getattr(self, "source", "") or "",
            requested_scale=int(self.scale),
            requested_bounds=(
                None if self.extent is None else rectangle_bounds(self.extent)
            ),
            inset=inset,
            legend_picture=self.legend_picture,
        )

    def render(self, fname: str) -> Any:
        """Lay out and export the sheet as ``<fname>.pdf`` (+ PNG preview, report)."""
        return self.engine.render(self, fname)
