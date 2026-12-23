# layout_engine – architecture

Adaptive sheet layout (A3; A2–A0 and atlas sheets on request) for the MÚSES
and VZFU maps. `scripts/layout.py` is
only a compatibility facade; map scripts keep using `from layout import *`.

## Pipeline

`Sheet.render(name)` delegates to `LayoutEngine.render(sheet, name)`:

```
resources.manage(owned layers)            rendering/resources.py
  prepare_context   config, study area, bounds       engine.py
  renderer.start    layout, map item, legend         rendering/renderer.py
  renderer.measure  legend size per column count,    components/legend.py
                    panel text + QGIS text metrics   rendering/text_metrics.py
  plan_layout       candidates + rejection reasons   candidates.py, scoring.py
  for the best candidates (at most 4), until one validates:
    renderer.build  components in stacking order;    components/*
                    occupancy → decoration placement rendering/occupancy.py
    validator       structured ValidationResult      validation/
  exporter          temp files → verify → publish    export/manager.py
  reporter          <name>.layout.json               report.py
```

## Measured layout

* Text is wrapped by measured width (`text_fit.fit_text` with
  `LabelTextMetrics`, i.e. `QgsLayoutItemLabel.sizeForText`), both when
  planning and when drawing, so planned and drawn heights agree.
* Header and information boxes are as tall as their text; the horizontal
  band is as tall as its tallest cell (at most 78 mm). Notes are measured at
  each candidate's legend width.
* The main map's content is rendered at 1 px/mm (`render_occupancy`) and
  grown by 1.5 mm. North arrow, scale bar and inset take the anchor in the
  best coverage class (free ≤ 2 %, light ≤ 15 %, heavy); within a class the
  conventional position wins, so on maps covered everywhere they stay put.
* The scale bar has four 1/2/2.5/5·10ⁿ m segments, at most 80 mm and 30 % of
  the frame; its tick labels, measured in the bar's font, must not touch
  (otherwise 3 or 2 segments, then longer segments). Its background is sized
  to the bar QGIS draws.
* A candidate failing final validation is reported and the next one is
  rendered on a fresh layout; with no usable candidate the error lists why
  each template/column combination was rejected.

Project layers owned by the sheet (its layers and inset layers) are removed
when the block ends, also after any failure; layers registered by other code
are never touched.

## Series scale and readability concessions (ARC-013)

Every sheet has a **target scale**: `layout.scale.series` if set, otherwise
the most detailed standard scale at which the sheet's bounds fit the map
frame of a reference geometry (classic with a 130 mm panel, vertical with
104 mm, horizontal with its 78 mm band) on the first allowed format. It does
not depend on the legend, so all sheets with the same extent share it; the
orientation of the reference template reaching it is the series orientation.

Candidates are generated for every format × concession × template × column
count and ranked (larger first) by: reaches the target scale → smaller
format → series orientation → cheaper
concession → weighted score. Concessions are bits, cheapest first:

| Bit | Concession | Effect |
|---|---|---|
| 1 | `smaller_font` | legend labels at `legend.minimum_font_size` (7 pt) |
| 2 | `wide_panel` | side panel up to 200 mm for a 2–3 column legend |
| 4 | `notes_on_map` | notes in a white box in a free corner of the map frame; refused if it would cover content |

A legend on a separate `<name>_legenda` sheet is prepared in
`templates/legend_sheet.py` but not wired in: it changes the set of output
files and awaits a separate decision.

A sheet whose legend fits at 8 pt in the standard panel is unaffected. When
no candidate reaches the target, the most detailed scale wins and the report
warns `scale 1:… is coarser than the series target 1:…`.

```yaml
layout:
  page:
    format: [A3, A2]     # formats allowed, tried smallest first (default A3)
    atlas: true          # split into sheets when the target fits no format
    atlas_overlap: 0.05  # share of a sheet repeated on its neighbour
  scale:
    series: 10000        # target scale of the series (default: derived)
```

With `atlas: true` and the target out of reach on every format, the sheet is
rendered as an overview (whole territory, coarser scale, numbered sheet grid)
plus `<name>_list_NN` sheets at the target scale; sheets that do not touch
the study area are dropped (`geometry/atlas.py`).

`layout.json` adds `page_format` (actual), `target_scale`, `concessions`,
and `atlas_sheets` when used.

## Modules

| Module | Responsibility | PyQGIS |
|---|---|---|
| `models.py`, `context.py` | dataclasses: config, candidate, sheet identity, site metadata, context, check/validation/export results | no |
| `config.py` | parse and validate the site YAML `layout` section | no |
| `geometry/` | extent, scale, orientation, occupancy, decoration placement, page formats, atlas grid | no |
| `templates/` | page regions and header/info text blocks per template (`side_panel.py`: classic, vertical, legacy; `horizontal.py`; `legend_sheet.py`, not wired in yet) | no |
| `candidates.py`, `scoring.py` | candidate generation, scoring, deterministic selection | no |
| `text.py`, `text_fit.py` | header/metadata texts; measured wrapping and block stacking | no |
| `validation/` | geometry, readability, completeness, overlap checks → `CheckResult` | no |
| `export/paths.py`, `verify.py`, `manager.py` | output paths, file verification, transactional export | no |
| `report.py` | JSON report built only from executed checks and verified exports | no |
| `engine.py` | `LayoutEngine` orchestration (collaborators injected) | no |
| `sheet.py` | `Sheet` content/identity, per-sheet override queue | no |
| `rendering/resources.py`, `rendering/study_area.py` | layer ownership, boundary measurement (duck-typed) | no |
| `styling/` | symbols, labels, typography, layer loading | yes |
| `rendering/factory.py`, `session.py`, `renderer.py` | item construction, render session, component order | yes |
| `rendering/text_metrics.py`, `occupancy.py` | QGIS text measurement; map content occupancy grid | yes |
| `components/` | frame, map frame, header, legend, notes, north arrow, scale bar, metadata, inset | yes |
| `export/pdf.py`, `export/png.py` | QGIS writers | yes |
| `runtime.py` | wires the QGIS engine from `common` (only module reading site globals) | yes |

`tests/test_layout_architecture.py` enforces that the "no" modules import
without PyQGIS, that the package has no import cycles and no wildcard imports.

## Validation states

Each check is `passed`, `failed` or `not_checked`. Failed checks stop the
render before export. `not_checked` is never reported as success: the report
lists it under `checks`, adds its reason to `warnings`, and fields derived
from an unexecuted check are `null`.

`layout_overlap` checks every placed box (map, panel, header, legend, notes,
information block, decorations): each stays inside its container and does
not overlap a sibling; `invalid_overlaps` is the measured count.
`content_protection` fails when a decoration covers map content although a
content-free anchor existed; unavoidable coverage is listed in `warnings`.

## Extending

* New component: a class with `build(session, …)` receiving its placement;
  call it from `LayoutRenderer.build` at the intended stacking position,
  record its name and its box (`built.place(name, rect, container)`); add it
  to `validation/completeness.py` if required.
* New template: a geometry function and text blocks in `templates/`, a
  `Template` member, and an entry in `templates/__init__.py`.

## Legacy template

The legacy template is the fixed pre-adaptive A3 geometry (`LEGACY_MAP`,
`LEGACY_PANEL`). It is selected explicitly through
`layout.templates.fallback: legacy` (the default) and only when no allowed
template yields a valid candidate. It is rendered by the same components,
export and resource management as the adaptive templates.
