# E09 – an Overpass outage loses the whole site

- **Severity:** high (0 of 39 PDFs on three sites)
- **Found on:** t_hvozdnica, t_stratena (`fetch2.py`), t_nova_bosaca (`ku_obvod.py`), t_klokocov (`fetch2.py`, osm_ele
  only, maps complete); terrain batch 2026-12-15/16. Žolná and Herľany survived the same outage on the 2nd round.
- **Step:** `obvod_ku`, `stiahnut`

## Symptom

```
Overpass nedostupný: https://overpass-api.de/api/interpreter            (502/504)
Overpass nedostupný: https://maps.mail.ru/osm/tools/overpass/api/interpreter
Overpass neplatná odpoveď: https://overpass.private.coffee/... open64: 2 No such file or directory /opt/osm/db//osm3s_osm_base
Overpass neplatná odpoveď: https://overpass.kumi.systems/...  (same)
RuntimeError: Overpass: žiadny server neodpovedal
```
followed by `FileNotFoundError ... osm.json` in `osm_protected.py` and `prep1.py`.

## Cause

1. `fetch.overpass_query` tries the four mirrors twice with only a 15 s pause; all of them were down for tens of
   minutes. Two mirrors answer HTTP 200 with an error text (database not mounted).
2. `run.py` goes on after a failed step, so later scripts fail with secondary `FileNotFoundError`s that hide the cause.
3. `osm_ele` (peaks) is downloaded but nothing reads it; its failure alone marked Klokočov as failed.

## Fix applied on branch `test/terrain-batch`

- Three rounds over the mirrors, waiting 2 min and 8 min between rounds.
- `osm_ele` failure is a WARNING.

## Still to do

- `run.py`: stop (or skip dependent steps) after a failed download step.
- Remove or use `osm_ele` (it is described as a cross-check of the Bpv offset; no script reads it).
- Re-run Hvozdnica, Stratená and Nová Bošáca.
