# SPDX-License-Identifier: GPL-3.0-only
"""Separate proposed fields (Hon) from isolated remnants (Z) in maps and audits."""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class HonSummary:
    count: int
    area: float
    maximum: float
    remnant_count: int
    remnant_area: float

    def description(self):
        if not self.count:
            return "V obvode nie sú vymedzené samostatné hony."
        return f"Počet honov {self.count}, najväčší hon má výmeru {self.maximum:.1f} ha.".replace(".", ",", 1)

    def remnant_note(self):
        if not self.remnant_count:
            return ""
        codes = "Z 1" if self.remnant_count == 1 else f"Z 1 – {self.remnant_count}"
        area = f"{self.remnant_area:.1f}".replace(".", ",")
        return f"{codes} – izolované zvyšky určené na zatrávnenie ({area} ha)."


def summarize_hony(rows):
    """Use the same codes for features and table rows. Areas are in hectares."""
    fields = []
    remnants = []
    seen = set()
    for code, area in rows:
        kind, _, number = str(code).partition(" ")
        if (kind not in ("Hon", "Z") or not number.isdigit() or code in seen
                or not math.isfinite(area) or area < 0):
            raise ValueError(f"Invalid field or remnant: {code} ({area} ha)")
        seen.add(code)
        (fields if kind == "Hon" else remnants).append(area)
    return HonSummary(len(fields), math.fsum(fields), max(fields, default=0.0),
                      len(remnants), math.fsum(remnants))


def check_hony(features, table):
    """Verify every code and area using the precision of VZFU_hony.csv."""
    features = list(features)
    summary = summarize_hony(features)
    expected = sorted((code, round(area, 2)) for code, area in features)
    if expected != sorted(table):
        raise ValueError("Field codes or areas differ between GeoPackage and CSV")
    return summary
