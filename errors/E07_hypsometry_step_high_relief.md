# E07 – hypsometric map fails when the relief span exceeds 1800 m

- **Severity:** medium (A_UM-3a missing)
- **Found on:** t_tatranska_javorina (Tatranská Javorina, Vysoké Tatry), terrain batch 2026-12-16
- **Step:** `mapy` (`maps_vzfu.py: a3a`)

## Symptom

```
StopIteration      (maps_vzfu.py:52)
```

## Cause

The contour step is chosen from `(5, 10, 20, 25, 40, 50, 100, 200)` so that the span gives at most 9 classes; with a
span above 1800 m (≈ 1000–2600 m in the Tatras) no step qualifies and `next()` has no default.

## Fix applied on branch `test/terrain-batch`

Steps 250 and 500 added, and `next(..., 500)` as the default.

## Still to do

- Nothing; `mapy.hypsometria.krok` in the site yaml still overrides the automatic step.
