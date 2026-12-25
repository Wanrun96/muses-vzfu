# SPDX-License-Identifier: GPL-3.0-only
"""Create a relocatable QGIS working project and a Slovak verification note."""
import csv
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import sys

from common import CRS, GPKG, KU, RAST, ROOT, SITE, TAB, cfg, gpkg_layer
from site_cfg import WITHOUT_VUPOP
from build_helpers import source_coverage
from cadastral import source_notes
from review_store import compare
from qgis.core import (
    Qgis, QgsCategorizedSymbolRenderer, QgsFillSymbol, QgsLineSymbol, QgsProject,
    QgsRasterLayer, QgsReferencedRectangle, QgsRendererCategory, QgsSingleSymbolRenderer,
    QgsVectorLayer,
)

import run_checks as qa
import completion_report as completion
from partial_catalog import SUPPORTED, automatic_partial
from project_sheets import add_sheet_layouts, verify_sheet_layouts

WORK = Path(ROOT)
SHEETS = SUPPORTED if WITHOUT_VUPOP else qa.CATALOG
COMPLETED = not WITHOUT_VUPOP and os.environ.get("KP_COMPLETE_VUPOP") == "1"
INCLUDE_LAYOUTS = COMPLETED or os.environ.get("MUSES_PROJECT_LAYOUTS") == "1"
TABLES = Path(TAB)
DERIVED = not cfg("obvod_shp")
BOUNDARY = "Odvodený obvod z hranice k. ú." if DERIVED else "Obvod PPÚ zo zadania"
BOUNDARY_LAYERS = (
    ("obvod", BOUNDARY, "#ae2543", True),
    ("vylucene", "Vylúčené plochy", "#6a7077", False),
    ("obvod_cast", "Samostatné časti", "#ae2543", False),
)
GROUPS = (
    ("MÚSES", (
        ("biocentra", "Biocentrá", "#205e38", True),
        ("biokoridory", "Biokoridory", "#2c8a83", True),
        ("interakcne", "Interakčné prvky", "#679b30", True),
        ("opatrenia", "Opatrenia", "#c79c36", False),
        ("ppv", "Potenciálna prirodzená vegetácia", "#57934c", False),
    )),
    ("VZFU", (
        ("cesty_navrh", "Návrh cestnej siete", "#a14f21", True),
        ("hony", "Hony", "#b48735", False),
        ("szo", "Spoločné a verejné zariadenia", "#9772b2", False),
        ("ochranne_pasma", "Ochranné pásma", "#bf6578", False),
    )),
    ("Podklady", (
        ("chranene", "Chránené územia podľa OSM", "#6f5891", False),
        ("vm1", "Súčasná krajinná štruktúra", "#bcb28e", True),
        ("hist_vyuzitie", "Historické využitie", "#ae905e", False),
        ("bpej", "BPEJ", "#b2896d", False),
        ("lpis", "LPIS", "#d0b570", False),
        ("geologia50", "Geologická mapa", "#9772b2", False),
        ("igr50", "Inžinierskogeologické rajóny", "#9772b2", False),
    )),
)
RASTERS = (("hillshade", "Tieňovaný reliéf"), ("dmr_10m", "DMR 10 m"),
           ("sklon_deg", "Sklon reliéfu"), ("dlzka_svahu", "Faktor LS"),
           ("hist_trieda", "Interpretácia III. vojenského mapovania"))


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def symbol(key, color):
    if key == "cesty_navrh":
        return QgsLineSymbol.createSimple({"color": color, "width": "0.65"})
    if key in ("obvod", "obvod_cast"):
        return QgsFillSymbol.createSimple({"style": "no", "outline_color": color, "outline_width": "0.75"})
    return QgsFillSymbol.createSimple({"color": color, "outline_color": color, "outline_width": "0.12"})


def style(layer, key, color):
    if key == "vm1":
        with (WORK / "data/vm1_classes.csv").open(encoding="utf-8") as file:
            cats = [QgsRendererCategory(int(code), symbol(key, fill), name) for code, name, fill in csv.reader(file)]
        layer.setRenderer(QgsCategorizedSymbolRenderer("kod", cats))
    elif key == "ppv":
        cats = [QgsRendererCategory(code, symbol(key, fill), name)
                for code, (name, fill) in read(WORK / "data/ppv_classes.json").items()]
        layer.setRenderer(QgsCategorizedSymbolRenderer("kod", cats))
    elif key == "hist_vyuzitie":
        colors = {"les": "#74a274", "lúky a pasienky": "#b5de7a", "orná pôda": "#f7e59a",
                  "vodné toky": "#2b7bd6", "zastavané plochy (domy, dvory)": "#b78d7f"}
        categories = []
        for value in sorted({str(f["kat"]) for f in layer.getFeatures()}):
            fill = symbol(key, colors.get(value, color))
            if value.startswith("nerozpoznané"):
                fill = QgsFillSymbol.createSimple({"style": "b_diagonal", "color": "#79647f",
                                                   "outline_color": "#79647f", "outline_width": "0.12"})
            categories.append(QgsRendererCategory(value, fill, value))
        layer.setRenderer(QgsCategorizedSymbolRenderer("kat", categories))
    else:
        layer.setRenderer(QgsSingleSymbolRenderer(symbol(key, color)))
    if key not in ("obvod", "obvod_cast", "cesty_navrh"):
        layer.setOpacity(0.74)


def attach(project, group, layer, visible):
    if not layer.isValid() or layer.crs() != CRS:
        raise RuntimeError(f"{layer.name()}: missing layer or wrong CRS")
    project.addMapLayer(layer, False)
    group.addLayer(layer).setItemVisibilityChecked(visible)


def publish(preview=False):
    project = QgsProject()
    target = WORK / (("podklady" if preview else SITE["_slug"]) + ".qgz")
    completing = COMPLETED and not preview
    if completing:
        completion.verify_originals(WORK)
        if target.is_file():
            if not project.read(str(target)):
                raise RuntimeError(f"Nepodarilo sa otvoriť pôvodný projekt {target.name}. {project.error()}")
            missing = [layer.name() for layer in project.mapLayers().values() if not layer.isValid()]
            if missing:
                raise RuntimeError("Skontrolujte zdroje vrstiev pôvodného projektu – " + ", ".join(missing))
    # Keep manual layers, styling, layout edits and visibility when extending an existing project.
    existing = list(project.mapLayers().values())
    generated = {layer.customProperty("muses/source"): layer for layer in existing}
    rasters = {Path(layer.source()) for layer in existing if isinstance(layer, QgsRasterLayer)}
    reviewed = {layer.customProperty("muses/accepted") for layer in existing}
    tree = project.layerTreeRoot()
    title = "Podklady" if preview else "MÚSES a VZFU"
    if WITHOUT_VUPOP:
        title += " · pracovná verzia bez VÚPOP"
    elif completing:
        title += " · pracovná verzia doplnená o VÚPOP"
    project.setTitle(f"{title} · {KU['nazov']} ({KU['kod']})")
    project.setCrs(CRS)
    project.setFilePathStorage(Qgis.FilePathType.Relative)
    groups = [("Obvod", BOUNDARY_LAYERS)]
    if not preview:
        groups.extend(GROUPS)
    for name, layers in groups:
        group = tree.findGroup(name) or tree.addGroup(name)
        for key, label, color, visible in layers:
            if WITHOUT_VUPOP and key in ("bpej", "lpis"):
                continue
            if WITHOUT_VUPOP and key == "hony":
                label = "Hony bez určenia funkcie"
            if key in generated:
                if key == "hony" and generated[key].name() == "Hony bez určenia funkcie":
                    generated[key].setName(label)
                continue
            layer = gpkg_layer(key)
            layer.setName(label)
            layer.setCustomProperty("muses/source", key)
            layer.setReadOnly(True)
            style(layer, key, color)
            attach(project, group, layer, visible)
            if key == "obvod":
                extent = layer.extent()
                extent.scale(1.15)
                project.viewSettings().setDefaultViewExtent(QgsReferencedRectangle(extent, CRS))
    raster_group = tree.findGroup("Rastrové podklady") or tree.addGroup("Rastrové podklady")
    for key, label in RASTERS:
        file = Path(RAST) / (key + ".tif")
        if file in rasters or (preview and not file.is_file()):
            continue
        attach(project, raster_group, QgsRasterLayer(str(file), label), key == "hillshade")
    if not preview:
        accepted = WORK / "data/posudene.gpkg"
        if accepted.is_file():
            from osgeo import ogr
            db = ogr.Open(str(accepted))
            group = tree.findGroup("Posúdené prvky") or tree.insertGroup(0, "Posúdené prvky")
            for item in db:
                key = item.GetName()
                if key in reviewed:
                    continue
                layer = QgsVectorLayer(f"{accepted}|layername={key}", key, "ogr")
                layer.setCustomProperty("muses/accepted", key)
                attach(project, group, layer, False)
    links = {}
    if INCLUDE_LAYOUTS and not preview:
        retained = completion.embedded_sheets(project, WORK) if completing else set()
        links = add_sheet_layouts(project, WORK, (sheet for sheet in SHEETS if sheet not in retained))
    temporary = target.with_suffix(".new.qgz")
    if not project.write(str(temporary)):
        raise RuntimeError(project.error())
    count = len(project.mapLayers())
    project.clear()
    check = QgsProject()
    if (not check.read(str(temporary)) or len(check.mapLayers()) != count
            or any(not layer.isValid() for layer in check.mapLayers().values())):
        raise RuntimeError(f"Cannot reopen {temporary}")
    verify_sheet_layouts(check, links)
    if completing and completion.embedded_sheets(check, WORK) != set(SHEETS):
        raise RuntimeError("V projekte chýba niektorý z 39 mapových listov.")
    check.clear()
    if target.exists():
        archive = WORK / "backups" / datetime.now().strftime("project_%Y%m%d_%H%M%S_%f")
        archive.mkdir(parents=True, exist_ok=False)
        shutil.copy2(target, archive / target.name)
    temporary.replace(target)
    print("QGIS project", target, count, "layers", flush=True)
    return target, count


def report(target, count):
    from partial_catalog import SKIPPED, REUSED
    maps = (qa.verify_maps(WORK / "mapy", {}, catalog=SHEETS) if automatic_partial(WITHOUT_VUPOP)
            else qa.verify_maps(WORK / "mapy", {}))
    expected = SHEETS
    if set(maps["complete"]) != set(expected):
        raise ValueError("Sheet catalog does not match the selected mode")
    if not COMPLETED:
        qa.portable_exports(WORK, expected)
    ppv, history, kes, network = [read(TABLES / name) for name in
                                  ("ppv_qa.json", "history_qa.json", "kes.json", "network_qa.json")]
    if not ppv["passed"] or not history["passed"]:
        raise ValueError("Invalid PPV or historical coverage")
    source_counts = read(WORK / "data/source_qa.json")
    sources = qa.input_manifest(WORK, without_vupop=WITHOUT_VUPOP)
    balance = "VZFU_bilancia_druhov_pracovna.csv" if WITHOUT_VUPOP else "VZFU_bilancia_druhov.csv"
    with (TABLES / balance).open(encoding="utf-8-sig") as file:
        totals = list(csv.reader(file, delimiter=";"))[-1]
    unknown = sum(f.geometry().area() for f in gpkg_layer("hist_vyuzitie").getFeatures()
                  if str(f["kat"]).startswith("nerozpoznané"))
    area = ppv["boundary_m2"] / 10000
    boundary = next(gpkg_layer("obvod").getFeatures()).geometry()
    geological_layers = ("geologia50", "igr50", "hg50_vrchny", "kvarter", "hgr", "ig_rajon_atlas")
    coverage = {key: source_coverage(gpkg_layer(key), boundary) for key in geological_layers}
    checks = [
        "Overiť hranicu obvodu u zadávateľa." if DERIVED else "Skontrolovať súlad hranice so zadaním.",
        "Porovnať prvky MÚSES s okresným RÚSES a podkladmi ŠOP SR.",
        "V teréne overiť priechodnosť biokoridorov a prístup na pozemky vrátane križovaní.",
    ]
    if COMPLETED:
        checks[:0] = [completion.NOTICE, completion.CHECK]
    if unknown > history.get("tolerance_m2", 1.0):
        share = 100 * unknown / history["boundary_m2"]
        checks.append(f"Na historickej mape sa nepodarilo rozpoznať {unknown / 10000:.2f} ha "
                      f"({share:.1f} % obvodu). Zmeny výmer za celý obvod nemožno spoľahlivo vyčísliť. "
                      "Rozpoznané plochy treba overiť na origináli.")
    checks.extend(f"Zdroj {name} neobsahoval prvky v rozsahu dotazu." for name, n in source_counts.items() if not n)
    checks.extend(f"Vrstva {key} má prvky v okolí, v obvode však nepokrýva žiadnu plochu."
                  for key, values in coverage.items() if source_counts[key] and not values["features"])
    decisions = compare(WORK, GPKG)
    provenance = source_notes(WORK)
    raw_lines = sources.get("geologia50_linie.geojson", {}).get("features")
    imported_lines = source_counts.get("geologia50_linie")
    if raw_lines is not None and imported_lines is not None and raw_lines > imported_lines:
        provenance.append(f"Geologické línie ŠGÚDŠ · zo služby {raw_lines}, po vynechaní "
                          f"úplných duplicít {imported_lines}. Pôvodný súbor zostal nezmenený.")
    if decisions:
        checks.append("Mapy a bilancie vychádzajú z výpočtu. Posúdené varianty sú uložené samostatne.")
        for item in decisions:
            if item["manual_changed"] or item["automatic_changed"]:
                checks.append(f"Porovnať varianty {item['layer']} {item['code']} ({item['uid']}).")
    lines = [
        f"# MÚSES a VZFU pre k. ú. {KU['nazov']} ({KU['kod']})",
        "", f"Pracovný návrh pre okres {KU['okres']}. {BOUNDARY} má výmeru {area:.2f} ha.",
        "", "## Pôvodný KES a aktualizovaná bilancia" if COMPLETED else "## Súčasný stav a návrh", "",
        f"Koeficient ekologickej stability je v súčasnom stave {kes['kc']:.3f}. "
        f"Po realizácii navrhnutých opatrení vychádza {kes['kn']:.3f}.",
        f"Bilancia druhov pozemkov uvádza {totals[1]} ha pred návrhom a {totals[3]} ha po návrhu.",
        f"S verejnými cestami je pri geometrickej kontrole prepojených {network['connected']} "
        f"z {network['segments']} úsekov. Tolerancia napojenia je {network['tolerance_m']} m.",
        "", "## Kontrola výmer", "",
        "| Vrstva | Medzery (m²) | Prekryvy (m²) | Mimo obvodu (m²) |",
        "|---|---:|---:|---:|",
        *[f"| {label} | {data['missing_m2']:.3f} | {data['overlap_m2']:.3f} | {data['outside_m2']:.3f} |"
          for label, data in (("PPV", ppv), ("Historické využitie", history))],
        "", "## Pokrytie obvodu plošnými vrstvami ŠGÚDŠ", "",
        "Plocha je zjednotením prienikov prvkov s obvodom. Ak vrstva časť obvodu nepokrýva, "
        "nenasvedčuje to samo osebe neprítomnosti javu.", "",
        "| Vrstva | Pokrytie (%) | Pokrytá plocha (ha) | Bez pokrytia (ha) |",
        "|---|---:|---:|---:|",
        *[f"| {key} | {v['percent']:.2f} | {v['covered_ha']:.3f} | {v['uncovered_ha']:.3f} |"
          for key, v in coverage.items()],
        "", "## Odborné a terénne overenie", "", *["- " + item for item in checks],
        *[f"- {issue['code']} ({issue['layer']}, FID {issue['fid']}) — {issue['reason']}."
          for issue in network["issues"]],
        "", "## Zdroje a výstupy", "",
        "ÚGKK SR poskytol DMR a WMS podklady ZBGIS. "
        "Cesty, sídla a chránené územia vychádzajú z údajov © prispievateľov OpenStreetMap (ODbL).",
        "", *[f"- {note}" for note in provenance],
        "", *[f"- [{key}]({data['url']}) · {data['features']} prvkov · {data['downloaded_utc']}"
              for key, data in sources.items()],
        "", f"[Projekt QGIS]({target.name}) obsahuje {count} vrstiev. "
        f"Overených bolo {len(maps['complete'])} listov s náhľadmi.",
        "", "[Tabuľky](tabulky/) · [Mapy](mapy/) · [Záznam kontroly](tabulky/project_qa.json)",
    ]
    if INCLUDE_LAYOUTS:
        lines.extend(["", (f"V správcovi rozložení QGIS je {len(expected)} náhľadov A3. "
                           "Na tlač použite pôvodné PDF v priečinku [mapy](mapy/). "
                           "Pri prenose skopírujte celý priečinok projektu.")])
    reused = list(REUSED) if WITHOUT_VUPOP and not automatic_partial(WITHOUT_VUPOP) else []
    if COMPLETED:
        reused = list(SUPPORTED)
        lines[1:1] = completion.scope_lines()
    elif WITHOUT_VUPOP:
        note = ("Štyri nezávislé mapy pochádzajú z overenej prípravy tej istej série." if reused else
                "Pre nedostupnosť služby VÚPOP sa všetkých 29 listov vytvorilo z dostupných podkladov.")
        lines[1:1] = [
            "", f"**Pracovná verzia bez VÚPOP.** Rozsah je 29 z 39 listov. {note}", "",
            "Využitie pôdy vychádza zo ZBGIS a OSM bez LPIS. Funkcie honov, kvalita a ochrana pôdy, "
            "vodná a veterná erózia podľa BPEJ, OP 6 a návrh vetrolamov sa neposudzovali. "
            "Trasy ciest treba overiť voči chráneným pôdam. KES aj bilancie sú predbežné.",
            "", "### Vynechané listy", "", *[f"- {name} · {why}" for name, why in SKIPPED.items()]]
    (WORK / "sprava.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    qa.write_json(TABLES / "project_qa.json", dict(
        generated_utc=qa.now(), project=target.name, layers=count, derived_boundary=DERIVED,
        mode=completion.MODE if COMPLETED else "without-vupop" if WITHOUT_VUPOP else "full",
        cadastral_sources=provenance,
        skipped=SKIPPED if WITHOUT_VUPOP else {}, reused=reused,
        unknown_history_ha=unknown / 10000, area_ha=area, notes=checks, issues=network["issues"],
        decisions=decisions, geological_coverage=coverage,
        outputs={p.relative_to(WORK).as_posix(): qa.digest(p)
                 for p in [target, WORK / "sprava.md",
                           *(p for name in expected for p in qa.output_paths(WORK / "mapy", name))]},
    ))


if __name__ == "__main__":
    preview = "--preview" in sys.argv[1:]
    output, layer_count = publish(preview)
    if not preview:
        report(output, layer_count)
