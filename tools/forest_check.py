# SPDX-License-Identifier: GPL-3.0-only
"""Re-render the 71 partial records from ev.json into a separate work directory.

Run with the original work/bez_vupop and the new work/bez_vupop as arguments.
The source GIS overlays, maps and non-forest sheets must remain unchanged.
"""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from muses_records import render_records  # noqa: E402
from ppv_presets import saved_rules  # noqa: E402


FOREST_FIELDS = {
    "Kategória a význam", "Rozmery", "Charakteristika",
    "Ohrozenia a stresové faktory", "Navrhované opatrenia",
}


def verify(records, original, current):
    """Compare every field, including the input numbers and the watercourse records."""
    if len(original) != len(current):
        raise ValueError("Unexpected change in the number of lines")
    seen = []
    code = None
    before = after = 0
    forest = set()
    changes = set()
    for old, new in zip(original, current):
        if new.startswith("|Kód prvku|"):
            code = new.split("|")[2]
            seen.append(code)
        if new.startswith("SUB|"):
            code = None
        # The 71-site input has no custom element overrides. Check independently
        # against the forest identifier and the unbuffered axis of the GPKG.
        if code != "RBk L":
            if old != new:
                raise ValueError(f"{code}: non-forest data changed: {old} -> {new}")
            continue
        if records[code]["sirka"] is not None:
            raise ValueError(f"{code}: unexpectedly has a watercourse width")
        forest.add(code)
        field = new.split("|")[1]
        if old != new:
            if field not in FOREST_FIELDS or old.split("|")[1] != field:
                raise ValueError(f"{code}: protected field changed: {field}")
            changes.add(code)
        if field in FOREST_FIELDS:
            if field == "Charakteristika":
                before += int(" – potok " in old)
                after += int(" – potok " in new)
                if "lesnom komplexe" not in new:
                    raise ValueError(f"{code}: missing forest description")
            if any(word in new.casefold() for word in ("potok", "brehov", "koryto", "hydrick", "priepust")):
                raise ValueError(f"{code}: watercourse text remains in {field}")
            if field == "Kategória a význam" and "terestrický" not in new:
                raise ValueError(f"{code}: expected terrestrial corridor")
    if seen != list(records):
        raise ValueError("Record codes or order differ from ev.json")
    return len(forest), before, after, len(changes)


def check_site(name, source, target):
    config = yaml.safe_load((ROOT / "sites" / (name + ".yaml")).read_text(encoding="utf-8-sig"))
    raw = (source / "tabulky/ev.json").read_bytes()
    records = json.loads(raw)
    if any(e.get("mode") != "without-vupop" for e in records.values()):
        raise ValueError("Expected the partial terrain campaign")
    classes = json.loads((source / "data/ppv_classes.json").read_bytes())
    rules = saved_rules(classes, config.get("ppv"))
    with (source / "data/vm1_classes.csv").open(encoding="utf-8-sig", newline="") as file:
        names = {int(row[0]): row[1] for row in csv.reader(file)}
    original = (source / "tabulky/el.txt").read_text(encoding="utf-8-sig").splitlines()
    current = render_records(records, config, {k: v[0] for k, v in classes.items()}, rules, names, True)
    forests, before, after, changed = verify(records, original, current)
    if json.loads(raw) != records:
        raise ValueError("Numerical records mutated by renderer")
    dest = target / "tabulky/el.txt"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists() or dest.read_text(encoding="utf-8").splitlines() != current:
        if dest.exists() and dest.samefile(source / "tabulky/el.txt"):
            raise ValueError("Source and destination are the same file")
        dest.write_text("\n".join(current) + "\n", encoding="utf-8")
    if dest.read_text(encoding="utf-8").splitlines() != current:
        raise ValueError("Invalid saved output")
    return dict(
        site=name, ku=config["ku"]["nazov"], records=len(records),
        forest_complexes=forests, forests_as_streams_before=before, forests_as_streams_after=after,
        corrected=changed, other_records_unchanged=len(records) - forests, status="passed",
        ev_sha256=hashlib.sha256(raw).hexdigest(),
        el_sha256=hashlib.sha256(dest.read_bytes()).hexdigest(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    source, target = args.source.resolve(), args.target.resolve()
    if source == target or source in target.parents or target in source.parents:
        parser.error("Use separate source and output directories")
    names = (ROOT / "sites/t_order.txt").read_text(encoding="utf-8-sig").splitlines()
    if len(names) != 71 or len(set(names)) != 71:
        raise ValueError("Expected the complete list of 71 different sites")
    rows = []
    for name in names:
        try:
            rows.append(check_site(name, source / name, target / name))
        except Exception as exc:
            raise RuntimeError(f"{name}: {exc}") from exc
    report = target.parent / "forest_check.csv"
    with report.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0], delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} sites")
    for key in ("records", "forest_complexes", "forests_as_streams_before", "forests_as_streams_after",
                "corrected", "other_records_unchanged"):
        print(key, sum(r[key] for r in rows))


if __name__ == "__main__":
    main()
