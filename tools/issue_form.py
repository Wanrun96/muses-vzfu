# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Prečíta formulár žiadosti o výpočet máp (.github/ISSUE_TEMPLATE/vypocet-map.yml) z textu issue.

Vstup: premenná prostredia ISSUE_BODY. Výstup: riadky kľúč=hodnota pre $GITHUB_OUTPUT
(kod, nazov, obec, okres, kraj, autor) alebo chyba=<text> pri neplatnom formulári.
Hodnoty sa kontrolujú, lebo formulár môže vyplniť ktokoľvek.
"""
import os, re, sys

FIELDS = {
    "Kód katastrálneho územia": "kod",
    "Názov katastrálneho územia": "nazov",
    "Obec": "obec",
    "Okres": "okres",
    "Kraj": "kraj",
    "Autor na mapách": "autor",
}
KRAJE = {"Bratislavský", "Trnavský", "Trenčiansky", "Nitriansky", "Žilinský", "Banskobystrický", "Prešovský", "Košický"}
TEXT = re.compile(r"[^\W\d_][\w .,'()/-]{0,79}", re.UNICODE)     # písmená, číslice, medzery a bežné znaky


def parse(body):
    values, key = {}, None
    for line in body.replace("\r", "").split("\n"):
        m = re.match(r"^###\s+(.*?)\s*$", line)
        if m:
            key = FIELDS.get(m.group(1))
            continue
        if key and line.strip():
            values[key] = (values.get(key, "") + " " + line.strip()).strip()
    for k in FIELDS.values():
        if values.get(k) == "_No response_":
            values[k] = ""
    return values


def check(v):
    if not re.fullmatch(r"\d{6}", v.get("kod", "")):
        return "Kód k. ú. musí mať presne 6 číslic."
    for k, name in (("nazov", "názov k. ú."), ("okres", "okres")):
        if not TEXT.fullmatch(v.get(k, "")):
            return "Neplatný alebo chýbajúci údaj – %s." % name
    for k in ("obec", "autor"):
        if v.get(k) and not TEXT.fullmatch(v[k]):
            return "Neplatný údaj – %s (povolené sú písmená, číslice a bežné znaky, najviac 80)." % k
    if v.get("kraj") not in KRAJE:
        return "Neplatný kraj."
    return None


def main():
    v = parse(os.environ.get("ISSUE_BODY", ""))
    err = check(v)
    out = ["chyba=" + err] if err else ["%s=%s" % (k, v.get(k, "")) for k in FIELDS.values()]
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
