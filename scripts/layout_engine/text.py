# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Pure text composition and wrapping rules of the sheet template."""

from __future__ import annotations

import textwrap
from typing import Iterable, List, Optional, Sequence

from .geometry.scale import format_scale
from .models import SheetConfig, SiteMetadata
from .templates.blocks import HeaderText

NOTE_CHARS_PER_LINE = 50
NOTES_FONT_SIZE = 7
NOTE_LINE_HEIGHT_MM = 3.4
NOTES_BLOCK_PADDING_MM = 2.0


def wrap_legend_label(text: Optional[str], width: int = 58) -> Optional[str]:
    """Wrap a legend label with ``~`` (the legend's wrap string); keep falsy values.

    Idempotent: existing ``~`` breaks are undone first, so wrapping an already
    wrapped label gives the same result (errors/E10: every render attempt
    wrapped the label again and it ended up one word per line).
    """
    return "~".join(textwrap.wrap(text.replace("~", " "), width)) if text else text


def wrap_to_box(value: str, width_mm: float, font_size: float) -> str:
    """Hard-wrap text to the character count that fits ``width_mm`` at ``font_size``.

    Uses the template's empirical 5.2 characters per mm·pt estimate; QGIS then
    verifies the real rendered size.
    """
    max_chars = max(8, int(width_mm * 5.2 / font_size))
    lines: List[str] = []
    for line in value.splitlines():
        lines.extend(
            textwrap.wrap(
                line, width=max_chars, break_long_words=True, break_on_hyphens=False
            )
            or [""]
        )
    return "\n".join(lines)


def estimate_notes_height(notes: Sequence[str]) -> float:
    """Height (mm) reserved for the notes block under the legend; 0 without notes."""
    if not notes:
        return 0
    line_count = sum(
        max(1, (len(str(note)) + NOTE_CHARS_PER_LINE - 1) // NOTE_CHARS_PER_LINE)
        for note in notes
    )
    return NOTE_LINE_HEIGHT_MM * line_count + NOTES_BLOCK_PADDING_MM


def notes_text(notes: Iterable[str]) -> str:
    return "Poznámky:\n" + "\n".join(notes)


def is_raster_band_label(text: str) -> bool:
    """True for generic raster legend entries (band names, RGB) that are hidden."""
    return (
        text.startswith("Band")
        or text in ("RGB",)
        or text.startswith(("Red", "Green", "Blue"))
        or text.strip() == ""
    )


def project_title(site: SiteMetadata) -> str:
    return "Projekt pozemkových úprav\nv obvode PPÚ k. ú. %s" % site.cadastral_name


def header_text(site: SiteMetadata, identity: SheetConfig) -> HeaderText:
    return HeaderText(
        project_title=project_title(site),
        head=identity.head,
        part=identity.part,
        designation="%s %s" % (identity.kind, identity.code),
        title=identity.title,
    )


def metadata_text(site: SiteMetadata, scale: int, page_format: str = "A3") -> str:
    """Multi-line information block (cadastre, CRS, scale, format, date, author)."""
    return (
        "Katastrálne územie: %s (%s)\nObec: %s%s\nOkres: %s\nKraj: %s\n"
        "Súradnicový systém: S-JTSK (EPSG:5514), Křovák\n"
        "Výškový systém: Bpv\nMierka: 1 : %s\nFormát: %s\n"
        "Dátum: %s\nVypracoval: %s"
        % (
            site.cadastral_name,
            site.cadastral_code,
            site.municipality,
            " (%s)" % site.municipality_code if site.municipality_code else "",
            site.district,
            site.region,
            format_scale(scale),
            page_format,
            site.date,
            site.author,
        )
    )


def scale_label(scale: int) -> str:
    return "M 1 : %s" % format_scale(scale)
