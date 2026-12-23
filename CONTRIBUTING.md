# Contributing to MÚSES & VZFU

> Development policy, architectural principles, scientific quality requirements and consolidated roadmap.
> Maintainer: Anton Rakhno (Wanrun96). Project scope: Slovakia. License: GPL-3.0-only.
> Roadmap snapshot: 7 December 2026. This is a working plan, not a claim that planned functionality has been implemented or certified.

## 1. Mission and scope

MÚSES & VZFU is specialized scientific and geoinformation software for preparing, analyzing, visualizing and documenting the **Miestny územný systém ekologickej stability (MÚSES)** and **Všeobecné zásady funkčného usporiadania územia (VZFU)** within the Slovak Republic.

The project aims to automate reproducible spatial analysis, prepare draft thematic layers, maps, tables and accompanying texts, make assumptions explicit, identify inconsistencies and support professional review. The software does not replace field surveys, competent authorities, authorized specialists or the formal approval process. Its outputs are draft analytical and planning materials, not automatically approved planning documents.

### 1.1 Non-negotiable scope

- Slovakia only; use Slovak territorial terminology, data, coordinate systems and applicable methodological and legal sources.
- MÚSES and VZFU remain the two primary product domains. Neither may be reduced to a generic GIS demonstration.
- PPÚ (Projekt pozemkových úprav) is the broader professional context, not the current product. Do not implement the entire PPÚ workflow in the v0.x–v1.x roadmap.
- Do not turn the project into a general-purpose GIS, generic MCDA platform, international land-use optimizer, cadastral transaction system or unrelated environmental dashboard.
- Automation must support expert review and correction; do not silently substitute automated guesses for official or observed data.
- Maintain offline/reproducible processing where feasible; network data acquisition must be explicit.
- Preserve the existing MÚSES and VZFU map catalogue and Slovak cartographic terminology.
- Future extension into additional PPÚ stages may be considered only after the stable scientific release, through a separately approved roadmap (see section 21).

### 1.2 Technology policy

Python and PyQGIS remain the primary implementation stack; use QGIS Processing, GDAL/OGR, GRASS GIS, NumPy, SciPy, Pillow and standard Python facilities where appropriate. Keep pure calculations independent of QGIS whenever practical. No wholesale migration to Rust, C++, assembly, or another language. Native acceleration is not a roadmap requirement: only consider an isolated, benchmarked and maintainable extension after explicit maintainer approval. Do not replace working native GIS libraries merely to rewrite them.

## 2. Current baseline and evidence

The published main branch inspected during the audit was commit `0b69378851407b6c902585f9fe04475801c554d1`. It contained 30 Python files, the older monolithic layout implementation and the existing 39-sheet map catalogue (13 MÚSES, 26 VZFU). Modra is the original reference territory.

A separate local branch `refactor/layout-architecture` has been reported by the developer. It must not be confused with the published main branch. Reported changes include:

- `85fa877`: baseline containing layout-related work in progress.
- Modular `layout_engine` with separate components, geometry, templates, validation, reporting, exporting and resource management; `layout.py` as compatibility facade; unused duplicate legacy renderer removed, legacy geometry retained.
- First regression: 97 tests passed with QGIS 3.38.3 and Šamorín data; 37 of 39 sheets generated; 37/37 layout-item comparisons identical, 31/37 PNGs pixel-identical. Minor in-map variations were reported as consistent with QGIS run-to-run variation.
- `c811df7`: draw legend above opaque panels.
- `79e7f84`: HPJ legend label wrapping through the common `categorized()` helper; B_UM-4a and A_UM-2 now fit the classic landscape template at 1:50,000 on the tested site.
- Latest reported result: all 39 Šamorín sheets generated; 99 tests passed, linter clean. QGIS version 3.38.3. Commits were reported as local and not pushed; original working-directory maps were not replaced during the checks.

These are developer-reported integration results, not an independently repeated full test run. QGIS 4.2.3 and the new layout engine on Modra remain unverified. Confirm the current branch, dirty working tree, environment, commit and input dataset before treating any baseline as authoritative. Never overwrite unrelated uncommitted changes or adopt another person's Git identity without authorization.

## 3. Development workflow

1. Read this file, README, architecture documentation, methodology and relevant site YAML before changing code.
2. Define a narrow issue: objective, affected maps/modules, scientific assumptions, inputs, outputs, dependencies and acceptance tests. Distinguish refactoring, bug fixing, methodological changes and new functionality.
3. Record the baseline commit and test results. Preserve original outputs and input data identifiers.
4. Use a dedicated branch and small logical commits. Suggested prefixes: `refactor/`, `fix/`, `feature/`, `science/`, `test/`, `docs/`. Suggested commit types: `refactor:`, `fix:`, `feat:`, `test:`, `docs:`, `ci:`.
5. Implement actual working code, not empty architecture scaffolding or a proposal instead of implementation.
6. Run syntax, import, lint, unit, integration and regression checks appropriate to the change. Record what could not run and why.
7. Submit a pull request with changes, rationale, test commands/results, known limitations, before/after outputs when relevant, and any intentional changes in scientific results.
8. Maintainer reviews and approves changes before merge. Do not push, merge, delete branches or change repository settings unless authorized.

Never modify scientific constants, category mappings, source priorities, CRS or output schemas under the label of a formatting-only refactor. If legacy behavior is scientifically suspect, preserve it for regression until a separate documented correction is reviewed. Do not optimize for line count alone.

## 4. Code quality and architecture standards

- Explicit imports, descriptive names, PEP 8, Ruff, type annotations for public contracts, focused functions and useful docstrings. Avoid semicolon-chained statements, unexplained abbreviations (`U`, `g`, `na`, `ch`), broad exception swallowing and silent fallbacks.
- Replace implicit global dependencies with explicit configuration, processing context and result objects. Keep side effects out of module import whenever feasible. Use composition over excessive inheritance.
- Separate data acquisition, preparation, scientific computation, cartography, validation, reporting and orchestration. Pure geometry and numeric modules should import and test without QGIS. Use PyQGIS adapters where GIS functionality is required.
- Shared geometry, raster and vector helpers must have clearly documented semantics, including empty geometries, invalid features, multipart handling, units, CRS, NULL and errors.
- Do not duplicate algorithms across MÚSES and VZFU. Shared scientific layers must have one authoritative producer and documented consumers.
- Prefer small cohesive modules, not dozens of empty files. As guidelines: facade 30–100 lines, orchestration methods 20–60 lines, ordinary functions preferably under 50 lines. Exceptions are acceptable when justified.
- Structured logging must identify site, stage, map code, relevant data source and actual cause of failure. No fake success or fabricated metrics.
- Preserve SPDX notices and GPL-3.0 licensing. Retain source attribution and third-party data license obligations; software license does not relicense third-party geodata.

### 4.1 Proposed target structure

The following is a responsibility map, not a compulsory exact directory tree. Reuse existing packages and avoid unnecessary migration.

```text
scripts/
  layout.py                     # compatibility facade
  common.py                     # transitional facade, eventually explicit imports
  site_cfg.py                   # transitional configuration interface
  build_vzfu.py                 # thin VZFU entry point
  build_design.py               # thin MÚSES entry point
  build_vm1.py                  # thin land-cover entry point
  maps_all.py / maps_vzfu.py     # existing public entry points
  core/                         # context, units, CRS, vector/raster/geometry, I/O
  acquisition/                  # WMS/WFS/WCS/ArcGIS/Overpass, cache, provenance
  preparation/                  # boundary, terrain, data harmonization, VM1 inputs
  muses/                        # PPV, biocentres, biocorridors, interaction elements
  vzfu/                         # soils, water, roads, hony, accessibility, balance
  kes/                          # ecological stability computation and reporting
  historical/                   # detection, historical land use, uncertainty
  cartography/                  # map catalogue, styles, builders, thematic maps
  layout_engine/                # existing modular layout architecture
  reporting/                    # structured evidence, tables, draft reports
  validation/                   # scientific and dataset checks
sites/                         # site-specific YAML configuration
tests/                        # unit, integration, regression, scientific tests
docs/                         # methodological, architectural and user docs
```

Keep entry-point compatibility while migrating gradually. Avoid a new all-purpose monolith hidden inside a package.

## 5. P0 — Foundation: configuration, shared GIS core and runner

### 5.1 `common.py` and `site_cfg.py`

- Audit all wildcard imports, including the names historically re-exported by `layout.py` (`RAST`, `text`, `bpv_offset`, QGIS names, etc.). Replace consumers gradually with explicit imports; keep transitional facades until compatibility tests pass.
- Separate QGIS initialization from general configuration. Introduce explicit site metadata, paths, extent, CRS, units, processing context and runtime settings. No QGIS initialization, directory creation or mandatory `KP_SITE` exit merely on importing a pure module.
- Validate site YAML schema, required keys, types, enum values, units, ranges, coordinate ordering, relative paths and cross-field consistency. Detect misspelled keys and distinguish missing values from defaults. Preserve existing YAML syntax during migration.
- Make defaults and site overrides traceable; record the effective configuration and its hash for each run. Warn when a generic regional assumption is applied to an unsuitable site.
- Harmonize shared helpers: `union_geometries`, `extract_geometry_parts`, `create_memory_layer`, `add_feature`, `read_raster_array`, `write_csv`, `get_land_cover_geometry`. Do not merge differing `addf()` implementations without testing geometry-type behavior.
- Validate source and target CRS; reproject when required rather than merely relabeling coordinates. Distinguish area units, length units, angular units and vertical datum. Centralize conversions and NoData rules.
- Use safe I/O, context managers, explicit dataset lifetime, UTF-8/UTF-8-SIG where compatible, stable CSV schemas and controlled atomic replacement of outputs.

### 5.2 `run.py`

- Preserve Slovak and English launchers, `--site`, `--steps`, `--from`, `--list`, existing workflow order and outputs during transition.
- Model dependencies as an explicit directed acyclic graph: each stage declares required inputs, optional inputs, produced artifacts and validity checks.
- A failed required producer must block dependent stages, while independent stages may proceed. Do not allow a failed MÚSES stage to silently feed old layers into KES, VZFU or maps.
- Track input hashes, configuration hashes, software versions, artifact timestamps and completion manifests; invalidate stale outputs and support safe resumption.
- Provide preflight checks for QGIS, GDAL, GRASS, Python dependencies, input data, permissions, storage and network requirements. Resolve QGIS installation explicitly; test 3.38.3 and target 4.2.3 before claiming compatibility.
- Produce machine-readable per-stage status (`passed`, `failed`, `blocked`, `skipped`, `not_checked`) and clear logs/exit codes. Distinguish optional sources and failed required sources.
- Preserve process isolation where useful for QGIS/GRASS stability. Do not introduce concurrency before dependency and output ownership are correct.
- Expand existing `tests/test_runner.py`; its old noncritical-failure test deliberately permits continued execution, so behavior changes require revised tests and an explicit migration note.

## 6. P1 — VZFU computational refactoring (`build_vzfu.py`)

Split the 564-line published baseline by responsibilities. First preserve algorithms and outputs, then improve scientific correctness under separate changes.

- `terrain`: Bpv conversion, raster clipping, slope/aspect statistics, units, NoData and source provenance.
- `soils`: clip BPEJ to obvod, classify TPK/HPJ and soil quality, produce `bpej_obvod`, soil protection assessment and CSV summaries.
- `hydrology`: water bodies, significant and small streams, canals, riparian land and water-management records. Official classification must not be inferred solely from OSM `river` tags; inferred values remain provisional.
- `roads`: current and proposed road features, road categories, widths, access, proposed corridors and documented source/assumptions.
- `protective_zones`: constraints and buffers, parameter provenance, distinction between legal requirements and draft design assumptions.
- `field_geometry`/`field_subdivision`: barriers, hony geometry, splitting large blocks along computed directions and equal-area cuts; `azimut()` must document PCA-like vertex-based direction, empty/degenerate geometry handling and sensitivity to vertex density.
- `field_merging`: isolated remnants, feasible neighbor selection, multipart and topology validation, no unrecorded crossing of incompatible barriers.
- `accessibility`: pruning proposed roads, access boundary lengths, distance to network, protected-soil impacts and before/after checks. Clearly state that these are heuristic indicators, not verified legal access or an engineering design.
- `land_use`: proposed functions for hony, TTP, arable soil, orchards/gardens, isolated remnants and explicit reasons. Keep thresholds configurable and record the applied rule for each feature.
- `balance`: road/measure/land-use area tables, SZO and other existing VZFU tables. Define denominators and avoid double counting overlaps.
- `validation`: valid geometries, coverage, area balance, non-overlap, access, size constraints, protected features, expected attributes and unique identifiers. Report infeasibility rather than fabricate a result.

Retain current outputs and map identifiers. Existing defaults such as 60 ha maximum hon, 8 ha minimum, 150 m road-contact indicator, 600 m distance indicator and TTP thresholds must be documented as current implementation parameters, not automatically asserted as universal legal requirements. Check their methodological source and site applicability before changing them.

## 7. P1 — MÚSES computational refactoring (`build_design.py`)

Separate the current 254-line published baseline into cohesive modules and a thin pipeline.

- PPV: ordered rules, geology, floodplain/watercourse indicators, altitude zones in verified Bpv, residual class; track which rule assigned each area and prevent overlaps/gaps. Generic Carpathian defaults must be reviewed per site.
- Biocentres (MBc and relevant higher-level elements): preserve existing/ proposed distinctions, attributes, representative habitat, connectivity, area, geometry, source and field-survey needs.
- Biocorridors (MBk/RBk and other relevant categories): hydric/terrestrial roles, buffers, connectivity, intersection with barriers, source of route and uncertainty. Respect existing official RÚSES elements; never present automatically generated alignments as formally approved.
- Interaction elements (IP): existing and proposed strips, linear vegetation, windbreaks/alleys, compatibility with VZFU and ecological continuity.
- Erosion measures (OP): identify draft measures for applicable hazards and land uses. Document thresholds, slope units, raster sources and reason codes. Distinguish whole-block organizational measures from actual land-cover changes.
- Toponyms: explicit sources, handling of missing OSM locality points, duplicate names, stable naming, manual verification against suitable Slovak reference maps.
- Evidence records (`step3_ev.py`): separate spatial statistics, narrative assembly, formatting and export; replace chained counter updates; track missing data and field-review needs.
- Validate topology, geometry, unique IDs, connectivity, area coverage, source citations, consistency of thematic layers, cross-links to KES and VZFU. Allow expert edits without losing provenance or overwriting manual decisions.

## 8. P1/P2 — VM1, KES and scientific computation

### 8.1 `build_vm1.py` and `step1_layers.py`

- Separate input masks, rasterization, morphology, class priorities, classification, polygonization, statistics and export.
- Treat a missing WMS mask as unknown/failed input, not an empty class unless explicitly designated optional and documented. Preserve unknown/NoData separately from known absence.
- Validate raster grid alignment, CRS, extent, pixel dimensions, class codes, precedence, minimum mapping unit and area balance. Track source attribution and coverage per class.
- Validate protected-area layers and CRS before spatial operations. Clarify whether reported area is total protected feature area or area within obvod.
- Keep VM1 class definitions centralized and consistent with MÚSES, VZFU, KES and map legends. Test class priorities with overlapping synthetic masks; ensure unknown classes cannot silently become a known class.

### 8.2 `step3_kes.py`

- Separate documented methodology, stability class mapping, rasterization, current state, proposed state, statistical summaries and reporting.
- Reproduce the existing implementation based on Reháčková & Pauditšová (2007), including the exact formula, tables, classifications and thresholds only after checking the original publication. Record any site-specific departures.
- Compute weighted KES using explicit area denominator, class scores and valid coverage; reconcile independently computed totals with raster sums. Distinguish unknown classes from intentionally low ecological stability. Do not silently default unknown codes to score 1.
- Document priority of proposed changes, overlap handling, treatment of existing elements and OP 5 strips vs entire blocks. Verify overlapping proposals do not accidentally reduce previously assigned improvement or misattribute gains.
- Validate empty territory, zero area, missing data, NoData, score domain, class area balance, current/proposed comparability and expected behavior on synthetic data.
- Test sensitivity to raster resolution, including current 2 m baseline, and quantify rasterization/rounding errors. Keep resolution configurable once regression is established.
- Profile rasterization and array operations; consider vectorized lookup tables and efficient block processing before native-code optimization. Do not claim `np.vectorize` is automatically faster.

## 9. P2 — Scientific and methodological audit

Audit the exact currently applicable Slovak sources and original methods before changing behavior. Each audit issue must contain source/version/date, current implementation, expected interpretation, test cases, impact on maps and review decision. The observations below are **audit hypotheses**, not confirmed legal or scientific conclusions.

| Area / file | Required review |
|---|---|
| `build_vzfu.py`: BPEJ/TPK/HPJ | Validate legal classification of protected agricultural soils using applicable versions of Act 220/2004 Z. z. and related regulations (including amendments discussed as 82/2025, 58/2013 and 110/2025); verify vineyard treatment, effective dates, exemptions, local applicability and official datasets. Do not infer legal status solely from an unverified quality-group threshold. Distinguish NULL, invalid group, outside coverage and unprotected. |
| BPEJ coverage | `obvod.difference(agri)` means no BPEJ coverage, not necessarily non-agricultural land. Cross-check official land-use/LPIS and report gaps. Validate nonoverlap and area balance. |
| `bpv_offset.py` | Verify source DMR vertical datum and official transformation to Bpv; OSM peak median is an approximate fallback, not an official transformation. Assess sample quality, offset sign, outliers, spatial variation, uncertainty, control points, metadata and reproducibility. Avoid double correction. |
| `ls_grass.py` | GRASS `r.watershed` length_slope output is an LS factor; do not label it physical slope length in meters without separate calculation. Audit `dlzka_svahu.tif`, S-factor, B_UM-3b/A_UM-3d, resolution and methodology. |
| `prep2.py` | Slope degrees vs percent; aspect convention, north wrap, flat class, NoData, CRS and grid alignment. |
| `step5_ihlic.py` | RGB/brightness heuristic for conifer-like stands, shadows, season and sensor effects. Document thresholds, handle no forest pixels, verify against reference forest data/field evidence, report classification uncertainty and KES impact. Check actual output cell size vs comments. |
| `hist_detect.py` / `build_hist.py` | Validate historic symbol detection thresholds, map scale, image quality, georeferencing, morphology and classification accuracy. Unrecognized area is not automatically arable land. Record inferred vs manually verified classes. |
| `step0_obvod.py` | Validate source CRS, polygonization, empty input, multipart boundaries, holes and disconnected parts; do not rely solely on largest face and adjacency. Include holes in all parts, reconcile gross/net area and boundary lengths. |
| `ku_obvod.py` | Cadastral boundary minus inferred OSM built-up area is only approximate. Prefer official project boundary; display source and uncertainty explicitly. |
| `osm_protected.py` | Validate relation inner/outer rings, holes, duplicates, geometry and official protection sources; OSM is supplementary, not definitive legal inventory. |
| MÚSES/VZFU planning rules | Validate protection buffers, road widths, ecological connectivity, land-use thresholds, applicability to mountainous/lowland sites and required expert checks. |
| `step3_ev.py` | Distinguish measured, derived, inferred and unverified evidence; avoid automatically asserting environmental characteristics from generic site assumptions. |

Never quietly change scientific output to make a test pass. Methodological fixes require a new method version, documented reference, before/after comparison and migration guidance where applicable.

## 10. P3 — Slovak geodata and reliable acquisition

Refactor `fetch.py`, `fetch2.py`, `fetch_wms.py`, `getimg.py`, `prep1.py`, `prep2.py`, `ku_obvod.py`, `osm_protected.py` and supporting scripts.

- Build a source registry for official Slovak datasets/services and supplementary sources: ÚGKK SR/ZBGIS cadastral and reference layers, DMR/orthophotos, NPPC–VÚPOP BPEJ/HPJ/TPK and relevant soil/erosion data, LPIS, ŠGÚDŠ geological/engineering-geological/hydrogeological data, official environmental/protected areas and ecological-network data where accessible, historical military mapping, OpenStreetMap as supplementary evidence. Verify service endpoints, access conditions, licensing, availability and dataset semantics; do not assume every layer is freely downloadable.
- Prefer authoritative vector/raster data and official metadata over interpretation of WMS imagery where available. Record source organization, service, layer ID, acquisition date, version, spatial resolution, CRS, vertical reference, license, attribution and coverage.
- Separate network client, service adapters (WMS/WFS/WCS/ArcGIS REST/Overpass), pagination, response parsing, cache and provenance.
- Enforce TLS verification; use timeouts, bounded retries/backoff and clear errors. Detect service errors, unexpected content types, truncated pagination, duplicate records, missing tiles and empty/partial responses. Do not equate server failure with an empty dataset.
- Validate WMS capabilities and choose named layers explicitly, not arbitrary list positions. Handle alpha, palette and image decoding correctly; distinguish rendered symbology from actual features. Record mosaic grid and georeferencing; verify pixel dimensions, orientation and extent.
- Stage downloads to temporary files, verify content, then publish. Add cache invalidation, checksum/manifest, offline rerun mode, refresh options and rate-limit awareness. Avoid storing large site data in Git; publish only permitted small fixtures and examples.
- Harmonize coordinate systems with explicit transformations and correct units. Validate raster alignment, resampling methods, NoData and vector topology. Do not assign a CRS to coordinates that have not actually been transformed.
- Establish coverage and quality gates before processing. Required missing data should block dependent stages; optional missing data must appear in quality reports and map limitations.

## 11. P4 — Cartography: existing modular layout engine

The architecture stage is accepted as the reported baseline, subject to reproducible integration verification. Do not perform another global rewrite. Continue with targeted, measurable improvements.

### 11.1 Architecture to preserve

`Sheet` represents map content and metadata. `LayoutEngine` orchestrates prepare → measure → generate candidates → select → build → validate → export → report. Keep pure geometry/scoring independent of QGIS; keep rendering, components, typography, resource ownership and QGIS export isolated. Reuse a single rendering implementation for classic/horizontal/vertical/legacy geometry. Keep public compatibility and existing flat `LayoutConfig` unless justified.

### 11.2 Adaptive layout optimization

- Preserve A3 as baseline, landscape and portrait orientations, standard scale selection, all existing sheet identifiers, map filenames, output directories, map sources and thematic styles. Additional formats may be evaluated only after approval.
- Measure actual header, legend, metadata and notes dimensions with QGIS-compatible typography; replace fixed 52/65 mm blocks and arbitrary panel widths where feasible. Support multiple legend columns, wrapping, long Slovak terms and variable content. No hidden or truncated classes, unreadably small type or dropped notes to make a layout fit.
- Optimize actual territory size on paper, not merely map rectangle size. Score valid candidates on territory area in mm², map area ratio, extent fill, unused space, readable information panels and scale. Compare classic, horizontal and vertical layouts, both permitted orientations and safe fallback geometry. Use deterministic tie-breaking.
- Preserve complete required spatial extent, contextual features, padding and meaningful labels. Do not clip territory, distort geometry, remove relevant context or hide layers to improve a numerical score.
- Implement map occupancy analysis: transform significant spatial features and labels to page coordinates; identify safe blank regions; protect territory, important thematic features, boundaries, labels and insets. Use conservative masks when information is uncertain.
- Place north arrow, scale bar, inset map and optional notes in suitable free regions; if none exists, reserve external space or choose another candidate. Avoid overlapping important features. Keep north reference correct and inset purpose documented.
- Compute scale bar segment sizes dynamically from actual scale and available physical width; validate readable units and numeric scale consistency. Preserve correct map scale after QGIS adjusts extent.
- Re-measure real QGIS items after building. If candidate fails, try the next valid ranked candidate with fresh layout/resources. Log precise rejection reasons for all attempts; stop safely if none fit.
- Correct fallback orientation reporting. Distinguish a legacy geometry selection from a legacy implementation. Validate all permitted template/config combinations.
- Keep legend above opaque background panels (regression for `c811df7`); use consistent wrapped HPJ labels (regression for `79e7f84`). Test `B_UM-4a`, `A_UM-2`, `B_UM-2`, dense legends, long notes, inset maps and unusual territory shapes.

### 11.3 Validation and export

- Validate actual rendered item positions, page bounds, frames, overlaps, required elements, readable fonts, legend visibility and overflow, scale, north arrow, insets, and actual protected territory/feature coverage. Define allowed intentional containment and prohibited overlaps.
- Reports must distinguish `passed`, `failed`, `not_checked`; unknown booleans are null. Never hardcode success for checks that did not run.
- Validate PDF/PNG status, file structure, page count, page dimensions, image dimensions, DPI and readability. Current header checks alone cannot prove visual validity. Preserve vector PDF quality where possible.
- Improve export transaction semantics: stage PDF, PNG and report, verify before publish, and use rollback or a versioned output/manifest strategy so a failure between replacements does not leave inconsistent pairs. Clean temporary files, preserve earlier valid artifacts, prevent path traversal and avoid deleting shared QGIS layers.
- Per-sheet JSON quality report: site, map code, template/orientation, requested and actual scale, page size, map/territory/unused area ratios, territory size mm², legend measurements, checks, warnings, rejection reasons, export status and provenance. Version the schema and preserve compatibility where possible.

### 11.4 Acceptance for the layout phase

Generate all 39 maps for Šamorín and Modra in supported QGIS environments; compare old and new maps side by side. Record per-sheet metrics and actual visual differences, including territory size, scale, blank space, panel sizes, text/legend checks and overlap counts. Require 39/39 outputs, no missing thematic content, no clipping and no unapproved changes in scientific content. Set numerical improvement targets after recording a baseline; not every map must change if it is already optimal. QGIS 4.2.3 testing is outstanding. Do not call the phase complete merely because the package imports or because test counts increased.

## 12. P4 — Thematic map definitions (`maps_all.py`, `maps_vzfu.py`)

- Preserve all 13 MÚSES and 26 VZFU sheets and their semantic content; maintain a single explicit map registry with codes, titles, document part, required/optional layers, source notes, filename, scale preferences and builder.
- Refactor repeated load/style/label/add operations into reusable layer builders. Support declarative YAML/style definitions for stable symbol settings, order, legend text, filters, colors, pattern, opacity and label style; use Python for complex dynamic statistics and conditions. Validate schemas and avoid arbitrary code execution from configuration.
- Separate MÚSES survey/results maps and VZFU survey/proposal/final maps into cohesive modules; share definitions for map copies where only metadata differs. Keep compatibility entry points and filenames.
- Centralize class codes and legend definitions. Verify map copies (`A_UM-2`, `A_UM-3c`, `A_UM-3d`, etc.) preserve expected source content and distinct metadata.
- Preserve layer ordering, labels, cartographic conventions, source attribution and per-site overrides. Avoid indiscriminately marking previously optional layers as required.
- Improve `render_ref.py` CLI validation, WMS source selection, grid/coordinate labeling and error messages; keep its reference-image function separate from official sheet generation.

## 13. Testing and scientific validation policy

### 13.1 Test layers

- Syntax/import tests, Ruff, dependency/import-cycle checks; pure modules import without QGIS. No wildcard imports in new internal packages.
- Unit tests for configuration, geometry, clipping, units, CRS assumptions, area statistics, class rules, KES, BPEJ, scale, layout scoring, occupancy, export path safety, reporting and runner dependencies.
- Synthetic fixtures: empty/invalid/multipart geometries, holes, disconnected parts, overlaps/gaps, zero area, missing/NULL attributes, unknown class, degenerate azimuth, NoData, grid shifts, dense legends, long titles, extreme orientation and failed exports.
- Integration tests with real QGIS, GDAL and GRASS: source-to-layer workflows, topology, raster/attribute consistency, full map rendering and PDF/PNG export. Mocked tests do not count as real integration tests.
- Regression tests: compare GeoPackage schemas, features and geometries using documented tolerances, raster grid/class values, CSV statistics, JSON reports, map item positions and image previews. Allow documented nondeterministic rendering differences but never conceal meaningful differences.
- Scientific verification: compare with official data, independent computations, appropriate manually interpreted reference datasets and expert-reviewed outputs. Report uncertainties, resolution sensitivity and disagreement, not just successful execution.
- Fault injection: network failure, missing files, corrupt data, invalid CRS, failed processing, export failure, missing permissions, stale results and cleanup. Prove no false-success state.

### 13.2 Territories and validation evidence

Modra and Šamorín are initial regression/reference territories. Later test additional Slovak cadastral areas representing different conditions (lowland, hilly, mountainous, elongated, compact, fragmented and data-poor territories). These are proposed validation categories, not a claim that specific additional sites have been selected. Preserve separate site configurations and document input provenance, real/approximate boundary and field survey status. Avoid tuning all parameters to one territory.

For every release, publish a validation matrix: tested site, date, data/version, environment, commit, configuration hash, test results, map count, tolerances, known limitations and reviewer decisions. Track all non-executed checks explicitly. Establish acceptable quantitative tolerances with methodology and expert review rather than inventing arbitrary accuracy targets.

## 14. GitHub Actions and continuous integration

- Run Ruff and pure-Python unit tests on pull requests and pushes to relevant branches; use a declared Python/dependency matrix and deterministic small fixtures.
- Separate pure CI from QGIS/GDAL/GRASS integration workflows. Add suitable reproducible runners/containers or documented manual workflows once environments are verified; report skipped tests explicitly.
- Test the actual supported QGIS versions, including 3.38.3 and target 4.2.3 where available. Do not advertise support based only on install assumptions.
- Add scheduled or manually triggered integration/regression jobs where data licenses and runner resources permit. Avoid downloading large geodata or contacting public servers on every PR.
- Publish test summaries, logs, quality reports and permitted sample map artifacts; keep secrets out of logs and minimize workflow permissions. Pin dependencies/actions appropriately and update deliberately.
- Use issue/PR templates, release checklist, branch review rules where available, dependency monitoring and changelog. Do not enable auto-merge of unreviewed methodological changes.
- GitHub Actions is for automation and verification, not a hosted AI service for end users. Optional report-generation checks must not require installing a large LLM in CI.

## 15. Reproducibility, data management and evidence

Every completed run should be traceable to: site configuration, project version/commit, input dataset versions/checksums, acquisition metadata, effective scientific parameters, CRS and vertical datum, software environment, pipeline stages, warnings and output manifest. Keep per-site data separated; prevent one site's stale artifacts contaminating another. Use stable feature identifiers where possible. Record manual edits and their provenance.

Maintain data schemas, class dictionaries, units, file naming conventions, source/derived/manual distinctions and dependency definitions. Do not store credentials, private data, large unlicensed geodata, caches, `__pycache__`, `.pyc`, `.ruff_cache` or `.pytest_cache` in the repository. Provide small lawful sample fixtures and reproducible acquisition instructions.

## 16. Reports, texts and optional local AI

### 16.1 Deterministic reporting first

- Generate machine-readable evidence for existing MÚSES/VZFU tables, KES, area balances, map notes, evidence records, source attribution and feature-level reasons.
- Separate computations, interpretation rules, text templates and presentation. Provide reproducible Slovak draft texts; maintain English software documentation/interface where appropriate.
- Support draft sections for the existing MÚSES and VZFU documentation, with links to relevant map codes, tables, data sources and explicit uncertainty/field survey needs. Do not imply the complete PPÚ dossier is generated.
- Keep deterministic templates fully usable without any AI or network model. Expert can review, edit and approve the text; preserve the source facts and edits.

### 16.2 Optional Qwen integration — future feature, not a requirement

The maintainer will **not** install or host Qwen for end users. The repository may contain a local integration interface, installation documentation, prompts, structured report templates, methodological references and test fixtures. Users who want AI-assisted drafts install and run a suitable local Qwen model themselves (the discussed approximate 8 GB model footprint is illustrative, not a fixed RAM or model requirement; verify actual model and hardware needs before choosing).

- Opt-in only. Default pipeline must run without AI, paid API, account or model download. No automatic installation or model hosting in GitHub/GitHub Actions. Do not commit model weights or require them for CI.
- Provide a documented local backend configuration and interface; model/runtime choice is not fixed until evaluated. Keep adapter optional and handle offline/unavailable/insufficient-resource cases gracefully.
- Supply structured facts from validated outputs, not raw uncontrolled prompts. Restrict generation to MÚSES/VZFU report drafting; do not allow AI to invent measurements, legal requirements, references, classifications or planning decisions, change spatial layers or run arbitrary commands.
- Use versioned Slovak prompts, schemas, source references and explicit uncertainty markers. Validate numbers and map/table citations against evidence, reject unsupported claims or flag them for review. Clearly label generated drafts and require human approval.
- Record model identifier/version, prompt/template version, inputs and generation settings where practical; recognize that generative outputs are not necessarily deterministic. Preserve deterministic fallback and user-edited text.
- Tests use mocked backends and small fixed evidence fixtures; optional local-model tests may run separately. No dependency on an author's machine or background service.

## 17. User interface and future QGIS plugin

After stable computational and methodological foundations, consider a QGIS plugin as the specialized user-facing interface (v0.9). Reuse the same core; do not create a second scientific implementation.

Planned functions: choose site/official boundary, create/validate site config, inspect data coverage, select processing stages, view progress/errors, load generated layers, inspect map/table outputs, edit draft proposals and rerun dependent stages, export maps/reports, optional local-AI text drafting. Include Slovak-first labels and English interface/documentation where useful. Keep CLI supported and do not require GUI for reproducible runs. Plugin distribution, QGIS compatibility, installation, user testing and release criteria must be documented. This is not a universal GIS platform.

## 18. Documentation and scientific publication

Maintain these documents as responsibilities mature (avoid duplicating contradictory content):

| File | Purpose |
|---|---|
| `README.md` and existing language variants | Scope, installation, quick start, examples, limitations |
| `CONTRIBUTING.md` | Development rules and consolidated roadmap |
| `ARCHITECTURE.md` | Components, dependency direction, public contracts, stage graph |
| `ROADMAP.md` | Optional extracted version milestones linked to this policy |
| `METHODOLOGY.md` / `docs/methodology/` | Methods, formulas, sources, parameters, assumptions, applicability and revisions |
| `DATA_SOURCES.md` | Dataset register, licenses, metadata, source precedence, coverage |
| `VALIDATION.md` | Test design, scientific validation protocol, evidence and limitations |
| `CHANGELOG.md` | User-facing changes, fixes and methodological migrations |
| `CITATION.cff` | Software citation, authors, version and DOI once issued |
| `SECURITY.md` / `CODE_OF_CONDUCT.md` | Security reporting and contributor conduct |
| `LICENSE` | GPL-3.0-only software license and attribution guidance |

Prepare user and developer documentation, diagrams, example site configurations, data dictionary, reproducibility guide and expert-review instructions. Publish a project site through GitHub Pages when ready. Prepare a versioned scientific release, archive it through Zenodo for DOI if eligible/configured, and prepare a scientific software publication or methodological paper. These are future deliverables; no DOI, journal acceptance or publication is claimed. Cite the actual release and methodological sources; do not fabricate bibliographic details.

## 19. Consolidated release roadmap (Master Plan 2.0)

The original version sequence is retained. The immediate engineering priorities P0–P5 are workstreams, not additional version numbers. Several milestones may overlap; mark completion only when acceptance evidence exists. No speculative calendar promises.

| Version | Main goal | Acceptance gate |
|---|---|---|
| v0.1 | Baseline Modra | Freeze current working outputs, catalogue 39 maps, source/config manifest, known limitations and repeatable run instructions. |
| v0.2 | Slovak methodological audit | Inventory methods/39 sheets; verify primary sources, classifications, legal/technical assumptions, errors and unresolved questions. |
| v0.3 | Engineering stability | Modular architecture, shared core, explicit stage dependencies, configuration validation, test/CI baseline, reliable errors and regression evidence. Layout refactor and 39/39 Šamorín fixes are reported progress here. |
| v0.4 | Official Slovak geodata | Source registry, robust acquisition, validation/provenance, reproducible preprocessing, coverage/uncertainty handling. |
| v0.5 | MÚSES | Modular VM1/PPV, biocentres, biocorridors, interaction elements, measures, KES, evidence records and expert review; validated outputs. |
| v0.6 | VZFU | Modular soil, water, transport/access, hony, functions, constraints, balances; documented design rules and validation. |
| v0.7 | Cartography and reports | Adaptive layouts, all 39 sheets, measurable cartographic quality, structured tables/evidence, deterministic Slovak texts; optional local AI only when foundation is ready. |
| v0.8 | Multi-territory scientific validation | Modra, Šamorín and approved contrasting Slovak sites; independent references, uncertainty/sensitivity, expert review and published validation matrix. |
| v0.9 | QGIS plugin / public beta | Usable specialized plugin, CLI/core parity, install docs, compatibility and feedback; no unsupported claims. |
| v1.0 | Scientific release | Reproducible versioned software, documented methods/data, tested supported environments, release artifacts, GitHub Pages, citation/Zenodo DOI when configured, scientific publication preparation. |

## 20. Immediate implementation order

1. Preserve and verify the current `refactor/layout-architecture` baseline. Review local commits/dirty files, run full integration tests, update existing outputs only deliberately. Do not merge before review.
2. Continue layout optimization on the modular package without another global rewrite: content measurement, panel efficiency, occupancy, protected features, placement, dynamic scale bar, fallback attempts, full validation and transactional export; compare all 39 maps.
3. In a coordinated separate workstream, refactor `common.py`, `site_cfg.py`, and `run.py`; migrate explicit imports and introduce shared GIS helpers and stage dependencies. Avoid simultaneous conflicting changes in shared files.
4. Refactor `build_vzfu.py`, `build_design.py`, `build_vm1.py`, `step3_kes.py` and `step3_ev.py` using behavior-preserving baselines.
5. Conduct scientific audit of BPEJ, Bpv, LS, historical classification, conifer detection, boundary geometry and all planning assumptions; issue methodological fixes separately.
6. Stabilize data acquisition/preparation and provenance; improve reliability of official Slovak sources and optional supplementary sources.
7. Refactor thematic map definitions and shared styles, preserve map catalogue, expand layout/regression and CI coverage.
8. Implement deterministic report/evidence outputs, then optional local Qwen adapter if approved.
9. Validate additional Slovak territories, prepare plugin beta, documentation, release and publication.

Independent tasks may proceed in parallel only when interfaces and output ownership are agreed, with narrow branches and coordinated merges. Do not ask multiple coding agents to edit shared core modules simultaneously without coordination.

## 21. Long-term extensions beyond v1.0

The project remains MÚSES & VZFU in the current roadmap. After v1.0, additional PPÚ-related stages may be proposed for v2.x–v4.x as separate modules or products, with separate scope, legal/methodological research, expert review and architectural decision records. Exact future PPÚ features and version assignments are not committed. Do not implement land ownership redistribution, cadastral/legal transactions, universal scenario optimization or a complete PPÚ system as a side effect of current work. New features must not compromise the core scientific identity.

## 22. Acceptance checklist for every contribution

- [ ] Scope matches MÚSES/VZFU in Slovakia.
- [ ] Baseline and intended changes documented; unrelated work preserved.
- [ ] Architecture responsibilities and public compatibility respected.
- [ ] No unexplained scientific constants or silent classification/default changes.
- [ ] Inputs, units, CRS, NoData and uncertainty handled explicitly.
- [ ] Tests executed and actual results recorded; unexecuted checks identified.
- [ ] Scientific results compared against baseline or separately justified.
- [ ] Cartographic changes include visual and quantitative evidence where applicable.
- [ ] No hidden failed stage, stale output or fabricated validation result.
- [ ] Documentation, licenses and data attribution updated as needed.
- [ ] No unrelated rewrites, placeholder modules, unauthorized pushes or language migrations.

## 23. Instructions for AI coding agents

Read `CONTRIBUTING.md` before editing. Inspect the repository and current branch, not just old conversation summaries. Implement the assigned task and report exact changes and evidence. Preserve scientific behavior during refactoring. Do not invent references, input data, measurements, execution results, tests or acceptance. State limitations honestly. Do not create a competing architecture, unnecessarily increase the number of modules, rewrite the repository in another language, or broaden the scope to full PPÚ without approval. Use Python/PyQGIS. The objective is maintainable, scientifically defensible, reproducible software and useful maps — not more code.

## 24. Findings of the terrain batch, December 2026

71 cadastral areas, about one per geomorphological unit (list and reasons: `TERRAIN_SITES.md`), were run one after
another with `tools/terrain_batch.py` on QGIS 4.2.3 / Windows, 2026-12-15 17:26 to 2026-12-16 15:39. The ŠGÚDŠ
geology service was down for the whole batch, so geology-dependent outputs (B_UM-2, B_UM-5, OP 4, IG-based PPV) are
empty with a note on the sheet. Per-site statistics are in `work/_tests/<site>/stats.json` and `work/_tests/stats.csv`;
the cross-site table is produced by `tools/terrain_compare.py` (`work/_tests/compare.csv`). Each problem has its own
file in `errors/`.

**Result:** 61 of 71 sites gave all 39 PDFs; 5 sites lost 1–3 sheets; 2 sites lost 9 sheets; 3 sites gave none.

| Error | Problem | Sites | State on `test/terrain-batch` |
|---|---|---|---|
| E01 | `common.QGIS` missing, map scripts crash | all | fixed |
| E02 | geology download fails silently, later steps crash | all | worked around (empty layers, sheet notes) |
| E03 | DVRM05 URL of ÚGKK returns 404 | all | fixed (PROJ CDN fallback, shared cache) |
| E04 | Qt5 enum in the layout engine under Qt6 | all | fixed |
| E05 | DMR clip by obvod empty (cutline invalid in pixel space) | Žolná, Pečovská Nová Ves | fixed, verified on Žolná (39/39 PDF) |
| E06 | conifer detection crashes without forest | Malý Čepčín | fixed |
| E07 | hypsometry step for relief > 1800 m | Tatranská Javorina | fixed |
| E08 | map scripts exit 0 with missing sheets | 5 sites | fixed |
| E09 | Overpass outage loses the whole site | Hvozdnica, Stratená, Nová Bošáca (Klokočov) | partly fixed (longer retry) |
| E10 | legend/notes overflow, sheet not rendered (notes gap counted without notes; label re-wrapped on every attempt) | Herľany, Lutiše, Zborov, Ždiar | fixed, verified on Herľany |
| E11 | historical map: unrecognised area counted as arable | 33 mountain/forest sites | fixed ("nerozpoznané" class for hachured areas), verified on Žolná, Herľany |
| E12 | historical map: arable remainder lost (GeometryCollection rejected silently) | 15 sites | fixed, verified on Žolná |
| E13 | no biocentre in forest sites, RBc/NRBc never placed | 6 sites with 0 MBc; all sites for RBc | MBc fixed (MSPA core, `scripts/mspa.py`), verified on Herľany; RBc/NRBc **open** |
| E14 | hon above 100 ha | Pliešovce | **open** (low) |

### 24.1 What needs to be fixed, in order

1. **Make failures visible (P0).** `run.py` must stop, or skip dependent steps, after a failed download or
   preparation step (E02, E09); every script that can lose output must exit non-zero (E08 done for maps). The run
   summary should list missing sheets and empty layers. A site with missing inputs must never end with "Hotovo."
2. **Historical land use, B_UM-7 (P1, scientific).** E11 and E12 together made the historical table unusable on
   48 of 68 sites. Both are fixed on this branch (unreadable hachured areas are a separate class; the arable
   remainder is kept). Still needed: recognise forest under hachures (colour III. VM or II. VM), re-run all sites and
   review the threshold on towns.
3. **Layout (P4).** E10 is fixed (fit check without notes, idempotent label wrapping, more fallback candidates).
   The fit check now uses the real legend width. Still: a regression test that renders one sheet twice in one
   process and compares legend labels.
4. **MÚSES in forest landscapes (P2, methodology).** E13: local biocentres inside the forest complex now come
   from the MSPA core (`scripts/mspa.py`, port of miallib `mspa.c`; 50 m edge, 10 ha, at most 2). Still: check
   against GuidosToolbox, prefer protected areas when choosing the core, use them as RBc/NRBc candidates.
5. **Robust acquisition (P3).** E03, E09: every external URL needs a tested fallback or a clear error; drop or use
   `osm_ele`; check the services once before a run (`tools/terrain_batch.py` does this for ÚGKK and VÚPOP).
   Re-run Hvozdnica, Stratená and Nová Bošáca, and the whole batch once ŠGÚDŠ is back.
6. **Geometry hygiene (P0/P1).** E05, E12: build the obvod once as a valid, slightly simplified geometry and use it for
   all vector overlays and raster masks; check every overlay result for area loss.
7. **Edge cases in the computation.** E06, E07, E14: empty selections, extreme relief and very large blocks need
   explicit handling and a test each.
8. **CI on QGIS 4.x.** E01 and E04 would have been caught by running the map step once in the `qgis/qgis:4.2.3`
   image; add one small site (Mojš, ~7 min) as an end-to-end test that asserts 39 PDFs and a non-zero exit on failure.

### 24.2 Observations that are not errors

- Bpv offset (DVRM05) ranges from 37.5 m (Nová Sedlica, Čertižne) to 43.8 m (Chlaba); consistent with the quasigeoid.
- KES changes by only +0.01 to +0.2 between the current and proposed state; expected for measures limited to
  MÚSES elements and protective strips, but worth stating in the report.
- VM 1 "ostatné plochy" above 15 % in Mojš (reservoir construction area) and Tatranská Javorina (rock and scree above
  the tree line); check whether rock and dwarf pine should get their own VM 1 classes.
