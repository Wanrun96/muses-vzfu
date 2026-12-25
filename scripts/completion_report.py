# SPDX-License-Identifier: GPL-3.0-only
"""Verify the original working sheets and document the scope of a VÚPOP update."""
import json
from pathlib import Path

import run_checks as qa
from partial_catalog import SKIPPED, SUPPORTED

MODE = "completed-vupop"
NOTICE = ("Pracovná verzia doplnená o VÚPOP. Pôvodných 29 listov zostalo bez zmeny. "
          "Pribudlo 10 listov bez nového výpočtu celého návrhu.")
CHECK = ("Pred schválením overte pôvodný návrh ciest, vetrolamov a spoločných zariadení "
         "voči novým údajom o pôde. Na zosúladenie všetkých výsledkov spustite celý výpočet.")


def verify_originals(root: Path) -> None:
    """Compare every reused PDF, PNG and layout record with the previous publication."""
    previous = json.loads((root / "tabulky/project_qa.json").read_text(encoding="utf-8-sig"))
    if previous.get("mode") not in {"without-vupop", MODE}:
        raise ValueError("Chýba kontrolný záznam pracovnej verzie bez VÚPOP.")
    for sheet in SUPPORTED:
        for path in qa.output_paths(root / "mapy", sheet):
            key = path.relative_to(root).as_posix()
            if not path.is_file() or qa.digest(path) != previous["outputs"].get(key):
                raise ValueError(f"Pôvodný súbor chýba alebo sa zmenil – {key}")


def embedded_sheets(project, root: Path) -> set[str]:
    """Recognize generated sheets by their picture IDs, even if a layout was renamed."""
    from qgis.core import QgsLayoutItemPicture

    ids = {f"mapy/{sheet}.pdf": sheet for sheet in qa.CATALOG}
    attached = {Path(path) for path in project.attachedFiles()}
    found = set()
    for layout in project.layoutManager().printLayouts():
        for item in layout.items():
            if not isinstance(item, QgsLayoutItemPicture) or item.id() not in ids:
                continue
            sheet = ids[item.id()]
            picture = Path(item.picturePath())
            _, preview, _ = qa.output_paths(root / "mapy", sheet)
            if item.isMissingImage() or picture not in attached or qa.digest(picture) != qa.digest(preview):
                raise ValueError(f"Vložený náhľad nezodpovedá súboru v priečinku mapy – {layout.name()}")
            found.add(sheet)
    return found


def scope_lines() -> list[str]:
    return [
        "", f"**{NOTICE}**", "",
        "## Rozsah doplnenia", "",
        ("Do projektu pribudli vrstvy BPEJ a LPIS. Pre existujúce hony sa určili funkcie "
        "a podľa podmienok sa doplnilo opatrenie OP 6. Hranice honov sa nemenili. "
        "Plochy OP 6 sa preto môžu prekrývať s pôvodnými honmi. Tieto prieniky treba preveriť. "
        "Aktualizované tabuľky obsahujú [funkcie honov](tabulky/VZFU_hony.csv), "
        "výmery podľa [BPEJ](tabulky/BPEJ_vymery.csv) a [TPK](tabulky/A_UM5a_TPK_vymery.csv) a "
        "[bilanciu druhov pozemkov](tabulky/VZFU_bilancia_druhov.csv)."), "",
        ("Aktualizovaná bilancia stále vychádza z predbežnej mapy VM 1, vytvorenej bez LPIS. "
        "Koeficient ekologickej stability (KES), bilancia prvkov MÚSES a bilancia spoločných "
        "zariadení a opatrení (SZO) zostávajú predbežné. Cestná sieť zostala pôvodná "
        "a návrh vetrolamov sa nedopĺňal. Na pôvodných mapách preto ostáva "
        "označenie pracovnej verzie bez VÚPOP."), "",
        "### Doplnené mapové listy", "",
        *[f"- [{sheet}](mapy/{sheet}.pdf)" for sheet in SKIPPED],
    ]
