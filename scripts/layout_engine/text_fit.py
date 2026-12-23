# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Measured text wrapping and stacking of text blocks (QGIS-free).

The rendering layer provides real ``TextMetrics`` (QGIS label measurement);
``EstimatedTextMetrics`` is a deterministic stand-in for pure tests. Planning
and rendering wrap with the same function, so the heights planned for a
block are the heights QGIS draws.
"""

from __future__ import annotations

from typing import List, Protocol


class TextMetrics(Protocol):
    """Rendered text size in layout millimetres."""

    def width(self, line: str, size: float, bold: bool, italic: bool) -> float: ...

    def height(self, text: str, size: float, bold: bool, italic: bool) -> float: ...


class EstimatedTextMetrics:
    """QGIS-free estimate consistent with ``text.wrap_to_box``."""

    # Arial in QGIS: 7 pt renders 3.46 mm per line, i.e. 0.494 mm per point.
    LINE_HEIGHT_PER_PT = 0.494

    def width(self, line: str, size: float, bold: bool, italic: bool) -> float:
        return len(line) * size / 5.2

    def height(self, text: str, size: float, bold: bool, italic: bool) -> float:
        return len(text.split("\n")) * size * self.LINE_HEIGHT_PER_PT


def fit_text(
    text: str,
    width_mm: float,
    size: float,
    metrics: TextMetrics,
    bold: bool = False,
    italic: bool = False,
) -> str:
    """Greedy word wrap so that every line's measured width fits ``width_mm``.

    Explicit line breaks are kept. A single word wider than the box stays on
    its own line; the text-fit check then reports it.
    """
    lines: List[str] = []
    for paragraph in text.splitlines() or [""]:
        current = ""
        for word in paragraph.split():
            trial = word if not current else current + " " + word
            if current and metrics.width(trial, size, bold, italic) > width_mm:
                lines.append(current)
                current = word
            else:
                current = trial
        lines.append(current)
    return "\n".join(lines)


def text_height(
    text: str,
    width_mm: float,
    size: float,
    metrics: TextMetrics,
    bold: bool = False,
    italic: bool = False,
) -> float:
    """Height of ``text`` wrapped by ``fit_text`` to ``width_mm``."""
    return metrics.height(
        fit_text(text, width_mm, size, metrics, bold, italic), size, bold, italic
    )
