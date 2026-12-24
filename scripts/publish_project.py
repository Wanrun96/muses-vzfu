# SPDX-License-Identifier: GPL-3.0-only
"""Create a relocatable QGIS working project and a Slovak verification note."""
import csv
from datetime import datetime
import json
from pathlib import Path
import shutil
import sys

from common import CRS, GPKG, KU, RAST, ROOT, SITE, TAB, cfg, gpkg_layer
from site_cfg import WITHOUT_VUPOP
from build_helpers import source_coverage
from review_store import compare
from qgis.core import (
    Qgis, QgsCategorizedSymbolRenderer, QgsFillSymbol, QgsLineSymbol, QgsProject,
    QgsRasterLayer, QgsReferencedRectangle, QgsRendererCategory, QgsSingleSymbolRenderer,
    QgsVectorLayer,
)

import run_checks as qa

WORK = Path(ROOT)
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
    title = "Podklady" if preview else "MÚSES a VZFU"
    if WITHOUT_VUPOP:
        title += " · pracovná verzia bez VÚPOP"
    project.setTitle(f"{title} · {KU['nazov']} ({KU['kod']})")
    project.setCrs(CRS)
    project.setFilePathStorage(Qgis.FilePathType.Relative)
    groups = [("Obvod", BOUNDARY_LAYERS)]
    if not preview:
        groups.extend(GROUPS)
    for name, layers in groups:
        group = project.layerTreeRoot().addGroup(name)
        for key, label, color, visible in layers:
            if WITHOUT_VUPOP and key in ("bpej", "lpis"):
                continue
            if WITHOUT_VUPOP and key == "hony":
                label = "Hony bez určenia funkcie"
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
    raster_group = project.layerTreeRoot().addGroup("Rastrové podklady")
    for key, label in RASTERS:
        file = Path(RAST) / (key + ".tif")
        if preview and not file.is_file():
            continue
        attach(project, raster_group, QgsRasterLayer(str(file), label), key == "hillshade")
    if not preview:
        accepted = WORK / "data/posudene.gpkg"
        if accepted.is_file():
            from osgeo import ogr
            db = ogr.Open(str(accepted))
            group = project.layerTreeRoot().insertGroup(0, "Posúdené prvky")
            for item in db:
                key = item.GetName()
                layer = QgsVectorLayer(f"{accepted}|layername={key}", key, "ogr")
                layer.setCustomProperty("muses/accepted", key)
                attach(project, group, layer, False)
    name = "podklady" if preview else SITE["_slug"]
    target = WORK / (name + ".qgz")
    temporary = WORK / (name + ".new.qgz")
    if not project.write(str(temporary)):
        raise RuntimeError(project.error())
    count = len(project.mapLayers())
    project.clear()
    check = QgsProject()
    if (not check.read(str(temporary)) or len(check.mapLayers()) != count
            or any(not layer.isValid() for layer in check.mapLayers().values())):
        raise RuntimeError(f"Cannot reopen {temporary}")
    check.clear()
    if target.exists():
        archive = WORK / "backups" / datetime.now().strftime("project_%Y%m%d_%H%M%S_%f")
        archive.mkdir(parents=True, exist_ok=False)
        shutil.copy2(target, archive / target.name)
    temporary.replace(target)
    print("QGIS project", target, count, "layers", flush=True)
    return target, count


def report(target, count):
    from partial_catalog import SKIPPED, SUPPORTED, REUSED
    maps = qa.verify_maps(WORK / "mapy", {})
    expected = SUPPORTED if WITHOUT_VUPOP else qa.CATALOG
    if set(maps["complete"]) != set(expected):
        raise ValueError("Sheet catalog does not match the selected mode")
    ppv, history, kes, network = [read(TABLES / name) for name in
                                  ("ppv_qa.json", "history_qa.json", "kes.json", "network_qa.json")]
    if not ppv["passed"] or not history["passed"]:
        raise ValueError("Invalid PPV or historical coverage")
    source_counts = read(WORK / "data/source_qa.json")
    sources = qa.input_manifest(WORK)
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
    if unknown:
        checks.append(f"Na historickej mape overiť nerozpoznané plochy ({unknown / 10000:.2f} ha).")
    checks.extend(f"Zdroj {name} neobsahoval prvky v rozsahu dotazu." for name, n in source_counts.items() if not n)
    checks.extend(f"Vrstva {key} má prvky v okolí, v obvode však nepokrýva žiadnu plochu."
                  for key, values in coverage.items() if source_counts[key] and not values["features"])
    decisions = compare(WORK, GPKG)
    if decisions:
        checks.append("Mapy a bilancie vychádzajú z výpočtu. Posúdené varianty sú uložené samostatne.")
        for item in decisions:
            if item["manual_changed"] or item["automatic_changed"]:
                checks.append(f"Porovnať varianty {item['layer']} {item['code']} ({item['uid']}).")
    lines = [
        f"# MÚSES a VZFU pre k. ú. {KU['nazov']} ({KU['kod']})",
        "", f"Pracovný návrh pre okres {KU['okres']}. {BOUNDARY} má výmeru {area:.2f} ha.",
        "", "## Súčasný stav a návrh", "",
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
        "ÚGKK SR poskytol hranice katastra, DMR a WMS podklady ZBGIS. "
        "Cesty, sídla a chránené územia vychádzajú z údajov © prispievateľov OpenStreetMap (ODbL).",
        "", *[f"- [{key}]({data['url']}) · {data['features']} prvkov · {data['downloaded_utc']}"
              for key, data in sources.items()],
        "", f"[Projekt QGIS]({target.name}) obsahuje {count} vrstiev. "
        f"Overených bolo {len(maps['complete'])} listov s náhľadmi.",
        "", "[Tabuľky](tabulky/) · [Mapy](mapy/) · [Záznam kontroly](tabulky/project_qa.json)",
    ]
    if WITHOUT_VUPOP:
        lines[1:1] = [
            "", "**Pracovná verzia bez VÚPOP.** Rozsah je 29 z 39 listov. Štyri nezávislé mapy pochádzajú "
            "z overenej prípravy tej istej série.", "",
            "Využitie pôdy vychádza zo ZBGIS a OSM bez LPIS. Funkcie honov, kvalita a ochrana pôdy, "
            "vodná a veterná erózia podľa BPEJ, OP 6 a návrh vetrolamov sa neposudzovali. "
            "Trasy ciest treba overiť voči chráneným pôdam. KES aj bilancie sú predbežné.",
            "", "### Vynechané listy", "", *[f"- {name} · {why}" for name, why in SKIPPED.items()]]
    (WORK / "sprava.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    qa.write_json(TABLES / "project_qa.json", dict(
        generated_utc=qa.now(), project=target.name, layers=count, derived_boundary=DERIVED,
        mode="without-vupop" if WITHOUT_VUPOP else "full",
        skipped=SKIPPED if WITHOUT_VUPOP else {}, reused=list(REUSED) if WITHOUT_VUPOP else [],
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
