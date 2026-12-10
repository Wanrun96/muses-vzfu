# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Output path rules: ``<OUT>/<name>.pdf``, ``<OUT>/nahlad/<name>.png``, report JSON."""

from __future__ import annotations

from pathlib import Path
from typing import Union

from ..exceptions import LayoutExportError
from ..models import OutputPaths

PREVIEW_DIRECTORY = "nahlad"
REPORT_SUFFIX = ".layout.json"


def _temporary(path: Path) -> Path:
    return path.with_name(path.stem + ".tmp" + path.suffix)


def resolve_output_paths(
    output_dir: Union[str, Path], name: Union[str, Path]
) -> OutputPaths:
    """Paths of one sheet; ``name`` must be relative and stay inside ``output_dir``."""
    relative = Path(name)
    # ``anchor`` also catches rooted names such as "/x" on Windows, which are
    # not ``is_absolute()`` there but would replace the output directory.
    if relative.is_absolute() or relative.anchor or ".." in relative.parts:
        raise LayoutExportError("output name must stay inside the map directory")
    root = Path(output_dir)
    pdf = root / relative.with_suffix(".pdf")
    png = root / PREVIEW_DIRECTORY / relative.with_suffix(".png")
    return OutputPaths(
        pdf=pdf,
        png=png,
        report=root / relative.with_suffix(REPORT_SUFFIX),
        temporary_pdf=_temporary(pdf),
        temporary_png=_temporary(png),
    )
