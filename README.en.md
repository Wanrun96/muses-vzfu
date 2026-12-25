# Automated MÚSES and VZFU processing in QGIS – example for the Modra cadastral area

## QGIS plugin

**[Download the MÚSES a VZFU 0.3.0 plugin for QGIS (ZIP)](https://github.com/Wanrun96/muses-vzfu/raw/refs/heads/main/downloads/muses_vzfu.zip)** · [Slovak guide](downloads/navod.txt)

1. In QGIS, open **Plugins → Manage and Install Plugins → Install from ZIP** and select the downloaded ZIP without extracting it.
2. Open **Plugins → MÚSES a VZFU**, choose **Nové územie…**, enter the site details and choose an output folder. The plugin creates the YAML configuration.
3. Select **Celý výpočet** and click **Spustiť výpočet**. A full run requires QGIS with GRASS GIS and an internet connection.

If VÚPOP is offline, the plugin can produce 29 of the 39 maps. It checks service availability every 10 minutes while QGIS is running and adds the remaining 10 maps automatically when VÚPOP returns.

## About the project

[Slovenčina](README.md) | English

Automated processing of MÚSES (local territorial system of ecological stability) and VZFU (general principles of functional land arrangement) for land consolidation projects in Slovakia. Python scripts for QGIS download public data (ÚGKK, VÚPOP, ŠGÚDŠ, LPIS, OpenStreetMap) and produce 39 A3 map sheets, spatial layers and balance tables for any cadastral area in about an hour. The example covers the cadastral area of Modra. Outputs are a working draft that requires field survey and expert review.

The repository provides supporting material for a landscape planning assignment. Each cadastral area has a separate YAML configuration. MÚSES processing produces thematic maps B_UM-1 to B_UM-7, final maps VM 1 to VM 3, the ecological stability coefficient (KES) and records of individual ecological network elements. VZFU processing covers surveys and analyses, field roads, field block boundaries and land use, common and public facilities, and balance tables.

Inputs are public datasets from ÚGKK SR, NPPC–VÚPOP, ŠGÚDŠ, LPIS and OpenStreetMap. The basic inputs are the cadastral area code and the project boundary. Outputs comprise 39 A3 PDF map sheets with PNG previews, spatial layers and CSV tables.

The calculations provide areas, spatial overlays, terrain characteristics, erosion assessment, balance tables and a preliminary proposal for the ecological network and roads. Interpretation requires field survey and comparison with RÚSES, the municipal spatial plan and ŠOP SR data. See [Limitations and expert review](#limitations-and-expert-review).

## Study area

The Modra example, in the Pezinok district, documents the processing method. Its project boundary was derived by subtracting built-up areas from the cadastral boundary. It was not supplied as part of a land consolidation assignment. The outputs are an example rather than a submitted project or an officially defined land consolidation project boundary.

| Indicator for the Modra cadastral area | Value |
|---|---|
| Net project area after excluding 6 built-up areas from a cadastral area of 4,963.5 ha | 4,534.9 ha |
| Forest / arable land / orchards and vineyards (VM 1) | 52.5 % / 15.0 % / 11.0 % |
| KES for the current state / after implementing the MÚSES proposal | 2.89 / 2.92; medium ecological stability |
| MÚSES elements and measures | Malé Karpaty forest complex, 4 MBc, 8 MBk, 23 tree avenues, OP 1, 2, 5, 6 |
| Main / secondary / access field road length | 1.5 / 9.8 / 15.7 km; 5.6 km of secondary roads are new |
| Proposed field blocks | 58 blocks, largest 58.8 ha; 12 residual areas for conversion to grassland |
| Common and public facilities, with overlaps counted once | 636.2 ha; 14.0 % of the project area |
| Processing time on a laptop, including downloads | Approximately 45 min |

| | |
|---|---|
| ![VM 1](docs/img/VM_1_sucasne_vyuzitie_SKS.png) | ![VM 3](docs/img/VM_3_navrh_MUSES.png) |
| VM 1: current landscape structure | VM 3: MÚSES proposal |
| ![B_UM-3a](docs/img/B_UM_3a_sklon_reliefu.png) | ![B_UM-4b](docs/img/B_UM_4b_vodna_erozia.png) |
| B_UM-3a: terrain slope | B_UM-4b: water erosion according to BPEJ |
| ![C_UM-1](docs/img/C_UM_1_navrh_komunikacnych_zariadeni.png) | ![VZFU](docs/img/VZFU_vysledna_mapa_1_funkcne_usporiadanie.png) |
| C_UM-1: field road proposal | VZFU: final map of functional land arrangement |

## Map outputs

The complete Modra map set is in [mapy/modra/](mapy/modra/). It contains 13 MÚSES sheets and 26 VZFU sheets: 39 PDF files and 39 PNG previews. The images above show a selection.

| Part | PDF map sheets | PNG previews |
|---|---|---|
| MÚSES, 13 sheets | [PDF](mapy/modra/) | [PNG](mapy/modra/nahlad/) |
| VZFU, 26 sheets | [PDF](mapy/modra/VZFU/) | [PNG](mapy/modra/nahlad/VZFU/) |

## Requirements

- QGIS 4.x with GRASS. The workflow was tested with QGIS 4.2.3 on Windows. Scripts use the Python installation supplied with QGIS through `python-qgis.bat`; no additional library installation is required.
- Internet access to public data services. Downloads total several hundred MB per cadastral area.
- Approximately 1 GB of free disk space per area.

## Running the workflow

If the INSPIRE cadastral WFS is unreachable, the plugin first looks for verified inputs from another run for the same cadastral area in the same results folder. Otherwise it retrieves the boundaries automatically from the [ZBGIS archive](https://www.gku.sk/gku/produkty-sluzby/na-stiahnutie/zbgis.html) (GKÚ Bratislava, CC BY 4.0). The archive can be older. Check the boundary source and date in the plugin panel, in `data/hranica_zdroj.json` or in the final report. Deriving a project boundary also requires OpenStreetMap data.

If VÚPOP is unreachable and there is no complete verified cache, processing continues automatically with 10 MÚSES and 19 VZFU sheets. The report lists the 10 omitted sheets. Other required services and input validation remain mandatory.

Starting with version 0.3.0, the QGIS plugin enables **Automaticky pokračovať po obnovení služby** (resume automatically when service returns) by default. You can turn it off and back on for the selected folder. Pending jobs stay in your QGIS profile across restarts. While QGIS is running with the plugin enabled, it checks the service every 10 minutes, even with the panel closed.

When VÚPOP returns, the plugin adds only the missing 3 MÚSES and 7 VZFU sheets. For other temporary outages, it reruns the failed download script and finishes the remaining steps you selected, reusing verified downloads where possible. It waits for you to save pending edits and may temporarily close and reopen the saved project for that site. It does not retry local errors.

To add the sheets manually, choose **Otvoriť uložený výpočet… → Dopočítať 10 máp VÚPOP** or use `python-qgis run.py --site modra --complete-vupop`. All 29 original sheets, road routes and field boundaries are retained. The resulting 39-sheet project is a working draft. The original land-use assessment excluded LPIS and the ecological stability and common facilities assessments remain preliminary. See `sprava.md` for details. Use a full run to update the original proposal with the recovered data.

Run the Modra example from the repository directory:

```
run_en.bat --site modra
```

The English launcher provides English help, step descriptions, status messages and basic configuration errors. Both launchers use the same processing scripts. Map labels, CSV headers, layer names and some detailed processing log messages remain in Slovak. Step identifiers and YAML keys are shared between the two interfaces.

The Slovak interface is available through `run.bat --site modra`. Language can also be selected explicitly with `run.bat --lang en --site modra` or `run_en.bat --lang sk --site modra`.

To process another area:

1. Copy [sites/sablona.en.yaml](sites/sablona.en.yaml) to `sites/my_area.yaml`. Fill in the area identification and boundary path. Use the exact cadastral name and code:

   ```yaml
   ku:
     nazov: Cadastral area name
     kod: "123456"
     obec: Municipality
     okres: District
     kraj: Region
   obvod_shp: ../../zadanie/obvod.shp   # project boundary: polygons or lines
   autor: Full name
   ```

   Paths are relative to the configuration file. If no project boundary is available, omit `obvod_shp`. The script then derives an approximate boundary by subtracting built-up areas from the cadastral area.

2. Start processing:

   ```
   run_en.bat --site my_area
   ```

   The Python entry point can also be called directly: `"C:\Program Files\QGIS 4.2.3\bin\python-qgis.bat" run_en.py --site my_area`. If QGIS is installed elsewhere, first set `set QGIS_ROOT=C:\path\to\QGIS`.

3. Outputs are written to `work/my_area/`:

   | Directory or file | Contents |
   |---|---|
   | `mapy/` | MÚSES PDF map sheets |
   | `mapy/VZFU/` | VZFU PDF map sheets |
   | `mapy/nahlad/` | PNG previews |
   | `tabulky/` | CSV balance and area tables, separated by `;`, suitable for Excel |
   | `data/<area>.gpkg` | Spatial layers for further work in QGIS |
   | `log/` | Processing logs and error messages |

## Adaptive map layouts

Map sheets remain A3 in S-JTSK (EPSG:5514). The renderer evaluates classic
landscape, wide landscape, portrait, and validated legacy-fallback candidates.
It fits the complete requested extent, selects the largest available standard
scale, measures legend dimensions in QGIS, and keeps legend text at or above
7 pt. Each successful sheet also gets a JSON quality report beside its PDF;
PNG previews are still written under `mapy/nahlad/`.
The report marks auxiliary-element overlap validation as incomplete and uses
`null` for `invalid_overlaps` rather than claiming that no overlaps were found.

Layout defaults can be overridden in a site's YAML file:

```yaml
layout:
  page:
    format: A3
    orientation: auto
    margin_mm: 8
    gap_mm: 4
  templates:
    allowed: [classic, horizontal, vertical]
    fallback: legacy
  map:
    extent_padding: 0.04
    target_area_ratio: 0.65
  scale:
    preferred_is_minimum: false
    allowed: [1000, 2000, 5000, 10000, 15000, 20000, 25000, 50000, 75000, 100000, 150000, 200000]
  legend:
    font_size: 8
    minimum_font_size: 7
    max_columns: 3
  export:
    pdf_dpi: 300
    png_dpi: 110
```

`preferred_is_minimum: false` lets the engine use a larger map scale when the
entire territory fits. The legacy layout is considered only when no adaptive
candidate passes geometry and legend-fit checks.

Processing takes approximately 15 to 60 minutes, depending on the area and data service response times. Individual steps can be run separately:

```
run_en.bat --list                          # list processing steps
run_en.bat --site my_area --steps mapy     # regenerate maps, for example after editing map text
run_en.bat --site my_area --from muses     # resume from the MÚSES proposal
```

Downloaded inputs are reused from `work/<area>/data/raw/`. Delete a specific cached file to download it again on the next run.

## Processing steps

| Step | Processing | Main output |
|---|---|---|
| `obvod_ku` | If no boundary was supplied: cadastral boundary from ÚGKK WFS minus OSM built-up areas | `data/obvod_z_ku.gpkg` |
| `obvod` | Project boundary, excluded areas, separate parts and areas for table 1 | `obvod_vymery.csv` |
| `stiahnut` | BPEJ, wind erosion and LPIS (VÚPOP); geology and IG/HG regions (ŠGÚDŠ); DMR 5.0 and cadastral areas (ÚGKK); ZBGIS WMS layers; Third Military Survey, ZM SR and orthophotos; OSM roads, streams, land use, protected areas and elevation points | `data/raw/` |
| `priprava` | Import to GeoPackage; terrain models at 2 m and 10 m resolution, hillshade, slope and aspect | `data/raster/` |
| `bpv` | Convert DMR heights to Bpv using the official DVRM05 model (GKÚ). If unavailable, estimate the offset from DMR and at least three OSM peaks. | `data/bpv_offset.txt` |
| `ls` | Slope length and steepness factor LS using GRASS `r.watershed` | `dlzka_svahu.tif` |
| `vm1` | Current landscape structure in 18 categories from ZBGIS masks, LPIS and OSM; protected areas layer | `VM1_bilancia_sucasne_vyuzitie.csv` |
| `historia` | Derive historical land use for 1876 to 1884 from Third Military Survey symbols | `B_UM7_historicke_vs_sucasne.csv` |
| `muses` | Potential natural vegetation (PPV), biocentres, stream corridors, non-forest woody vegetation, contour erosion-control strips and tree avenues; measures OP 1 to OP 6; current and proposed KES; element records | `bilancia_prvkov_MUSES.csv`, `KES.csv`, `el.txt` |
| `vzfu` | Typological-production categories (TPK), protected soil, streams, riparian land and protection zones; main, secondary and access field roads; field blocks up to 60 ha with assigned land use; common and public facilities with overlaps counted once; balance 6.1 | `C_UM1_cesty_navrh.csv`, `VZFU_hony.csv`, `VZFU_bilancia_SZO.csv`, `VZFU_bilancia_druhov.csv` |
| `mapy` | 13 MÚSES and 26 VZFU sheets, A3, S-JTSK, with legends, notes and data sources | `mapy/` |
| `projekt` | QGIS project with relative paths, explanatory note and verification report | `<site>.qgz`, `sprava.md`, `tabulky/project_qa.json` |

### Verification and batch processing

Missing mandatory service responses stop dependent steps. Export verifies each new PDF, PNG preview and layout report. Existing proposals are backed up in `backups/` before recalculation. The [71-site run and experimental QGIS plugin guide](docs/terrain-verification.md) covers resuming a campaign and recording decisions.

### Proposal rules

- Biocentres are derived from continuous forest and non-forest woody vegetation (NDV) areas larger than 1 ha. Patches smaller than 3 ha are extended onto adjacent arable land, permanent grassland (TTP) or orchards.
- Named streams at least 500 m long within the project area form the basis of hydric corridors with a default width of 30 m. Unnamed streams at least 800 m long are included as proposed local corridors.
- On arable slopes steeper than 7°, the proposal places grass strips with woody vegetation along contours. Strips are 10 m wide and follow a vertical interval of 15 m.
- OP 6 converts arable land on slopes steeper than 12° to grassland, using fifth-digit BPEJ codes 6 to 9. OP 4 applies to landslide areas from the Geological Map of Slovakia at 1:50,000.
- Existing field roads at least 400 m long are classified as secondary field roads (VPC), with reconstruction proposed. The longest sections connected to public roads become main field roads (HPC). Blocks larger than 60 ha are divided by a new VPC. Redundant proposed roads are removed while retaining access to the field blocks.
- Existing grassland and orchards retain their land use. Arable land is converted to grassland when TPK group T predominates, at least 50 % of the area lies on slopes steeper than 12°, or at least 30 % lies in landslide areas. TPK O1 remains arable. Each block's assignment is explained in `VZFU_hony.csv`.

The `sites/<area>.yaml` configuration defines area settings, ecological stability degrees, selected thresholds and custom text. Examples are provided in `sites/sablona.en.yaml`. Other geometry rules and thresholds are defined in the processing scripts.

### Windbreaks

In the site's existing `muses` section, use `auto` to estimate the axis of stronger winds or specify the verified direction **from which the erosive wind blows**. Enter a number in degrees clockwise from true north (0 inclusive to 360 exclusive, e.g. `315` for a northwesterly wind). Omit `vetrolamy` to map exposure without proposing new belts. Only `auto` requests weather data.

```yaml
muses:
  vetrolamy:
    smer_vetra_deg: auto
    # mesiace_vetra: [3, 4, 5]  # spring example, defaults to the whole year
    sirka_m: 12
    rozstup_m: 400
    min_dlzka_m: 150
    min_plocha_ha: 2
    min_erozia: 2
```

With `auto`, the script sends the centroid coordinates of the project area to [Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api). It requests hourly [ERA5](https://doi.org/10.24381/cds.adbb2d47) wind speed and direction at 10 m for 2016–2025 (UTC). The response is cached in `data/raw/era5_*.json` and reused when you change months. The free API is for [non-commercial use](https://open-meteo.com/en/terms).

Select months when the soil is bare. The script excludes calm hours and selects speeds at or above the 90th percentile for the chosen months. It doubles the angles, takes their circular mean and halves the result so that opposite winds share one axis. The calculation stops if over 10% of hours are missing, all hours are calm or the axis is poorly defined (mean resultant length R₂ below 0.2). These are screening choices. Soil conditions and moisture also affect the erosion threshold.

See `tabulky/veterna_ruzica.csv` for hourly counts and shares in 16 sectors, the speed cutoff and both axes. The strong-wind rose in `veterna_ruzica.svg` also appears on B_UM-4c and A_UM-8b when belts are proposed. ERA5 has a grid spacing of about 25 km. Check local observations and terrain before adopting the direction.

The `muses` step intersects arable land inside the boundary (VM 1 code 1) with VÚPOP wind erosion classes from the chosen threshold through class 4. It excludes MÚSES elements, measures and preliminary buffers around mapped roads, railways, buildings, streams and utilities. Within each remaining patch of at least 2 ha, axes run [perpendicular to the wind](https://www.nrcs.usda.gov/conservation-basics/land/forests/agroforestry-systems/field-windbreak) with a correction for grid north in S-JTSK. Defaults are 12 m width and 400 m spacing between axes. Segments shorter than 150 m are discarded.

Filter `interakcne` and `ip_osi` with `"stav" = 'navrhovaný vetrolam'` and match the polygons and axes by IP code. Lengths and areas appear in `bilancia_prvkov_MUSES.csv`. KES uses the linear woody vegetation score (code 7). VZFU excludes these strips from field blocks and counts them as erosion-control facilities. The `vetrolamy_delenie` layer shows the same belts. Check the proposal on B_UM-4c, VM 3 and the final VZFU map.

With the earlier processing steps complete, run `run_en.bat --site my_area --from muses`. Back up manual edits first because this rebuilds the proposal layers.

## Limitations and expert review

- Species composition, invasive species, cultural features, waste dumps and land drainage require field survey. Relevant map and record entries are marked „terénny prieskum“ (field survey) or „doplniť“ (to be completed).
- RÚSES element codes, names and connections must be entered in `sites/*.yaml` from the district RÚSES text and maps. Automatic classification as a regional or supraregional element does not establish agreement with RÚSES.
- Windbreak locations are preliminary. Verify the direction against the local wind rose, adapt width, spacing and species to site conditions and expected tree height, and check access, existing vegetation and easements in the field. The reported area measures the planting footprint. The extent of wind protection is not modelled.
- Potential natural vegetation is derived from IG regions, elevation and streams. Units must be checked against the Geobotanical Map (Michalko et al.).
- Historical land use reconstruction is semi-automatic. Meadow symbols are only partly recognised, and vineyard symbols are not recognised, so vineyards may be classified as arable land. The same error occurs where Third Military Survey sheets depict forest without circular symbols; in Modra this affects the mountain forest. Review `data/raw/img/hist_kontrola.png` and correct the `hist_vyuzitie` layer as needed.
- Protected areas are taken from OSM. Boundaries and categories require verification against ŠOP SR data and enviroportal.sk.
- The municipal spatial plan, utility networks including gas and water supply, and forest management plan (LHP) data are added separately; they are outside automatic processing.
- BPEJ soil quality groups are read from a VÚPOP attribute. Classification must be checked against the annex to Slovak Government Regulation No. 58/2013 Z. z.
- Biocentre names come from OSM locality names. Names verified against ZM SR 1:10,000 (`data/raw/img/zmsr.jpg`) are entered in `muses.mbc_nazvy`.

## Editing map text and layers

Map notes are generated from calculated elevations, slope, erosion, BPEJ and areas. Custom wording is entered in `sites/<area>.yaml`. Expressions in braces are replaced with calculated values:

```yaml
texty:
  poznamky:
    B_UM-3a:
      - "Elevation: {zmin} to {zmax} m Bpv (median {zmed} m)."
      - "Mean slope: {sklon}°; slopes above 7° cover {nad7} % of the area."
```

Running `muses` again overwrites manually edited proposal layers in `data/<area>.gpkg`. Make manual changes after the calculation. To retain them during subsequent processing, run only `--steps vzfu mapy`.

## Repository structure

```
run.py, run.bat        Slovak launcher; --lang en selects English
run_en.py, run_en.bat  English launcher
README.md             Slovak documentation with an English summary
README.en.md          English documentation
sites/                area settings (sablona.yaml, sablona.en.yaml, modra.yaml)
scripts/              processing steps, also runnable separately with KP_SITE
tools/                helper scripts for manual digitising reference images
docs/img/             selected map previews
mapy/modra/           published Modra map sheets (PDF and PNG)
work/                 local inputs and outputs, excluded from Git
```

## Data sources and methodology

ÚGKK SR supplies ZBGIS, INSPIRE CP and EL data, including DMR 5.0, the Third Military Survey, ZM SR and orthophotos. The default Bpv conversion uses the official DVRM05 model from GKÚ Bratislava (CC BY). The fallback uses OSM peaks and DMR. The source is recorded in `data/bpv_offset.txt` for automatic conversions. BPEJ, wind erosion and LPIS data come from NPPC–VÚPOP. The Geological Map of Slovakia at 1:50,000, IG and HG regionalisation, and Landscape Atlas of Slovakia data come from ŠGÚDŠ. OpenStreetMap data are credited to © OpenStreetMap contributors under the ODbL licence. Sources are listed in each map's information block and must be retained when maps are reused.

KES follows Reháčková, T. and Pauditšová, E. (2007): ecological stability degrees from table 4 and the KES assessment scale from table 5.

## License

The source code and configuration files are licensed under the [GNU General Public License v3.0](LICENSE) (`GPL-3.0-only`). Distributed modified versions must retain this license and provide the corresponding source code to recipients. The software is provided without warranty, as set out in the license.

Input geodata, basemaps and their use in map outputs remain subject to the original providers' terms. Source attributions and applicable data licenses, including ODbL for OpenStreetMap, must be retained when maps are reused.

© 2026 Anton Rakhno.
