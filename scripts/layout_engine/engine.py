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
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, List, Mapping, Optional, Sequence, Tuple, Union

from .candidates import (
    CandidatePlan,
    RejectedCandidate,
    create_candidates,
    plan_candidates,
    rank_candidates,
    select_candidate,
)
from .config import parse_layout_config
from .context import LayoutContext, SheetContent
from .exceptions import LayoutValidationError
from .export.paths import resolve_output_paths
from .geometry.atlas import AtlasTile, atlas_tiles, tile_filename, tile_ground_size
from .geometry.extent import union_bounds
from .models import (
    Bounds,
    ContentMeasurement,
    ExportResult,
    LayoutCandidate,
    SiteMetadata,
    TypographyConfig,
    ValidationResult,
)
from .rendering.study_area import measure_study_area
from .templates.side_panel import LEGACY_MAP, LEGACY_PANEL, PAGE_A3
from .text import header_text
from .validation import LayoutValidator, validate_candidate

_LOGGER = logging.getLogger(__name__)
# Candidates tried when the best one fails final validation while rendering.
MAX_RENDER_ATTEMPTS = 4
# Further candidates tried, in rank order, when all of the best ones fail
# (terrain batch 12/2026, errors/E10: the four best can be variants of one
# panel, and a long legend then lost the whole sheet). Ordering the rest by
# legend room instead picked templates with a tiny map; rank order is kept.
MAX_FALLBACK_ATTEMPTS = 8


def _render_order(candidates: Sequence[LayoutCandidate]) -> List[LayoutCandidate]:
    """Try top candidates, then up to MAX_FALLBACK_ATTEMPTS more."""
    return rank_candidates(candidates)[:MAX_RENDER_ATTEMPTS + MAX_FALLBACK_ATTEMPTS]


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
        tile_filter: Optional[Callable[[Any, Bounds], bool]] = None,
    ) -> None:
        self.settings = settings
        self.resources = resources
        self.renderer = renderer
        self.exporter = exporter
        self.reporter = reporter
        self.validator = validator or LayoutValidator()
        self._load_boundary = boundary_loader
        # (boundary, bounds) -> True if an atlas sheet shows the study area
        self._tile_filter = tile_filter

    def render(self, sheet: Any, filename: str) -> ExportResult:
        """Render and export one sheet; project layers are always released.

        Candidates are tried best first: if the built layout fails final
        validation (text overflow, legend overflow, overlaps, QGIS changing
        the extent), the next candidate is rendered on a fresh layout. When
        ``layout.page.atlas`` is on and no candidate keeps the series target
        scale, the sheet becomes an overview plus atlas sheets at the target
        scale (see ``_render_atlas``); the overview's result is returned.
        """
        with self.resources.manage(sheet.owned_layers(), label=sheet.code):
            context = self.prepare_context(sheet.snapshot())
            # The measuring session stays referenced for the whole render:
            # the measured text metrics borrow its layout.
            measuring = self.renderer.start(context)
            content = self.renderer.measure(measuring, context)
            plan = self.plan_layout(context, content)
            name = sheet.output_filename or filename
            tiles = self._atlas_tiles(context, plan)
            if tiles:
                return self._render_atlas(sheet, name, context, content, plan, tiles)
            return self._render_plan(sheet, name, context, content, plan, measuring)

    def _render_plan(
        self,
        sheet: Any,
        name: str,
        context: LayoutContext,
        content: ContentMeasurement,
        plan: CandidatePlan,
        first_session: Any = None,
        extra_diagnostics: Optional[Mapping[str, Any]] = None,
    ) -> ExportResult:
        """Build, validate and export the best planned candidate that passes.

        ``first_session`` (the measuring session) is reused for the first
        attempt; every other attempt starts from a fresh layout.
        """
        failures: List[RejectedCandidate] = []
        ranked = _render_order(plan.candidates)
        for attempt, candidate in enumerate(ranked):
            use_first = attempt == 0 and first_session is not None
            session = first_session if use_first else self.renderer.start(context)
            sheet.scale = candidate.scale
            try:
                built, validation = self._build_validated(
                    session, context, candidate, content
                )
            except LayoutValidationError as error:
                failures.append(
                    RejectedCandidate(
                        candidate.template,
                        candidate.legend_columns,
                        "final rendering: %s" % error,
                    )
                )
                _LOGGER.warning(
                    "%s: %s; trying the next candidate",
                    sheet.code,
                    failures[-1].describe(),
                    extra={"sheet": sheet.code},
                )
                continue
            validation = _with_attempt_diagnostics(
                validation, plan, failures, extra_diagnostics
            )
            return self._publish(
                sheet.code, name, built, context, candidate, validation
            )
        raise LayoutValidationError(
            "final layout failed validation for every candidate: %s"
            % " | ".join(item.describe() for item in failures)
        )

    def _atlas_tiles(
        self, context: LayoutContext, plan: CandidatePlan
    ) -> List[AtlasTile]:
        """Atlas sheets needed for the plan; empty when one sheet is enough.

        A sheet is split only with ``layout.page.atlas`` and only when no
        candidate on any allowed format keeps the target scale. The tiles take
        the map frame of the best candidate on the first (smallest) format.
        """
        config = context.config
        target = plan.target_scale
        if not config.atlas or target is None or not plan.candidates:
            return []
        if rank_candidates(plan.candidates)[0].meets_target:
            return []
        base = _atlas_base_candidate(plan.candidates, config.page_formats[0])
        if base is None:
            return []
        width, height = tile_ground_size(
            base.map_rect.width, base.map_rect.height, target, config.extent_padding
        )
        keep = None
        if self._tile_filter is not None:
            boundary = self._load_boundary()

            def keep(bounds: Bounds) -> bool:
                return self._tile_filter(boundary, bounds)

        tiles = atlas_tiles(context.bounds, width, height, config.atlas_overlap, keep)
        return tiles if len(tiles) > 1 else []

    def _render_atlas(
        self,
        sheet: Any,
        name: str,
        context: LayoutContext,
        content: ContentMeasurement,
        plan: CandidatePlan,
        tiles: List[AtlasTile],
    ) -> ExportResult:
        """Overview sheet with the sheet grid, then one sheet per tile."""
        tile_names = [tile_filename(name, tile.number) for tile in tiles]
        _LOGGER.warning(
            "%s does not fit 1:%s on %s: overview plus %d atlas sheets",
            sheet.code,
            plan.target_scale,
            "/".join(context.config.page_formats),
            len(tiles),
            extra={"sheet": sheet.code},
        )
        overview = self._render_overview(
            sheet, name, context, content, plan, tiles, tile_names
        )
        overview_scale = sheet.scale
        for tile, tile_name in zip(tiles, tile_names):
            tile_context, tile_content = _tile_inputs(
                context, content, tile, len(tiles), plan.target_scale
            )
            tile_plan = self.plan_layout(tile_context, tile_content)
            self._render_plan(sheet, tile_name, tile_context, tile_content, tile_plan)
        sheet.scale = overview_scale
        return overview

    def _render_overview(
        self,
        sheet: Any,
        name: str,
        context: LayoutContext,
        content: ContentMeasurement,
        plan: CandidatePlan,
        tiles: List[AtlasTile],
        tile_names: List[str],
    ) -> ExportResult:
        """The whole territory (coarser scale) with the atlas sheet grid drawn."""
        diagnostics = {"atlas_sheets": tile_names}
        make_index = getattr(self.renderer, "atlas_index_layer", None)
        if make_index is None:
            return self._render_plan(
                sheet, name, context, content, plan, extra_diagnostics=diagnostics
            )
        index = make_index(tiles)
        self.resources.register(index)
        try:
            overview_context = replace(
                context,
                content=replace(
                    context.content, layers=(index,) + tuple(context.content.layers)
                ),
            )
            return self._render_plan(
                sheet, name, overview_context, content, plan,
                extra_diagnostics=diagnostics,
            )
        finally:
            self.resources.release([index.id()])

    def _build_validated(
        self,
        session: Any,
        context: LayoutContext,
        candidate: LayoutCandidate,
        content: ContentMeasurement,
    ) -> Tuple[Any, ValidationResult]:
        """Build ``candidate``; raises ``LayoutValidationError`` if it fails checks."""
        built = self.renderer.build(session, context, candidate, content)
        validation = self.validator.validate(built, candidate, context.bounds)
        self.require_valid(validation)
        return built, validation

    def _publish(
        self,
        code: str,
        name: str,
        built: Any,
        context: LayoutContext,
        candidate: LayoutCandidate,
        validation: ValidationResult,
    ) -> ExportResult:
        """Export the validated layout and write its JSON report."""
        exports = self.export(built, context, name)
        self.reporter.write(context, candidate, validation, exports)
        _LOGGER.info(
            "Exported %s at 1:%s using %s layout",
            code,
            candidate.scale,
            candidate.template.value,
            extra={"sheet": code, "template": candidate.template.value},
        )
        if not candidate.meets_target:
            _LOGGER.warning(
                "%s: scale 1:%s is coarser than the series target 1:%s",
                code,
                candidate.scale,
                candidate.target_scale,
                extra={"sheet": code},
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
    def plan_layout(
        context: LayoutContext, content: ContentMeasurement
    ) -> CandidatePlan:
        """Usable candidates; if there are none, every rejection is explained."""
        plan = plan_candidates(
            context.bounds,
            context.territory_area_m2,
            context.content.requested_scale,
            context.config,
            legend_sizes=content.legend_sizes,
            panel=content.panel,
            legend_sizes_by_font=content.legend_sizes_by_font or None,
        )
        code = context.content.identity.code
        for rejected in plan.rejected:
            _LOGGER.debug("%s: rejected %s", code, rejected.describe())
        if not plan.candidates:
            raise LayoutValidationError(
                "no valid layout candidate can display the full extent: %s"
                % " | ".join(item.describe() for item in plan.rejected)
            )
        return plan

    @classmethod
    def select_layout(
        cls, context: LayoutContext, content: ContentMeasurement
    ) -> LayoutCandidate:
        """The best planned candidate (kept for callers of the old API)."""
        candidate = select_candidate(cls.plan_layout(context, content).candidates)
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


def _with_attempt_diagnostics(
    validation: ValidationResult,
    plan: CandidatePlan,
    failures: List[RejectedCandidate],
    extra: Optional[Mapping[str, Any]] = None,
) -> ValidationResult:
    """Add planning rejections and failed render attempts to the diagnostics."""
    return replace(
        validation,
        diagnostics={
            **validation.diagnostics,
            "rejected_candidates": [item.describe() for item in plan.rejected],
            "failed_render_attempts": [item.describe() for item in failures],
            **(extra or {}),
        },
    )


def _atlas_base_candidate(
    candidates: Sequence[LayoutCandidate], page_format: str
) -> Optional[LayoutCandidate]:
    """Candidate whose map frame sizes the atlas sheets.

    Among the candidates on the smallest format (all too coarse for the
    whole territory): series orientation first, then the cheapest
    concession, then the score.
    """
    on_format = [item for item in candidates if item.page_format == page_format]
    if not on_format:
        return None
    return max(
        on_format,
        key=lambda item: (
            item.series_orientation in (None, item.orientation),
            -item.concession,
            item.score,
        ),
    )


def _tile_inputs(
    context: LayoutContext,
    content: ContentMeasurement,
    tile: AtlasTile,
    count: int,
    target_scale: int,
) -> Tuple[LayoutContext, ContentMeasurement]:
    """Context and measurement of one atlas sheet.

    The sheet shows only its tile, at the series target scale on the
    smallest format; its title names the sheet number, and the measured
    header text is replaced so that the planner sizes the header box for it.
    """
    identity = context.content.identity
    tile_identity = replace(
        identity, title="%s – list %d z %d" % (identity.title, tile.number, count)
    )
    config = context.config
    tile_config = replace(
        config,
        series_scale=target_scale,
        page_formats=(config.page_formats[0],),
        page_format=config.page_formats[0],
        atlas=False,
    )
    tile_context = replace(
        context,
        content=replace(
            context.content, identity=tile_identity, requested_bounds=tile.bounds
        ),
        config=tile_config,
        bounds=tile.bounds,
    )
    panel = content.panel
    if panel is not None:
        panel = replace(
            panel,
            text=replace(panel.text, header=header_text(context.site, tile_identity)),
        )
    return tile_context, replace(content, panel=panel)


__all__ = [
    "EngineSettings",
    "LEGACY_MAP",
    "LEGACY_PANEL",
    "LayoutEngine",
    "PAGE_A3",
    "create_candidates",
    "select_candidate",
]
