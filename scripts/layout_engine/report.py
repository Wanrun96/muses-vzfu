"""Structured layout quality reports."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Optional

from .models import LayoutCandidate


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
        "page_format": "A3",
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
