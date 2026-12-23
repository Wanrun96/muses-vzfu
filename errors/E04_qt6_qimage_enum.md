# E04 – Qt5 enum in the layout engine breaks every sheet under QGIS 4 (Qt6)

- **Severity:** blocker (0 of 39 PDFs; exit code 0)
- **Found on:** t_mojs (Mojš, 838187), 2026-12-15, after E01 was fixed
- **Step:** `mapy`

## Symptom

```
AttributeError: type object 'QImage' has no attribute 'Format_ARGB32_Premultiplied'
```

## Cause

`scripts/layout_engine/rendering/occupancy.py:38` uses the unscoped Qt5 name. Qt6 / PyQt6 (QGIS 4.x) only has
the scoped `QImage.Format.Format_ARGB32_Premultiplied`. The developer tests in CONTRIBUTING.md ran on QGIS 3.38 (Qt5),
so this path was never executed under QGIS 4.2.3, the version README declares.

## Fix applied on branch `test/terrain-batch`

`QImage.Format.Format_ARGB32_Premultiplied` (valid in PyQt5 ≥ 5.11 and PyQt6). After the fix Mojš produced 39/39 PDFs.

## Still to do

- Run the layout tests on QGIS 4.x in CI (the `qgis/qgis:4.2.3` image is already used by `maps.yml`).
- Same root problem as E01: map scripts swallow the exception and exit 0 (see E01, point 2).
