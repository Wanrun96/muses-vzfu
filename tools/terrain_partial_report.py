# SPDX-License-Identifier: GPL-3.0-only
"""Read back the results of terrain_partial.py. Run with Pillow, PyMuPDF and PyYAML."""
import argparse
import csv
from collections import Counter
from datetime import datetime
import math
import time

from terrain_partial import BASE, CAMPAIGN, STAGES, MODE, metadata, read_json, result, sites
from terrain_audit import outputs
from terrain_exports import page, project_layers
from terrain_sources import GROUPS
from partial_catalog import REUSED, SUPPORTED, SKIPPED
import run_checks as qa

COUNTS = ["area_ha", "vm1_ha", "current_ha", "proposed_ha", "vm1_other_pct", "kc", "kn",
          "max_hon_ha", "n_hony", "n_remnants", "biocentres", "szo_ha", "manual_review", "access_review",
          "unknown_history_ha", "ppv_missing_m2", "ppv_outside_m2", "ppv_overlap_m2",
          "history_missing_m2", "history_outside_m2", "history_overlap_m2"]


def save_csv(path, rows, fields):
    temp = path.with_suffix(".tmp")
    with temp.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fields, delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)


def inspect(site, meta, stages, since):
    root = BASE / site
    status = stages["maps"]
    issues, pages, metrics = [], [], {}
    start = datetime.fromisoformat(status["started"]).timestamp()
    try:
        until = since
        for key in STAGES:
            step = stages[key]
            if (step["mode"] != MODE or step["site"] != site or step["stage"] != key or step["exit"] != 0
                    or datetime.fromisoformat(step["started"]).timestamp() < until):
                raise ValueError(f"{key}: stale or inconsistent stage")
            until = datetime.fromisoformat(step["finished"]).timestamp()
        sources = read_json(root / "sources.json")
        if (sources["mode"] != MODE or len(sources["sources"]) != 41
                or set(sources["skipped"]) != set(GROUPS["vupop"])):
            raise ValueError("Wrong set of inputs")
        project = read_json(root / "tabulky/project_qa.json")
        if project_layers(root, root / (site + ".qgz"), start) != project["layers"]:
            issues.append("Project layer count mismatch")
        if read_json(root / "tabulky/vm1_qa.json")["passed"] is not True:
            issues.append("VM1 cell audit failed")
        metrics, errors = outputs(root, meta["limit"], without_vupop=True)
        issues.extend(errors)
        if not all(math.isfinite(x) for x in metrics.values()):
            issues.append("Non-finite area or index")
        exported = {p.relative_to(root / "mapy").with_suffix("").as_posix()
                    for p in (root / "mapy").rglob("*.pdf")}
        if exported != set(SUPPORTED):
            issues.append("Unexpected set of PDFs")
    except Exception as exc:
        issues.append(f"{type(exc).__name__}: {exc}")
    for name in SUPPORTED:
        reused = name in REUSED
        row = dict(site=site, sheet=name, origin="preview" if reused else "partial", error="")
        try:
            row.update(page(root, name, since if reused else start))
        except Exception as exc:
            row["error"] = f"{type(exc).__name__}: {exc}"
            issues.append(f"{name}: {row['error']}")
        pages.append(row)
    summary = dict(site=site, mode=MODE, finished=qa.now(), run=status["finished"], metrics=metrics, issues=issues,
                   pages=pages, n_pdf=sum(not p["error"] for p in pages), skipped=list(SKIPPED),
                   status="failed" if issues else "verified_partial")
    qa.write_json(root / "audit.json", summary)
    print(summary["finished"], site, summary["status"], summary["n_pdf"], issues, flush=True)
    return summary


def collect(order, config, since, recheck=False):
    rows, pages = [], []
    for site in order:
        meta = config[site]
        stages = {name: result(site, name) for name in STAGES}
        state = {k: v.get("status", "pending") for k, v in stages.items()}
        bad = next((name for name in STAGES if state[name] == "failed"), None)
        row = dict(site=site, **meta, mode=MODE, **state, status="pending", n_pdf=0,
                   expected=len(SUPPORTED), skipped=len(SKIPPED), warnings=0, errors="")
        if bad:
            row.update(status="failed", errors=f"{bad} exit {stages[bad]['exit']}, see {site}/{bad}.log")
        elif all(s == "passed" for s in state.values()):
            data = result(site, "audit")
            if recheck or data.get("run") != stages["maps"]["finished"]:
                data = inspect(site, meta, stages, since)
            row.update(status=data["status"], n_pdf=data["n_pdf"], errors=" | ".join(data["issues"]),
                       warnings=sum(bool(p.get("warnings")) for p in data["pages"]))
            row.update({name: data["metrics"].get(name) for name in COUNTS})
            pages.extend(data["pages"])
        else:
            row["status"] = next((name for name in STAGES if state[name] == "running"), "pending")
        rows.append(row)
    return rows, pages


def write_report(rows, pages):
    save_csv(BASE / "stats.csv", rows, [key for key in rows[0] if key not in COUNTS] + COUNTS)
    save_csv(BASE / "exports.csv", pages, ["site", "sheet", "origin", "paper", "orientation", "scale",
                                         "warnings", "error", "pdf_sha256", "png_sha256"])
    ok = [r for r in rows if r["status"] == "verified_partial"]
    failed = [r for r in rows if r["status"] == "failed"]
    totals = [sum(r[key] == "passed" for r in rows) for key in STAGES]
    timestamp = datetime.now().astimezone().strftime("%d.%m.%Y %H:%M %z")
    lines = ["# MÚSES и VZFU без VÚPOP", "", f"Обновлено {timestamp}. Проверены комплекты для **{len(ok)} из "
             f"{len(rows)}** территорий. В каждом проверенном комплекте 29 листов из 39.", "",
             f"Землепользование и история — {totals[0]}. Рабочий расчёт — {totals[1]}. "
             f"Экспорт — {totals[2]}. Ошибки — {len(failed)}.", "",
             "[Сводная таблица](stats.csv) · [Проверка карт](exports.csv) · [Исходные материалы](../_tests/verification.md)",
             "", "## Ограничения", "",
             "Кадастровые границы уточнены по OSM. Для официального проекта понадобится граница PPÚ из задания. "
             "Землепользование рассчитано по ZBGIS и OSM без LPIS. Для полей проверены площади и доступ к сети дорог, "
             "назначение полей не определялось. Для дорог не проверялся захват охраняемых почв. "
             "KES и баланс отражают предварительный вариант без OP 6 и проектирования ветрозащитных полос.", "",
             "На каждую территорию приходится 25 новых листов и 4 независимых листа из текущей серии. "
             "Проверка включает повторное открытие QGIS-проекта, чтение PDF и PNG, проверку масштаба, границ и площадей. "
             "Проект переносится вместе со своей папкой. В отчётах на словацком языке перечислены вопросы для полевой проверки.", ""]
    if ok:
        lines.extend(["## Проверенные результаты", "",
                      f"- Площадь проверенных территорий — {sum(r['area_ha'] for r in ok):,.2f} га.",
                      f"- Проверено листов PDF с PNG — {sum(r['n_pdf'] for r in ok)}.",
                      f"- Проверено полей — {sum(r['n_hony'] for r in ok)}. Доступ нужно уточнить у "
                      f"{sum(r['access_review'] for r in ok)} полей.",
                      f"- На {sum(r['biocentres']==0 for r in ok)} территориях алгоритм не выделил биоцентров. "
                      "Результат требует сверки с районным RÚSES и материалами ŠOP SR.",
                      f"- Предупреждений о вёрстке на листах — {sum(r['warnings'] for r in ok)}.", ""])
    lines += ["## Территории", "", "| № | Территория | Результат | Листы | Файлы |",
              "|---:|---|---|---:|---|"]
    labels = {"pending": "В очереди", "base": "Землепользование", "design": "Расчёт", "maps": "Экспорт",
              "failed": "Требует проверки", "verified_partial": "Проверено без VÚPOP"}
    for i, row in enumerate(rows, 1):
        site = row["site"]
        links = ""
        if row["maps"] == "passed":
            links = (f"[QGIS]({site}/{site}.qgz) · [Отчёт]({site}/sprava.md) · "
                     f"[Карты]({site}/mapy/) · [Таблицы]({site}/tabulky/)")
        elif row["status"] == "failed":
            bad = next(s for s in STAGES if row[s] == "failed")
            links = f"[Журнал]({site}/{bad}.log)"
        lines.append(f"| {i} | {row['ku']} | {labels[row['status']]} | {row['n_pdf']}/29 | {links} |")
    lines += ["", "## Исключённые листы", "", *[f"- {name} · {why}" for name, why in SKIPPED.items()]]
    temp = BASE / "report.tmp"
    temp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temp.replace(BASE / "report.md")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--follow", action="store_true")
    parser.add_argument("--recheck", action="store_true")
    args = parser.parse_args()
    order = sites()
    config = {name: metadata(name) for name in order}
    since = datetime.fromisoformat(read_json(CAMPAIGN)["started_utc"]).timestamp()
    previous = None
    changed = time.monotonic()
    while not (BASE / "PAUSE_report").exists():
        rows, pages = collect(order, config, since, args.recheck)
        args.recheck = False
        if rows != previous:
            changed = time.monotonic()
            try:
                write_report(rows, pages)
                previous = rows
            except PermissionError as exc:
                print(exc, flush=True)
        done = all(r["status"] in ("failed", "verified_partial") for r in rows)
        if not args.follow or (done and previous == rows) or time.monotonic() - changed > 7200:
            print(Counter(r["status"] for r in rows), flush=True)
            return int(any(r["status"] != "verified_partial" for r in rows))
        time.sleep(20)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
