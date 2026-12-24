# SPDX-License-Identifier: GPL-3.0-only
"""Read back each saved SZO with GDAL, then dissolve it on a finer grid in reverse order.

Run with python-qgis. Only the audit CSV is written. No updates to project databases.
"""
import csv
import math

from osgeo import ogr
from qgis.core import QgsGeometry, QgsGeometryParameters

from terrain_partial import BASE, MODE, result, sites


def check(root):
    db = ogr.Open(str(root / "data" / (root.name + ".gpkg")), 0)
    layer = db.GetLayerByName("szo")
    if layer is None or layer.GetSpatialRef().GetAuthorityCode(None) != "5514":
        raise ValueError("Missing SZO or wrong CRS")
    polygons, credits = [], []
    for feature in layer:
        shape = QgsGeometry()
        shape.fromWkb(bytes(feature.GetGeometryRef().ExportToWkb()))
        assigned = feature["vymera_bil_ha"]
        if shape.isEmpty() or assigned is None or not math.isfinite(assigned) or assigned < 0:
            raise ValueError(f"{feature['kod']}: missing geometry or bad balance")
        valid = shape.makeValid()
        if valid.lastError() or valid.isEmpty() or assigned * 1e4 > valid.area() + 0.051:
            raise ValueError(f"{feature['kod']}: invalid geometry or excessive credit")
        polygons.extend(g for g in valid.asGeometryCollection() if g.area() > 0)
        credits.append(assigned * 1e4)
    if layer.GetFeatureCount() != len(credits):
        raise ValueError("Incomplete SZO read")
    area = 0.0
    if polygons:
        params = QgsGeometryParameters()
        params.setGridSize(1e-7)
        merged = QgsGeometry.unaryUnion(polygons[::-1], params)
        if merged.lastError() or merged.isEmpty() or not merged.isGeosValid():
            raise ValueError("Invalid SZO union")
        area = merged.area()
    total = math.fsum(credits)
    return dict(features=len(credits), parts=len(polygons), credited_m2=round(total, 6),
                union_m2=round(area, 6), difference_m2=abs(total - area))


def main():
    ogr.UseExceptions()
    path = BASE / "szo.csv"
    order = sites()
    out = []
    for site in order:
        step = result(site, "design")
        row = dict(site=site, status="pending", design_finished=step.get("finished", ""), error="")
        if step.get("status") == "passed" and step.get("mode") == MODE:
            try:
                row.update(check(BASE / site))
                if not row["difference_m2"] <= 1:
                    raise ValueError("SZO balance differs from union by more than 1 m²")
                row["status"] = "passed"
            except Exception as exc:
                row.update(status="failed", error=str(exc))
            print(site, row["status"], row.get("difference_m2"), row["error"], flush=True)
        out.append(row)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, delimiter=";", fieldnames=[
            "site", "status", "design_finished", "features", "parts", "credited_m2", "union_m2",
            "difference_m2", "error"])
        writer.writeheader()
        writer.writerows(out)
    temporary.replace(path)
    print("SZO", sum(row["status"] == "passed" for row in out), "/", len(out), flush=True)
    return int(any(row["status"] != "passed" for row in out))


if __name__ == "__main__":
    raise SystemExit(main())
