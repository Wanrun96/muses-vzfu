# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Slovak and English messages for the processing launcher."""
import os

LANGUAGES = ("sk", "en")

EN_DESCRIPTION = """Run MÚSES and VZFU processing for one cadastral area in Slovakia.

    python-qgis run_en.py --site modra                 # all steps
    python-qgis run_en.py --site modra --steps mapy    # selected steps
    python-qgis run_en.py --site modra --from muses    # resume from a step
    python-qgis run_en.py --list                       # list steps

Each script runs in a separate process with its own QGIS initialization.
A failure while preparing the boundary or input layers stops processing.
Outputs: <working_directory>/mapy, tabulky, data; logs: <working_directory>/log/.
"""

EN_STEPS = {
    "obvod_ku": "boundary from cadastral area (when obvod_shp is absent)",
    "obvod": "project boundary, excluded areas and area table",
    "stiahnut": "download public data (VÚPOP, ŠGÚDŠ, ÚGKK, OSM, WMS)",
    "priprava": "import layers; terrain model, slope and aspect",
    "bpv": "estimate the terrain height offset to Bpv unless configured",
    "ls": "slope length and steepness factor; GRASS r.watershed",
    "vm1": "VM 1: current landscape structure and protected areas",
    "historia": "B_UM-7: historical land use from the Third Military Survey",
    "muses": "MÚSES proposal (VM 3), ecological stability and element records",
    "vzfu": "VZFU: roads, field blocks, facilities and balance tables",
    "mapy": "A3 map sheets (PDF and PNG previews)",
    "projekt": "QGIS project, explanatory note and verification report",
}

MESSAGES = {
    "sk": {
        "complete_help": "dopočítať iba 10 chýbajúcich máp po obnove VÚPOP",
        "complete_usage": "Použite --site <územie> --complete-vupop samostatne.",
        "complete_resume": "Po doplnení 10 máp zvoľte „Projekt a správa“ alebo „Celý výpočet“, ktorý zosúladí všetky návrhy s VÚPOP.",
        "partial_status": "Bez VÚPOP",
        "partial_run": "VÚPOP je nedostupný. Pokračujem bez údajov o pôde a LPIS. S ostatnými podkladmi možno vytvoriť najviac {count} z {total} máp.",
        "partial_resume": "Pokračujem s podkladmi bez VÚPOP. V tomto režime možno vytvoriť najviac {count} z {total} máp.",
        "language_help": "jazyk rozhrania (sk alebo en)",
        "site_help": "názov súboru v sites/ (bez .yaml) alebo cesta k nemu",
        "steps_help": "len tieto kroky",
        "from_help": "od tohto kroku po koniec",
        "list_help": "vypíše kroky",
        "grass_missing": "  !! GRASS nenájdený; LS faktor treba vypočítať samostatne (scripts/ls_grass.py).",
        "error_status": "CHYBA {code}",
        "site_status": "Územie: {name} ({code}), pracovný priečinok: {root}\nLog: {log}",
        "required_step_failed": "Krok je nutný na ďalšie spracovanie. Výpočet sa zastavil; podrobnosti sú v logu.",
        "done": "Hotovo.",
        "done_with_errors": "Hotovo s chybami: {scripts}; podrobnosti sú v logu.",
        "site_not_found": "Nastavenia územia '{name}' sa nenašli (priečinok sites/).",
        "site_required": "Nie je zvolené územie. Spustenie: python-qgis run.py --site <nazov> (alebo nastaviť KP_SITE).",
        "boundary_unreadable": "Hranicu obvodu nemožno otvoriť: {path}",
        "bpv_missing": "Chýba bpv_offset: spustiť --site <nazov> --steps bpv alebo zadať hodnotu v sites/*.yaml.",
    },
    "en": {
        "complete_help": "complete only the 10 missing sheets after VÚPOP recovers",
        "complete_usage": "Use --site <area> --complete-vupop alone.",
        "complete_resume": "After adding the 10 sheets, publish the project alone or run the full workflow to align all proposals with VÚPOP.",
        "partial_status": "Without VÚPOP",
        "partial_run": "VÚPOP is unavailable. With the other inputs, up to {count} of {total} sheets can be created without soil data or LPIS.",
        "partial_resume": "Resuming without VÚPOP. This mode supports up to {count} of {total} sheets.",
        "language_help": "interface language (sk or en)",
        "site_help": "configuration name in sites/ (without .yaml) or its path",
        "steps_help": "run only these steps",
        "from_help": "run from this step to the end",
        "list_help": "list processing steps",
        "grass_missing": "  !! GRASS was not found; calculate the LS factor separately (scripts/ls_grass.py).",
        "error_status": "ERROR {code}",
        "site_status": "Area: {name} ({code}), working directory: {root}\nLog: {log}",
        "required_step_failed": "This step is required for subsequent processing. Processing stopped; see the log for details.",
        "done": "Done.",
        "done_with_errors": "Completed with errors: {scripts}; see the log for details.",
        "site_not_found": "Area configuration '{name}' was not found (sites/ directory).",
        "site_required": "No area selected. Run: python-qgis run_en.py --site <name> (or set KP_SITE).",
        "boundary_unreadable": "Cannot open the project boundary: {path}",
        "bpv_missing": "Missing bpv_offset: run --site <name> --steps bpv or set the value in sites/*.yaml.",
    },
}


def cli_text(key, language=None, **values):
    language = language or os.environ.get("KP_LANG", "sk")
    return MESSAGES.get(language, MESSAGES["sk"])[key].format(**values)
