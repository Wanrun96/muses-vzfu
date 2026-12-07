# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Transactional PDF + PNG export of one layout (QGIS-free orchestration)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Tuple

from ..exceptions import LayoutExportError
from ..models import ExportResult, OutputPaths
from .verify import read_png_size, verify_pdf, verify_png_size

_LOGGER = logging.getLogger(__name__)

# A writer renders ``layout`` to ``path`` at ``dpi`` and returns (succeeded, status).
Writer = Callable[[Any, Path, int], Tuple[bool, Any]]


class ExportManager:
    """Writes both files to temporary paths, verifies them, then publishes both.

    Final files are replaced only when both exports are verified; on any
    failure the temporary files are removed and earlier outputs stay intact.
    """

    def __init__(self, pdf_writer: Writer, png_writer: Writer) -> None:
        self._pdf_writer = pdf_writer
        self._png_writer = png_writer

    def export(
        self,
        layout: Any,
        paths: OutputPaths,
        page_size_mm: Tuple[float, float],
        pdf_dpi: int,
        png_dpi: int,
    ) -> ExportResult:
        paths.pdf.parent.mkdir(parents=True, exist_ok=True)
        paths.png.parent.mkdir(parents=True, exist_ok=True)
        published = False
        try:
            self._write_pdf(layout, paths, pdf_dpi)
            png_size = self._write_png(layout, paths, page_size_mm, png_dpi)
            paths.temporary_pdf.replace(paths.pdf)
            paths.temporary_png.replace(paths.png)
            published = True
        finally:
            if not published:
                self._discard_temporary(paths)
        return ExportResult(
            paths=paths,
            pdf_status="success",
            png_status="success",
            pdf_dpi=pdf_dpi,
            png_dpi=png_dpi,
            png_size_px=png_size,
        )

    def _write_pdf(self, layout: Any, paths: OutputPaths, dpi: int) -> None:
        succeeded, status = self._pdf_writer(layout, paths.temporary_pdf, dpi)
        if not succeeded:
            raise LayoutExportError(
                "PDF export failed for %s (status %s)" % (paths.pdf, status)
            )
        verify_pdf(paths.temporary_pdf, paths.pdf)

    def _write_png(
        self,
        layout: Any,
        paths: OutputPaths,
        page_size_mm: Tuple[float, float],
        dpi: int,
    ) -> Tuple[int, int]:
        succeeded, status = self._png_writer(layout, paths.temporary_png, dpi)
        if not succeeded:
            raise LayoutExportError(
                "PNG export failed for %s (status %s)" % (paths.png, status)
            )
        size = read_png_size(paths.temporary_png, paths.png)
        verify_png_size(size, page_size_mm, dpi)
        return size

    @staticmethod
    def _discard_temporary(paths: OutputPaths) -> None:
        for path in (paths.temporary_pdf, paths.temporary_png):
            if path.exists():
                path.unlink()
                _LOGGER.debug("removed incomplete export %s", path)
