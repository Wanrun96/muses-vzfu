# E05 – DMR clipped by the obvod comes out empty (GDAL rejects the cutline)

- **Severity:** high (9 of 39 PDFs missing, VZFU relief and road sheets; `build_vzfu.py` fails)
- **Found on:** t_zolna (Žolná), t_pecovska_nova_ves (Pečovská Nová Ves), terrain batch 2026-12-15
- **Step:** `vzfu` (`build_vzfu.py: prepare_bpv_rasters`), `mapy` (`maps_all.py: rclip`)

## Symptom

```
ValueError: zero-size array to reduction operation minimum which has no identity
```
in `build_vzfu.py:263`, `maps_all.py:206 (bum3a)` and `maps_vzfu.py:52 (a3a)`. Missing sheets: B_UM-3a, A_UM-3a, A_UM-3c,
A_UM-5a, A_UM-7, C_UM-1, C_UM-1a, C_UM-5a, VZFU výsledná mapa 1.

## Cause

The DMR itself is fine (Žolná: 3976 × 3810 px, 100 % valid, 346–666 m). `gdal:cliprasterbymasklayer` with the obvod as
the mask produces a raster with only NoData. Run through `gdal.Warp` directly, the same clip reports:

```
RuntimeError: Cutline polygon is invalid: Self-intersection at or near point 173.30 514.01
```

OGR says the obvod polygon is valid in S-JTSK; GDAL checks the cutline **after converting it to pixel coordinates**,
where vertices of the obvod that almost touch (narrow necks left after cutting out built-up areas) collapse into a
self-intersection. QGIS Processing hides the error and writes an empty raster. `Buffer(0)` does not help;
`SimplifyPreserveTopology(1 m)` does, and keeps the area (1288.7 ha before and after).

## Fix applied on branch `test/terrain-batch`

- `common.raster_mask_layer()` returns a memory layer with the obvod simplified by 1 m and `makeValid()`; used by
  `build_vzfu.prepare_bpv_rasters()` and `maps_all.rclip()`.
- `build_vzfu.py` raises a clear `RuntimeError` if the clipped DMR is still empty, instead of the numpy error.

## Still to do

- Verified on Žolná: re-run gives 39/39 PDFs, Bpv 316–530 m. Pečovská Nová Ves still to re-run (data deleted).
- Consider writing the obvod in step0 already simplified/snapped so every consumer gets the same geometry.
