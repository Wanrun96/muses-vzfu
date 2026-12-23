# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Vytvorí sites/<nazov>.yaml z parametrov spustenia GitHub Actions a vypíše názov konfigurácie.

Premenné prostredia: KU_KOD, KU_NAZOV, KU_OBEC, KU_OKRES, KU_KRAJ, AUTOR.
Ak je zadaná SITE (existujúca konfigurácia v sites/), použije sa tá a nič sa nevytvára.
Bez SITE aj bez kódu k. ú. sa použije príklad modra.
"""
import datetime, os, re, sys, unicodedata
import yaml

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MONTHS = ["január", "február", "marec", "apríl", "máj", "jún", "júl", "august", "september", "október", "november", "december"]


def slug(text):
    ascii_ = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", ascii_.lower()).strip("_")


def main():
    env = lambda k: os.environ.get(k, "").strip()
    site = env("SITE") or ("" if env("KU_KOD") else "modra")
    if site:
        name = site[:-5] if site.endswith(".yaml") else site
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or not os.path.isfile(os.path.join(REPO, "sites", name + ".yaml")):
            sys.exit("Konfigurácia sites/%s.yaml neexistuje." % name)
        print(name)
        return
    kod, nazov = env("KU_KOD"), env("KU_NAZOV")
    if not re.fullmatch(r"\d{6}", kod):
        sys.exit("Kód k. ú. musí mať 6 číslic, zadané: %r" % kod)
    missing = [n for n, k in (("názov k. ú.", "KU_NAZOV"), ("okres", "KU_OKRES"), ("kraj", "KU_KRAJ")) if not env(k)]
    if missing:
        sys.exit("Chýba: " + ", ".join(missing))
    name = "gh_" + (slug(nazov) or kod)
    today = datetime.date.today()
    cfg = {
        "ku": {"nazov": nazov, "kod": kod, "obec": env("KU_OBEC") or nazov,
               "okres": env("KU_OKRES"), "kraj": env("KU_KRAJ")},
        "autor": env("AUTOR") or "automatické spracovanie muses-vzfu",
        "datum": today.strftime("%m/%Y"),
        "datum_text": "%s %d" % (MONTHS[today.month - 1], today.year),
        "rok": str(today.year),
    }
    with open(os.path.join(REPO, "sites", name + ".yaml"), "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)
    print(name)


if __name__ == "__main__":
    main()
