# E03 – DVRM05 grid URL of ÚGKK returns 404, step `bpv` stops the run

- **Severity:** blocker (run stops at the mandatory step `bpv`, 0 maps)
- **Found on:** t_mojs (Mojš, 838187), 2026-12-15 17:05; on 2026-12-14 the same URL still worked
- **Step:** `bpv` (`scripts/bpv_offset.py`)

## Symptom

```
RuntimeError: https://www.skgeodesy.sk/files/gku/produkty-sluzby/na-stiahnutie/slovakia_etrs89h_to_baltic1957.zip
```

`https://www.skgeodesy.sk/` itself answered 404 (nginx) on 2026-12-15 – the web of ÚGKK was moved or broken.
The script has a single hard-coded source and no fallback (the older OSM-peak estimate was removed).

A second problem: the grid was stored in `work/<site>/data/raw/dvrm05_gtx`, so it is downloaded again for every site.

## Fix applied on branch `test/terrain-batch`

- Fallback to the same GKÚ grid distributed in PROJ-data: `https://cdn.proj.org/sk_gku_Slovakia_ETRS89h_to_Baltic1957.tif`
  (checked for Mojš: 42.65 m vs. 42.63 m from the ÚGKK GTX the day before).
- Shared cache `work/_cache/dvrm05/` for all sites.

## Still to do

- Prefer the grid shipped with PROJ/QGIS when present (`share/proj`), only then download.
- Keep the OSM-peak estimate as the last fallback with a warning in the map notes.
