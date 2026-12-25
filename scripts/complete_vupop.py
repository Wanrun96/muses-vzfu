# SPDX-License-Identifier: GPL-3.0-only
"""Fill the ten missing soil sheets in a copy, then publish only verified changes."""
import json
import shutil
import tempfile
from pathlib import Path

import completion_report as completion
import run_checks as qa
import yaml
from partial_catalog import SKIPPED, SUPPORTED
from source_catalog import GROUPS, VUPOP_UNAVAILABLE

SOURCE_MODE = Path("data/source_mode.json")
REPORT = Path("tabulky/project_qa.json")
SOIL = tuple(Path("data/raw") / (name + suffix) for name in GROUPS["vupop"]
             for suffix in (".geojson", ".geojson.source.json"))
TABLES = tuple(Path("tabulky") / name for name in (
    "A_UM5a_TPK_vymery.csv", "BPEJ_vymery.csv", "VZFU_hony.csv", "VZFU_bilancia_druhov.csv"))
RENDER = (("maps_all.py", ("4a", "4b", "4c")),
          ("maps_vzfu.py", ("A2", "A5a", "A5b", "A8a", "A8b", "C2a", "VYS")))


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sheets(catalog):
    return [path for sheet in catalog for path in qa.output_paths(Path("mapy"), sheet)]


def fix_export_paths(stage):
    """Keep the ten new layout reports portable when the staging folder goes away."""
    qa.portable_exports(stage, SKIPPED)


def check_closed(gpkg):
    for suffix in ("-wal", "-journal"):
        journal = Path(str(gpkg) + suffix)
        if journal.exists() and journal.stat().st_size:
            raise RuntimeError(f"Zatvorte projekt a úpravy súboru {gpkg.name} a skúste znova.")


def publish(root, stage, backup, updates):
    """Keep the original files together and roll back even a late Windows sharing error."""
    for rel, original in updates.items():
        dest = root / rel
        if (dest.resolve() != dest or (backup / rel).resolve() != backup / rel
                or not (stage / rel).is_file() or qa.stamp(dest) != original):
            raise ValueError(f"Súbor chýba alebo sa počas výpočtu zmenil – {rel}")
    backup.mkdir(parents=True, exist_ok=False)
    moved = []
    try:
        for rel, original in updates.items():
            dest, old = root / rel, backup / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if original is not None:
                old.parent.mkdir(parents=True, exist_ok=True)
                dest.replace(old)
            moved.append(rel)
            (stage / rel).replace(dest)
    except BaseException:
        for rel in reversed(moved):
            dest, old = root / rel, backup / rel
            if old.exists():
                old.replace(dest)
            elif dest.exists():
                dest.replace(stage / rel)
        raise


def prepare_site(site, root, stage):
    """Use the original query extent. Never resolve a staged output into the live project."""
    config = Path(site.SITE["_path"])
    settings = yaml.safe_load(config.read_text(encoding="utf-8-sig"))
    settings["pracovny_priecinok"] = "."
    settings["gpkg"] = Path(site.GPKG).name
    if settings.get("obvod_shp"):
        settings["obvod_shp"] = site.SRC_OBVOD
    target = stage / config.name
    target.write_text(yaml.safe_dump(settings, allow_unicode=True), encoding="utf-8")
    (stage / "data/raw").mkdir(parents=True)
    for rel in (*SOIL, Path("data/obvod_z_ku.gpkg")):
        if (root / rel).is_file():
            shutil.copy2(root / rel, stage / rel)
    return target


def copy_inputs(root, stage, project):
    # Reuse the terrain, network, proposal and verified maps. Raw imagery and
    # downloads for unrelated providers are not needed for this operation.
    shutil.copytree(root / "data", stage / "data", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("raw", "*-shm", "*-wal", "*-journal"))
    for source in (root / "data/raw").glob("*.geojson*"):
        rel = source.relative_to(root)
        if rel not in SOIL and source.is_file():
            shutil.copy2(source, stage / rel)
    shutil.copytree(root / "tabulky", stage / "tabulky", dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns(*(path.name for path in TABLES)))
    for rel in (project, *sheets(SUPPORTED)):
        (stage / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / rel, stage / rel)


def complete(site, env, run_id, state, run):
    root = Path(site.ROOT).resolve()
    project = Path(site.SITE["_slug"] + ".qgz")
    gpkg = Path("data") / Path(site.GPKG).name
    previous = read(root / REPORT)
    mode = previous["mode"]
    if (root / SOURCE_MODE).is_file() and read(root / SOURCE_MODE)["mode"] != mode:
        raise ValueError("Stav podkladov sa nezhoduje s posledným projektom.")
    if mode in (completion.MODE, "full") and not previous.get("skipped"):
        maps = qa.verify_maps(root / "mapy", {})
        if maps["incomplete"] or not (root / project).is_file():
            raise ValueError("Chýba projekt alebo niektoré súbory máp. Skontrolujte priečinok výsledkov.")
        state.update(mode=mode, added_maps=[], maps=maps)
        print("[VÚPOP] Projekt už obsahuje všetky mapy.")
        return 0
    if (mode != "without-vupop" or set(previous["skipped"]) != set(SKIPPED)
            or previous["project"] != project.name or not (root / project).is_file()
            or Path(site.GPKG).resolve(strict=True) != root / gpkg):
        raise ValueError("Vyberte uložený výpočet s 29 mapami bez VÚPOP.")
    state.update(mode=mode, skipped_maps=SKIPPED)
    changed = [gpkg, *SOIL, Path("data/source_qa.json"), *TABLES, *sheets(SKIPPED),
               project, Path("sprava.md"), REPORT, SOURCE_MODE]
    updates = {rel: qa.stamp(root / rel) for rel in changed}
    completion.verify_originals(root)
    with tempfile.TemporaryDirectory(prefix=".vupop-", dir=root.parent) as tmp:
        stage = Path(tmp)
        config = prepare_site(site, root, stage)
        child = dict(env, KP_SITE=str(config), KP_COMPLETE_VUPOP="1", MUSES_PROJECT_LAYOUTS="1")
        child.pop("KP_AUTO_WITHOUT_VUPOP", None)
        child.pop("KP_TERRAIN_MODE", None)
        print("[VÚPOP] Overujem BPEJ, veternú eróziu a LPIS.", flush=True)
        code = run("fetch.py", child, GROUPS["vupop"])
        if code == VUPOP_UNAVAILABLE:
            print("[VÚPOP] Služba stále neodpovedá. Pôvodný projekt zostal bez zmeny.")
            return code
        if code:
            raise RuntimeError("Nepodarilo sa overiť údaje VÚPOP.")
        check_closed(root / gpkg)
        print("[VÚPOP] Dopĺňam pôdne vrstvy a funkcie existujúcich honov.", flush=True)
        copy_inputs(root, stage, project)
        if run("complete_soil.py", child, ()):
            raise RuntimeError("Nepodarilo sa doplniť pôdne vrstvy a funkcie honov.")
        for script, keys in RENDER:
            if run(script, child, keys):
                raise RuntimeError(f"Nepodarilo sa vytvoriť mapy – {script}")
        checks = qa.verify_maps(stage / "mapy", {})
        if checks["incomplete"]:
            raise ValueError("Chýbajú platné mapy – " + ", ".join(checks["incomplete"]))
        fix_export_paths(stage)
        print("[VÚPOP] Overujem všetkých 39 máp a dopĺňam projekt QGIS.", flush=True)
        if run("publish_project.py", child, ()):
            raise RuntimeError("Nepodarilo sa doplniť projekt QGIS.")
        report = read(stage / REPORT)
        if (report["mode"] != completion.MODE or report["skipped"]
                or set(report["reused"]) != set(SUPPORTED) or report["project"] != project.name):
            raise ValueError("Neúplný výsledok doplnenia máp.")
        for rel in sheets(SUPPORTED):
            key = rel.as_posix()
            if report["outputs"][key] != previous["outputs"][key]:
                raise ValueError(f"Pôvodná mapa sa zmenila – {key}")
        sources = qa.input_manifest(stage)
        qa.write_json(stage / SOURCE_MODE, {"mode": completion.MODE, "run_id": run_id})
        completion.verify_originals(root)
        check_closed(root / gpkg)
        check_closed(stage / gpkg)
        backup = root / "backups" / run_id
        publish(root, stage, backup, updates)
        state.update(mode=completion.MODE, sources=sources, backup=str(backup),
                     project_report=str(root / REPORT), skipped_maps={}, added_maps=list(SKIPPED),
                     reused_maps=list(SUPPORTED), maps=checks)
    print("[VÚPOP] Doplnených 10 máp. Pôvodných 29 zostalo bez zmeny.")
    return 0
