# E10 – legend or notes overflow the panel: sheet not rendered

- **Severity:** medium (1–3 sheets per site)
- **Found on:** t_herlany (A_UM-2, A_UM-3b, B_UM-4a), t_lutise (A_UM-3b), t_zborov (A_UM-3b, C_UM-5a),
  t_zdiar (A_UM-3b, C_UM-5a); terrain batch 2026-12-15/16
- **Step:** `mapy` (layout engine)

## Symptom

```
rendering of sheet A_UM-3b failed: LayoutValidationError: final layout failed validation for every candidate:
horizontal, 2 legend column(s): final rendering: rendered legend or notes overflow the selected panel | horizontal, 3 ...
```

## Cause

Three faults, found by instrumenting `LegendComponent.build` on Herľany B_UM-4a:

1. **The check counted a notes gap when there were no notes in the panel.** Horizontal candidates draw the notes on
   the map, so `notes_height = 0`, and the planner sizes the panel exactly to the legend (59.0 mm legend, 59.0 mm
   panel). `legend_fits()` still added `NOTES_GAP_MM` (2 mm) under the legend, so every such candidate failed.
2. **Each render attempt wrapped the legend label again.** `QgsLayerTreeLayer.setName()` on a layer-named node
   renames the layer itself; the next attempt wrapped the already wrapped name, one more `~` each time:
   attempt 1 `…enklávy, 0,0~ha)`, attempt 4 `…(intravilán~a~enklávy,~0,0~ha)`, attempt 6
   `…obvodu~PPÚ~(intravilán~a~enklávy,~0,0~ha)` — the one-word-per-line label seen in the PDFs.
3. **Only the four best candidates were tried**; all were horizontal variants hit by (1), so the sheet was lost.

## Fix applied on branch `test/terrain-batch`

- `validation/readability.legend_fits()`: without notes in the panel only the legend has to fit (test added).
- `components/legend.py`: `node.setUseLayerName(False)` before `setName()`, so the layer keeps its name;
  `text.wrap_legend_label()` undoes existing `~` before wrapping, so it is idempotent (test added).
- `engine.py`: up to 8 more candidates in rank order after the 4 best (`MAX_FALLBACK_ATTEMPTS`). A first version that
  ordered them by panel size picked a template with a tiny map and was replaced.
- `styling/layers.py`: the item "Územie vylúčené z obvodu PPÚ … 0,0 ha" is left out when nothing is excluded.
- `components/legend.py`: `legend.sizeWithUnits()` was still 0 × 0 at the check on QGIS 4.2.3, so the width part
  compared 0 mm; width and height now take the maximum with the renderer's minimum size (Herľany B_UM-4a: 97.8 mm).

Verified on Herľany: all 39 sheets re-rendered; B_UM-4a takes the best-ranked candidate (horizontal, 1:15 000,
label on one line, no empty "0,0 ha" item, notes in the panel). Rejected candidates on the site: 18 → 4; the 4 left
are correct rejections on B_UM-7 (notes would cover the historical map background). Unit tests: 138 passed.

## Still to do

- Add a regression test that renders one sheet twice in one process and compares legend labels (needs QGIS in CI).
- Re-run Lutiše, Zborov, Ždiar (in the next full batch).
