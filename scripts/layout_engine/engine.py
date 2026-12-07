# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Layout engine: orchestration of the sheet rendering pipeline.

``LayoutEngine`` is QGIS-free: rendering, export, reporting, resource
management and boundary loading are injected (see ``runtime`` for the QGIS
wiring). Candidate planning lives in ``candidates`` and is re-exported here
because ``layout_engine.engine.create_candidates`` is an established path.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Union

from .candidates import create_candidates, select_candidate
from .config import parse_layout_config
from .context import LayoutContext, SheetContent
from .exceptions import LayoutValidationError
from .export.paths import resolve_output_paths
from .geometry.extent import union_bounds
from .models import (
    ContentMeasurement,
    ExportResult,
    LayoutCandidate,
    SiteMetadata,
    TypographyConfig,
    ValidationResult,
)
from .rendering.study_area import measure_study_area
from .templates.side_panel import LEGACY_MAP, LEGACY_PANEL, PAGE_A3
from .validation import LayoutValidator, validate_candidate

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class EngineSettings:
    """Site-level inputs of the engine (resolved once per process)."""

    output_dir: Union[str, Path]
    layout_section: Mapping[str, Any]
    site: SiteMetadata
    typography: TypographyConfig = field(default_factory=TypographyConfig)


class LayoutEngine:
    """Coordinates context → measurement → candidate → build → validate → export."""

    def __init__(
        self,
        *,
        settings: EngineSettings,
        resources: Any,
        renderer: Any,
        exporter: Any,
        reporter: Any,
        boundary_loader: Callable[[], Any],
        validator: Any = None,
    ) -> None:
        self.settings = settings
        self.resources = resources
        self.renderer = renderer
        self.exporter = exporter
        self.reporter = reporter
        self.validator = validator or LayoutValidator()
        self._load_boundary = boundary_loader

    def render(self, sheet: Any, filename: str) -> ExportResult:
        """Render and export one sheet; project layers are always released."""
        with self.resources.manage(sheet.owned_layers(), label=sheet.code):
            context = self.prepare_context(sheet.snapshot())
            session = self.renderer.start(context)
            content = self.renderer.measure(session, context)
            candidate = self.select_layout(context, content)
            sheet.scale = candidate.scale
            built = self.renderer.build(session, context, candidate, content)
            validation = self.validator.validate(built, candidate, context.bounds)
            self.require_valid(validation)
            exports = self.export(built, context, sheet.output_filename or filename)
            self.reporter.write(context, candidate, validation, exports)
            _LOGGER.info(
                "Exported %s at 1:%s using %s layout",
                sheet.code,
                candidate.scale,
                candidate.template.value,
                extra={"sheet": sheet.code, "template": candidate.template.value},
            )
            return exports

    def prepare_context(self, content: SheetContent) -> LayoutContext:
        """Validate inputs and resolve config, study area and requested bounds."""
        if not content.layers or any(
            layer is None or not layer.isValid() for layer in content.layers
        ):
            raise LayoutValidationError(
                "the sheet has no valid thematic layers to render"
            )
        config = parse_layout_config(self.settings.layout_section)
        boundary_bounds, territory_area = measure_study_area(self._load_boundary())
        bounds = union_bounds(content.requested_bounds, boundary_bounds)
        if territory_area <= 0:
            raise LayoutValidationError(
                "the study-area boundary has no measurable polygon area"
            )
        return LayoutContext(
            content=content,
            config=config,
            site=self.settings.site,
            typography=self.settings.typography,
            bounds=bounds,
            territory_area_m2=territory_area,
        )

    @staticmethod
    def select_layout(
        context: LayoutContext, content: ContentMeasurement
    ) -> LayoutCandidate:
        candidates = create_candidates(
            context.bounds,
            context.territory_area_m2,
            context.content.requested_scale,
            context.config,
            legend_sizes=content.legend_sizes,
        )
        candidate = select_candidate(candidates)
        issues = validate_candidate(candidate, context.bounds)
        if issues:
            raise LayoutValidationError(
                "candidate failed geometric validation: %s" % "; ".join(issues)
            )
        return candidate

    @staticmethod
    def require_valid(validation: ValidationResult) -> None:
        if not validation.passed:
            details = [
                detail for check in validation.failures for detail in check.details
            ]
            raise LayoutValidationError(
                "final layout failed validation: %s" % "; ".join(details)
            )

    def export(self, built: Any, context: LayoutContext, name: str) -> ExportResult:
        paths = resolve_output_paths(self.settings.output_dir, name)
        return self.exporter.export(
            built.layout,
            paths,
            built.page_size_mm,
            context.config.pdf_dpi,
            context.config.png_dpi,
        )


__all__ = [
    "EngineSettings",
    "LEGACY_MAP",
    "LEGACY_PANEL",
    "LayoutEngine",
    "PAGE_A3",
    "create_candidates",
    "select_candidate",
]
