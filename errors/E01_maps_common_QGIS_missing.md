# E01 – No map sheet is produced: `common.QGIS` does not exist

- **Severity:** blocker (0 of 39 PDFs on every site)
- **Found on:** t_mojs (Mojš, 838187), 2026-12-14, commit `5bfed78`
- **Step:** `mapy` (`maps_all.py`, `maps_vzfu.py`)

## Symptom

`maps_all.py` and `maps_vzfu.py` end with exit code 0 (run.py prints `OK`), but `work/<site>/mapy/` stays empty.
The log contains, for every sheet:

```
File "scripts/layout_engine/runtime.py", line 87, in engine_from_common
AttributeError: module 'common' has no attribute 'QGIS'
```

## Cause

`scripts/layout_engine/runtime.py:87` passes `common.QGIS` (QGIS installation root, used by `north_arrow_path()`) to `create_engine()`.
The constant `QGIS` was removed from `scripts/common.py` in commit `b5cd932` (replaced by `QGIS_PREFIX, QGIS_PLUGINS = qgis_paths()`);
the layout engine from commit `5bfed78` still uses the old name.

A second problem hides the first: the map scripts catch the exception per sheet and still exit with 0, so run.py reports success with no output.

## Fix

1. In `runtime.py` use the QGIS root that exists (`site_cfg.qgis_paths()` / `QGIS_ROOT`), or re-add `QGIS` to `common.py`.
2. `maps_all.py` / `maps_vzfu.py` must exit non-zero when any sheet fails; run.py should check that the expected PDFs exist.
3. Add an integration test that imports `layout_engine.runtime.engine_from_common` with a real `common`.
