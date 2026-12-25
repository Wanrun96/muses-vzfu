# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Structured layout quality reports."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Optional

from .context import LayoutContext
from .geometry.scale import format_scale
from .models import (
    CheckStatus,
    ExportResult,
    LayoutCandidate,
    Template,
    ValidationResult,
    concession_names,
)

LEGACY_WARNING = "legacy fallback selected"


def build_layout_report(
    candidate: LayoutCandidate,
    map_code: str,
    validation: str,
    pdf_status: str,
    png_status: str,
    warnings: Optional[list] = None,
    invalid_overlaps: Optional[int] = None,
) -> dict:
    """Create the stable JSON report shape for one rendered sheet."""
    return {
        "map_code": map_code,
        "layout_template": candidate.template.value,
        "page_format": candidate.page_format,
        "orientation": candidate.orientation.value,
        "scale": candidate.scale,
        "map_area_ratio": round(candidate.map_area_ratio, 6),
        "extent_fill_ratio": round(candidate.extent_fill_ratio, 6),
        "unused_page_area_ratio": round(candidate.unused_page_area_ratio, 6),
        "legend_columns": candidate.legend_columns,
        "legend_font_size": None,
        "territory_clipped": False,
        "legend_overflow": False,
        "invalid_overlaps": invalid_overlaps,
        "overlap_validation": (
            "complete" if invalid_overlaps is not None else "not_comprehensive"
        ),
        "missing_required_elements": [],
        "layout_score": round(candidate.score, 6),
        "validation": validation,
        "warnings": list(warnings or ()),
        "rejection_reasons": list(candidate.rejection_reasons),
        "export": {"pdf": pdf_status, "png": png_status},
    }


def write_layout_report(path: Path, report: Mapping[str, Any]) -> None:
    """Write a report atomically so a failed write cannot leave partial JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def _failed(validation: ValidationResult, name: str) -> Optional[bool]:
    """True/False from an executed check; None if the check did not run."""
    check = validation.check(name)
    if check is None or check.status == CheckStatus.NOT_CHECKED:
        return None
    return check.failed


def scale_warning(candidate: LayoutCandidate) -> Optional[str]:
    """Notice when the sheet could not keep the series target scale."""
    if candidate.meets_target:
        return None
    return "scale 1:%s is coarser than the series target 1:%s" % (
        format_scale(candidate.scale),
        format_scale(candidate.target_scale),
    )


def report_warnings(candidate: LayoutCandidate, validation: ValidationResult) -> list:
    """Legacy fallback and scale notices plus every explicitly skipped check."""
    warnings = [LEGACY_WARNING] if candidate.template == Template.LEGACY else []
    notice = scale_warning(candidate)
    if notice:
        warnings.append(notice)
    for check in validation.checks:
        if check.status == CheckStatus.NOT_CHECKED:
            warnings.extend(check.details or ("%s not checked" % check.name,))
        elif check.name == "content_protection" and not check.failed:
            warnings.extend(check.details)  # unavoidable coverage of content
    return warnings


def _rounded(value: Any, digits: int = 4) -> Any:
    return round(value, digits) if isinstance(value, float) else value


def build_sheet_report(
    context: LayoutContext,
    candidate: LayoutCandidate,
    validation: ValidationResult,
    exports: ExportResult,
) -> dict:
    """Report populated only from executed validation and verified exports."""
    report = build_layout_report(
        candidate,
        context.content.identity.code,
        validation.status,
        exports.pdf_status,
        exports.png_status,
        warnings=report_warnings(candidate, validation),
        invalid_overlaps=validation.invalid_overlaps,
    )
    report["map_title"] = context.content.identity.title
    report["legend_font_size"] = (
        candidate.legend_font_size
        if candidate.legend_font_size is not None
        else context.config.effective_legend_font_size
    )
    report["target_scale"] = candidate.target_scale
    report["concessions"] = list(concession_names(candidate.concession))
    report["territory_size_mm2"] = round(candidate.territory_size_mm2, 2)
    # Printed territory relative to the map frame: what the reader actually
    # sees of the study area, not only how large the frame is.
    report["territory_frame_share"] = round(
        candidate.territory_size_mm2 / candidate.map_rect.area, 4
    )
    diagnostics = validation.diagnostics
    for key in ("panel_fill_ratio", "map_content_share"):
        report[key] = _rounded(diagnostics.get(key))
    report["decorations"] = dict(diagnostics.get("decorations", {}))
    report["rejected_candidates"] = list(diagnostics.get("rejected_candidates", []))
    report["failed_render_attempts"] = list(
        diagnostics.get("failed_render_attempts", [])
    )
    if diagnostics.get("atlas_sheets"):
        report["atlas_sheets"] = list(diagnostics["atlas_sheets"])
    report["territory_clipped"] = _failed(validation, "territory_extent")
    report["legend_overflow"] = _failed(validation, "legend_fit")
    report["missing_required_elements"] = list(validation.missing_required_elements)
    report["checks"] = validation.as_dict()
    report["export"]["pdf_path"] = str(exports.pdf_path)
    report["export"]["png_path"] = str(exports.png_path)
    return report


class ReportWriter:
    """Writes ``<name>.layout.json`` next to the exported PDF."""

    def write(
        self,
        context: LayoutContext,
        candidate: LayoutCandidate,
        validation: ValidationResult,
        exports: ExportResult,
    ) -> dict:
        report = build_sheet_report(context, candidate, validation, exports)
        write_layout_report(exports.paths.report, report)
        return report
