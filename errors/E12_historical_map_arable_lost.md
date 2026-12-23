# E12 – historical land use: the arable remainder disappears

- **Severity:** high (B_UM-7 covers 2–47 % of the obvod; the table sum does not match the obvod)
- **Found on:** 15 of 68 sites with tables: borsky_mikulas, bucany, herlany, hlinik_nad_hronom, klokocov, kos, lutise,
  maly_cepcin, mojs, pecovska_nova_ves, sokol, spania_dolina, zazriva, zdiar, zolna
- **Step:** `historia` (`build_hist.py`)

## Symptom

Bučany (86 % arable today, a lowland that was arable in the 1880s): historical arable 0 ha, the categories cover
224.6 of 1556.5 ha. The table row "Spolu" shows the difference as "zmena".

## Cause

`add("orná pôda", obv)` takes the obvod minus everything already assigned. The difference is correct
(Žolná: 1221.5 ha) but GEOS returns it as a **GeometryCollection** (polygons plus degenerate line slivers along the
borders of the detected patches). `hist_vyuzitie` is a MultiPolygon memory layer; `addFeatures()` rejects the
collection and returns False, which the script ignored, so the largest category vanished without a message.
Sites with few, compact detections got a plain polygon and were not affected.

## Fix applied on branch `test/terrain-batch`

- Non-polygon results are reduced to their polygon parts (`asGeometryCollection()` → polygons → `unaryUnion`), then
  converted to multi type. (`convertToType(PolygonGeometry, True)` did not work on this collection.)
- A failed `addFeatures()` raises an error instead of being ignored.
- `makeValid()` on the inputs, the running union and the obvod (now the union of all obvod features).
- WARNING when the categories do not cover the obvod within 1 %.

Verified on Žolná: categories now cover 1288.69 of 1288.7 ha (before: 67.2 ha). Arable 1221.5 ha (94.8 %) — which
now exposes E11 on this site.

## Still to do

- Re-run `historia` on the other 14 sites.
- Check other overlays that write into typed memory layers for the same silent rejection (`addFeatures` result unused).
- E11 (what the remainder means) is a separate problem.
