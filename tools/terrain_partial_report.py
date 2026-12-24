# SPDX-License-Identifier: GPL-3.0-only
"""Read back the results of terrain_partial.py. Run with Pillow, PyMuPDF and PyYAML."""
import argparse
import csv
from collections import Counter
from datetime import datetime
import math
import time

from terrain_partial import BASE, CAMPAIGN, STAGES, MODE, metadata, read_json, result, sites, verify_inputs
from terrain_audit import outputs
from terrain_exports import page, project_layers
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
        verify_inputs(root, since)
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


def number(value, digits=2):
    return f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")


def history_ratio(row):
    return 100 * row["unknown_history_ha"] / row["area_ha"]


def szo_summary(ok):
    """Include the optional GDAL readback only for matching design runs."""
    audit = BASE / "szo.csv"
    if not audit.is_file():
        return []
    with audit.open(encoding="utf-8-sig", newline="") as stream:
        by_site = {row["site"]: row for row in csv.DictReader(stream, delimiter=";")}
    current = [by_site[r["site"]] for r in ok if r["site"] in by_site
               and by_site[r["site"]]["design_finished"] == result(r["site"], "design").get("finished")]
    if not current:
        return []
    passed = [r for r in current if r["status"] == "passed"]
    errors = [r["site"] for r in current if r["status"] == "failed"]
    lines = []
    if passed:
        largest = max(float(r["difference_m2"]) for r in passed)
        lines.append(f"- [Независимая проверка баланса общих объектов SZO](szo.csv) прошла для {len(passed)} "
                     f"из {len(ok)} проверенных территорий. Наибольшее расхождение между суммой площадей "
                     f"без наложений и площадью объединённого контура — {number(largest, 5)} м² при допуске 1 м².")
    if errors:
        lines.append("- **Расхождения SZO требуют проверки** — " + ", ".join(errors) + ".")
    return lines


def review_notes(ok):
    largest = max(ok, key=lambda row: row["max_hon_ha"])
    limits = sorted({row["limit"] for row in ok})
    limit = f"лимита {number(limits[0])} га" if len(limits) == 1 else "заданного предела площади поля"
    excess = sum(row["max_hon_ha"] > row["limit"] for row in ok)
    checks = max(row[layer + "_" + metric + "_m2"] for layer in ("ppv", "history")
                 for metric in ("missing", "overlap", "outside") for row in ok)
    lines = ["## Проверенные результаты", "",
             f"- Суммарная площадь — {number(sum(r['area_ha'] for r in ok))} га.",
             f"- Проверено пар PDF и PNG — {number(sum(r['n_pdf'] for r in ok), 0)}. "
             f"Листов с замечаниями к масштабу или расположению элементов — {sum(r['warnings'] for r in ok)}.",
             f"- Наибольшая площадь пропуска, перекрытия или выхода за границу на одном слое PPV "
             f"или исторического землепользования — {number(checks, 5)} м². Допуск для каждого показателя — 1 м².",
             f"- Проверено полей — {number(sum(r['n_hony'] for r in ok), 0)}. "
             f"Остаточных участков — {sum(r['n_remnants'] for r in ok)}. "
             f"Территорий с превышением {limit} — {excess}."]
    lines.extend(szo_summary(ok))
    if largest["max_hon_ha"]:
        lines.append(f"- Наибольшее поле занимает {number(largest['max_hon_ha'], 5)} га "
                     f"в [кадастре {largest['ku']}]({largest['site']}/tabulky/VZFU_hony.csv). "
                     f"Предел для этой территории — {number(largest['limit'])} га.")
    lines.extend(["", "## Что нужно проверить на местности и по исходным материалам", "",
                  f"- Контакт с подключённой сетью дорог короче 150 м у {sum(r['access_review'] for r in ok)} "
                  "полей. Коды полей и длина контакта приведены в отчётах. Наличие проезда требует проверки.",
                  "- В столбце «Прочее» указана доля категории Ostatné plochy на карте современного "
                  "землепользования. Без LPIS особенно важно уточнить, как используются эти земли."])
    empty = [r for r in ok if not r["biocentres"]]
    if empty:
        lines.append("- Биоцентры не выделены в следующих кадастрах — " +
                     ", ".join(f"[{r['ku']}]({r['site']}/mapy/VM_3_navrh_MUSES.pdf)" for r in empty) +
                     ". Сверьте результат с районным RÚSES и материалами ŠOP SR.")
    unclear = sorted((r for r in ok if history_ratio(r) > 90), key=history_ratio, reverse=True)
    if unclear:
        lines.append(f"- Территорий, где на исторической карте не удалось распознать более 90 % "
                     f"площади, — {len(unclear)}. " +
                     ", ".join(f"[{r['ku']}]({r['site']}/mapy/B_UM_7_historicke_vyuzitie.pdf) "
                               f"({number(history_ratio(r), 1)} %)" for r in unclear) + ".")
    return lines + [""]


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
        lines.extend(review_notes(ok))
    lines += ["## Территории", "",
              "Ссылки под процентами ведут на карты. PPV показывает потенциальную естественную растительность.", "",
              "| № | Территория | Результат | Листы | Площадь, га | Прочее | Не распознано на старой карте | Файлы |",
              "|---:|---|---|---:|---:|---:|---:|---|"]
    labels = {"pending": "В очереди", "base": "Землепользование", "design": "Расчёт", "maps": "Экспорт",
              "failed": "Требует проверки", "verified_partial": "Проверено без VÚPOP"}
    for i, row in enumerate(rows, 1):
        site = row["site"]
        links = ""
        area = other = history = "—"
        if row["status"] == "verified_partial":
            area = number(row["area_ha"])
            other = f"[{number(row['vm1_other_pct'])} %]({site}/mapy/VM_1_sucasne_vyuzitie_SKS.pdf)"
            history = f"[{number(history_ratio(row))} %]({site}/mapy/B_UM_7_historicke_vyuzitie.pdf)"
        if row["maps"] == "passed":
            links = (f"[QGIS]({site}/{site}.qgz) · [Отчёт]({site}/sprava.md) · "
                     f"[PPV]({site}/mapy/B_UM_6_PPV.pdf) · [Поля]({site}/tabulky/VZFU_hony.csv) · "
                     f"[Карты]({site}/mapy/) · [Таблицы]({site}/tabulky/)")
        elif row["status"] == "failed":
            bad = next(s for s in STAGES if row[s] == "failed")
            links = f"[Журнал]({site}/{bad}.log)"
        lines.append(f"| {i} | {row['ku']} | {labels[row['status']]} | {row['n_pdf']}/29 | "
                     f"{area} | {other} | {history} | {links} |")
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
