# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Transactional PDF + PNG export of one layout (QGIS-free orchestration)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, List, Sequence, Tuple

from ..exceptions import LayoutExportError
from ..models import ExportResult, OutputPaths
from .verify import read_png_size, verify_pdf, verify_png_size

_LOGGER = logging.getLogger(__name__)
BACKUP_SUFFIX = ".bak"


def _backup(path: Path) -> Path:
    return path.with_name(path.name + BACKUP_SUFFIX)


def publish_all(moves: Sequence[Tuple[Path, Path]]) -> None:
    """Move every ``(temporary, final)`` pair into place, or none of them.

    Existing finals are renamed to ``*.bak`` first; on any failure the new
    files already moved are removed and the backups restored.
    """
    backups: List[Tuple[Path, Path]] = []
    done: List[Path] = []
    try:
        for _, final in moves:
            if final.exists():
                backup = _backup(final)
                if backup.exists():
                    backup.unlink()
                final.replace(backup)
                backups.append((backup, final))
        for temporary, final in moves:
            temporary.replace(final)
            done.append(final)
    except OSError as error:
        for final in done:
            if final.exists():
                final.unlink()
        for backup, final in backups:
            backup.replace(final)
        raise LayoutExportError(
            "could not publish %s; previous outputs restored (%s)"
            % (", ".join(str(final) for _, final in moves), error)
        ) from error
    for backup, _ in backups:
        backup.unlink()


# A writer renders ``layout`` to ``path`` at ``dpi`` and returns (succeeded, status).
Writer = Callable[[Any, Path, int], Tuple[bool, Any]]


class ExportManager:
    """Writes both files to temporary paths, verifies them, then publishes both.

    Publishing is all-or-nothing: existing outputs are moved to backups
    first and restored if either new file cannot be moved into place, so a
    sheet never ends up with a new PDF next to a stale PNG. Temporary files
    left by an interrupted earlier run are removed before writing, so a
    writer that reports success without writing cannot pass verification
    with stale content.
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
        self._discard_temporary(paths)
        published = False
        try:
            self._write_pdf(layout, paths, pdf_dpi)
            png_size = self._write_png(layout, paths, page_size_mm, png_dpi)
            publish_all(
                ((paths.temporary_pdf, paths.pdf), (paths.temporary_png, paths.png))
            )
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
