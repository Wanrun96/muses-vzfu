# Report: testing muses-vzfu on different terrain types and fixing failures

Date: 2026-12-07

Repository: `muses-vzfu`. The changes are not committed or pushed; they exist only in the working folder.

## 1. Goal and method

The script was developed and checked on two cadastral areas (k. ú.): Modra and Dohňany. Both lie in hilly country with oak–hornbeam forests. The goal of the test was to find where the script breaks on other geomorphological terrain types of Slovakia.

- One obec was taken for each type. The configurations are minimal (`sites/t*.yaml`): only the k. ú. code, no custom PPV and no obvod shapefile. This tests the out-of-the-box behaviour.
- In the tests the obvod is built automatically: the k. ú. boundary minus built-up areas (step `obvod_ku`).
- Before the tests, **Trstená** (Oravská kotlina, sites/trstena.yaml) was run separately, already with its own PPV.
- Logs are in `work/_tests/<site>.out`, `.err` and `work/<site>/log/`. The summary is in work/\_tests/summary.txt.

### Test areas

| **#** | **K. ú. (code)**            | **Terrain type**                 | **Why the area is risky for the script**                  | **Result**                                  |
| ----- | --------------------------- | -------------------------------- | --------------------------------------------------------- | ------------------------------------------- |
| –     | Trstená (865478)            | Oravská kotlina                  | altitude, coniferous forests, reservoir, town, PL border  | ✅ 39 maps, errors in the results            |
| t01   | Topoľnica (863912)          | Podunajská rovina                | plain, wind erosion, canals                               | ⛔ not completed (Overpass)                  |
| t02   | Číčov (809527)              | Podunajská rovina, Danube        | floodplain forests, side arms, HU border                  | ⛔ not completed (Overpass)                  |
| t03   | Borský Mikuláš (803804)     | Záhorská nížina                  | sands, pine, wind erosion                                 | ⛔ not completed (Overpass)                  |
| t04   | Leles (831271)              | Východoslovenská nížina          | lowland without peaks, drainage, UA border                | ✅ 39 maps (after the `bpv` fix)             |
| t05   | Bučany (807109)             | Trnavská pahorkatina             | loess, almost no forest                                   | ⛔ not completed (Overpass)                  |
| t06   | Sebechleby (854506)         | Krupinská planina                | volcanic plateau, vineyards                               | ✅ 36/39 maps (interrupted by session close) |
| t07   | Štiavnické Bane (861197)    | Štiavnické vrchy                 | volcanics, tajchy, mountain landscape                     | ⛔ not completed (Overpass)                  |
| t08   | Silica (855499)             | Slovenský kras                   | karst plateau, no watercourses                            | ⛔ not completed                             |
| t09   | Hrabušice (818909)          | Hornádska kotlina, Slovenský raj | national park, spruce forests                             | ✅ 39 maps, errors in the results            |
| t10   | Klokočov (824551)           | Turzovská vrchovina              | flysch, kopanice, CZ/PL border                            | ⛔ not completed (Overpass)                  |
| t11   | Ždiar (874132)              | Spišská Magura, Belianske Tatry  | high mountains, PL border                                 | ⛔ not completed (Overpass)                  |
| t12   | Tatranská Javorina (874108) | Vysoké Tatry                     | almost no farmland, TANAP                                 | ⛔ not completed (Overpass)                  |
| t13   | Zemplínska Teplica (873217) | Slanské vrchy, Košická kotlina   | volcanics and basin                                       | ⛔ not completed (Overpass)                  |

The test was stopped at the user's decision. The obce marked ⛔ failed while downloading data, before the fixes in section 2; they were not rerun with the fixed download. After the fixes they can be rerun with the same runner (section 5).

---

## 2. Fixed failures (the run crashed)

### 2.1 Overpass (OSM) overloaded: the download fails

- **Symptom:** `RuntimeError: https://overpass-api.de/api/interpreter` after `HTTP 502 / 504 / 429` responses. The steps `ku_obvod.py` and `fetch2.py` failed; this was 9 of the 12 failures in the first pass.
- **Cause:** `get()` in scripts/fetch.py made 4 attempts with a 3 s pause against a single server. The queries are large (obvod + 9 km), and Overpass is often overloaded. In addition, Overpass sometimes returns `200 OK` with `"remark": "runtime error"`, and such an incomplete response was accepted as valid.
- **Fix:**
  - `fetch.py` gained `overpass_query(ql)`. It cycles through 3 mirrors (`overpass-api.de`, `overpass.kumi.systems`, `overpass.private.coffee`), makes up to 4 rounds with pauses of 60 / 120 / 180 s and rejects responses with `runtime error` or `timed out` in `remark`.
  - All Overpass calls in `fetch2.py` and `ku_obvod.py` now use `overpass_query()`.
- **Check:** partial. The `bpv` queries for Leles (peak search within 15 km) went through the function. Full OSM downloads through the mirrors were not checked because the test was stopped.

### 2.2 An empty file left by an interrupted download blocks the rerun

- **Symptom:** on rerun, `json.decoder.JSONDecodeError: Expecting value: line 1 column 1` in `ku_obvod.py`. 8 sites failed this way in the second pass.
- **Cause:** scripts/ku_obvod.py had `open(out, "wb").write(get(...))`. Python creates the empty file first and only then downloads. If the download fails, an empty `osm_intravilan.json` stays on disk, and the next run sees the file and skips the download.
- **Fix:** first `data = get(...)` / `overpass_query(...)`, then write. Done for `ku_hranica.geojson` and `osm_intravilan.json`. Empty files were removed from all test folders.

### 2.3 Lowlands: no OSM peaks, so the Bpv height offset is not computed

- **Symptom (Leles):** `Málo kót OSM (0) – zadaj bpv_offset ručne`. It was followed by a cascade of failures in `build_design`, `step3_kes`, `step3_ev`, `build_vzfu`, `maps_all` and `maps_vzfu`.
- **Cause:** scripts/bpv_offset.py estimates the difference "DMR (ellipsoidal height) − Bpv" from `natural=peak` points inside the obvod DMR. Podunajská, Východoslovenská and Záhorská nížina have no such peaks. This is the first real terrain-type failure.
- **Fix:** if the DMR contains fewer than 3 peaks, the script searches OSM peaks within 15, then 30, then 60 km of the obvod centre. For the 12 nearest it downloads a 60 × 60 m DMR 5.0 tile through the ÚGKK WCS and takes the maximum. Outliers are cut as before (30–60 m). The log records the source of the estimate.
- **Check:** Leles gave `39.7 m`, the median of 10 peaks within 15 km, spread 37.5–40.4. This is plausible for eastern Slovakia (42–44 m in the west). Leles then ran to completion.

### 2.4 Failure cascade after a mandatory step fails

- **Symptom:** after `bpv` or the download failed, the run went on and the following steps failed one after another. The log showed 7 errors instead of one.
- **Fix:** run.py now treats `stiahnut` and `bpv` as mandatory steps. If such a step fails, the run stops with the message "Krok je nutný…".

### Changed files

| **File**              | **Change**                                                         |
| --------------------- | ------------------------------------------------------------------ |
| scripts/fetch.py      | +`overpass_query()`, mirror list                                   |
| scripts/fetch2.py     | Overpass through `overpass_query()`                                |
| scripts/ku_obvod.py   | Overpass through `overpass_query()`; file written after download   |
| scripts/bpv_offset.py | search for distant peaks and DMR tiles                             |
| `run.py`              | `stiahnut` and `bpv` became mandatory steps                        |

Revert all changes: `git checkout -- run.py scripts/`.

---

## 3. Unfixed errors (the run completes, but the result is wrong)

Sorted by impact on the result.

### 3.1 Historical map B_UM-7 does not recognise forest — **critical**

| **K. ú.**  | **Forest 1876–1884 per script** | **Today** |
| ---------- | ------------------------------- | --------: |
| Hrabušice  | **0 %** (98 % "arable")         |      75 % |
| Sebechleby | **0.4 %** (97 % "arable")       |      47 % |
| Leles      | 8.5 %                           |      43 % |
| Trstená    | 16 %                            |      46 % |

- **Cause:** scripts/hist_detect.py:75 treats as forest only places with at least 2 circles (the deciduous forest symbol) within 150 m. The symbol size thresholds (line 36) were tuned on Dohňany tiles.
  - Coniferous forest symbols are not recognised at all (Orava, Slovenský raj).
  - In Sebechleby the forest was deciduous and still not recognised. So the size thresholds do not transfer to other sheets and tiles.
  - Everything unrecognised becomes arable land by default.
- **Proposed fix:**
  1. Add recognition of coniferous forest symbols.
  2. Make the symbol size thresholds relative (to the tile scale) or move them to `sites/*.yaml`.
  3. Do not write unrecognised areas as "arable": mark them as "undetermined, check".
  4. As a temporary measure, a check: if historical forest is below 20 % of today's, print a warning to the log and to the map note.

### 3.2 Modern water bodies appear in the 1880s — **critical for areas with reservoirs**

- **Symptom (Trstená):** Oravská priehrada, built in the 1950s, is shown on the 1876–1884 map as "vodné toky" with an area of 467 ha.
- **Cause:** scripts/build_hist.py:33. If the stream axis is not traced by hand, historical water is taken from VM 1 by codes `(9, 10)`, and code 9 is water areas, including reservoirs.
- **Fix:** take only code 10 (watercourses) or recognise water by its blue colour on the 3rd military mapping (III. VM). Classify reservoirs in the historical layer by symbols, like everything else.

### 3.3 Built-up areas are not cut from the obvod when OSM has no landuse — **critical**

- **Symptom:** Hrabušice — 0 ha excluded, the whole village is inside the obvod. Trstená — 30 ha excluded, the rest of the town is inside the obvod. In Sebechleby it worked (58 ha) because landuse is mapped in OSM there.
- **Cause:** scripts/ku_obvod.py takes built-up areas only from `landuse=residential|commercial|industrial…` in OSM, and OSM mapping in Slovakia is uneven.
- **Fix:** additionally use buildings (`building`, already downloaded in `osm.json`) with a 30–50 m buffer and closing, plus the ZBGIS built-up layer. Warn in the log if built-up area is below, say, 1 % of the k. ú. while there are hundreds of buildings.
- **Consequences:** all VM 1, KES, hony and SZO balances are distorted.

### 3.4 The default PPV suits only hills — **important**

- **Symptom:** in all tests without a custom PPV, "karpatské dubovo-hrabové lesy (C)" dominate. This happened in Hrabušice (a basin at 550+ m, spruce forests), in Leles (lowland, should be floodplain forests) and in Sebechleby.
- **Cause:** `PPV_DEFAULT` in scripts/site_cfg.py:122. The rules are based on absolute altitude and IG regions, and the thresholds were tuned on Dohňany.
- **Fix:** a set of PPV presets by area type (`nizina`, `pahorkatina`, `kotlina`, `hory`). The preset is chosen automatically from the altitude and slope of the obvod; explicit yaml configuration takes precedence. Print a warning in the note of map B_UM-6 that a preset is used.

### 3.5 Coniferous forests are penalised in KES even where they are native — **important**

- **Symptom:** S = 3 instead of 4 for spruce forests: Hrabušice 486 ha, Trstená 196 ha.
- **Cause:** scripts/step3_kes.py:51. Conifers detected from orthophotos are always treated as non-native.
- **Fix:** do not penalise if the PPV for that place contains spruce or fir (by `dreviny`). Currently this can only be done manually through `kes.ihlicnany: false`.

### 3.6 Numbering of identical biocentre names — **minor**

- **Symptom (Leles):** "Borzva II", "Borzva III", "Borzva IIII", "Borzva IIIII", "Borzva IIIIII".
- **Cause:** scripts/build_design.py:107 uses `"I" * n` instead of Roman numerals.
- **Fix:** proper Roman numerals (IV, V, VI…) or Arabic ones ("Borzva 4").

### 3.7 Toponyms from across the border end up in names — **minor**

- **Symptom (Trstená):** MBc 2 is named "Niżni Koniec" (an OSM point in Poland).
- **Cause:** scripts/build_design.py:98 takes `place` points up to 300 m from the obvod without checking the country.
- **Fix:** take only points inside the k. ú. (or inside the SR border).

### 3.8 Texts hard-coded for hills — **cosmetic**

- scripts/build_design.py:142 — every MBc gets "lesík a NDV (dub, hrab, buk)".
- scripts/step3_ev.py:85 — every MBk in the evidenčné listy is described as "podhorský potok".
- scripts/step3_kes.py:92 — the forest label "listnaté a zmiešané s prevahou listnáčov".
- **Fix:** build these texts from the PPV (`dreviny`) and from the slope and altitude of the element.

### 3.9 Slow `build_design` on large k. ú. — **performance**

- Trstená: 48 min (5,093 ha, 213 existing IP). Hrabušice and Leles are noticeably faster.
- Likely cause: repeated `unaryUnion`/`difference` in the loop over interakčné prvky. Not profiled.

---

## 4. Confirmed method limitations (already described in README)

- **Windbreaks are not designed.** On Podunajská and Záhorská nížina this is a gap. These obce did not complete, so it could not be confirmed on data.
- **Názvy prvkov RÚSES, forest type, invasive species** — field surveys and the RÚSES text are needed.

---

## 5. How to continue the test

```
cd "E:\Zadanie_krajinne planiovanie\muses-vzfu"
```

`Start-Process powershell -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','work\_tests\run_queue.ps1','t01_topolnica','t02_cicov','t03_borsky_mikulas','t05_bucany','t07_stiavnicke_bane'`

- Downloaded data is taken from the cache `work/<site>/data/raw/`.
- Run no more than two queues at once so as not to overload Overpass.
- Sebechleby only needs re-rendering: `run.bat --site t06_sebechleby --steps mapy`.

## 6. Recommended order of fixes

1. Item 3.3 (built-up areas) — affects all balances.
2. Items 3.1 and 3.2 (historical map) — B_UM-7 is currently wrong almost everywhere except Dohňany.
3. Items 3.4 and 3.5 (PPV presets and conifers in KES).
4. Items 3.6–3.8 (texts and names).
5. Rerun all 13 areas and Trstená, then compare with this report.
