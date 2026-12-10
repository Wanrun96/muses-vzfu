# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""ISO 216 page formats used by the sheet templates (millimetres, landscape)."""

from __future__ import annotations

from typing import Tuple

# (width, height) of the landscape page; portrait templates swap them.
PAGE_FORMATS = {
    "A3": (420.0, 297.0),
    "A2": (594.0, 420.0),
    "A1": (841.0, 594.0),
    "A0": (1189.0, 841.0),
}
# Smaller formats first: the order in which larger paper is tried.
FORMAT_ORDER = ("A3", "A2", "A1", "A0")
DEFAULT_FORMAT = "A3"


def landscape_size(page_format: str) -> Tuple[float, float]:
    """(width, height) in mm of ``page_format`` in landscape orientation."""
    try:
        return PAGE_FORMATS[page_format]
    except KeyError:
        raise ValueError("unsupported page format %s" % page_format) from None


def portrait_size(page_format: str) -> Tuple[float, float]:
    width, height = landscape_size(page_format)
    return height, width
