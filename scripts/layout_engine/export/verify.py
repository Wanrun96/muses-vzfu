# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Verification of exported files: headers and raster dimensions."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Tuple

from ..exceptions import LayoutExportError

PDF_SIGNATURE = b"%PDF-"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
DIMENSION_TOLERANCE = 0.02


def verify_pdf(path: Path, reported_path: Path) -> None:
    """Raise unless ``path`` is a non-empty file starting with the PDF signature."""
    if not path.is_file() or path.stat().st_size == 0:
        raise LayoutExportError(
            "PDF export produced an invalid file: %s" % reported_path
        )
    with path.open("rb") as handle:
        if handle.read(len(PDF_SIGNATURE)) != PDF_SIGNATURE:
            raise LayoutExportError(
                "PDF export produced an invalid file: %s" % reported_path
            )


def read_png_size(path: Path, reported_path: Path) -> Tuple[int, int]:
    """Pixel size from the PNG IHDR chunk; raise if the file is not a PNG."""
    with path.open("rb") as handle:
        header = handle.read(24)
    if len(header) != 24 or header[:8] != PNG_SIGNATURE or path.stat().st_size == 0:
        raise LayoutExportError(
            "PNG export produced an invalid file: %s" % reported_path
        )
    width, height = struct.unpack(">II", header[16:24])
    return width, height


def expected_pixels(page_mm: Tuple[float, float], dpi: int) -> Tuple[int, int]:
    return round(page_mm[0] * dpi / 25.4), round(page_mm[1] * dpi / 25.4)


def verify_png_size(
    size: Tuple[int, int], page_mm: Tuple[float, float], dpi: int
) -> None:
    """Raise unless the image is the page size at ``dpi`` within 2 %."""
    expected_width, expected_height = expected_pixels(page_mm, dpi)
    if (
        abs(size[0] - expected_width) > expected_width * DIMENSION_TOLERANCE
        or abs(size[1] - expected_height) > expected_height * DIMENSION_TOLERANCE
    ):
        raise LayoutExportError(
            "PNG dimensions do not match the selected A3 page: %s x %s" % size
        )
