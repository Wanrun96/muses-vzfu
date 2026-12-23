# E13 – forest-dominated sites get no biocentre; regional elements are placeholders

- **State:** partly fixed (local biocentres from the MSPA core); RBc/NRBc open
- **Severity:** medium (methodology; MÚSES without a biocentre is not a system)
- **Found on:** t_herlany (86 % forest), t_kremnicke_bane, t_malinec, t_nova_sedlica, t_olejnikov, t_smolnicka_huta:
  0 biocentres. On all 71 sites: 0 RBc / NRBc, and the forest is always one element `RBk L lesný komplex (prvok RÚSES –
  kód a vymedzenie overiť)`, including Tatranská Javorina inside TANAP.
- **Step:** `muses`

## Symptom

`bilancia_prvkov_MUSES.csv` for Herľany: RBk L 516 ha, two MBk, two IP, no MBc. Log: `biocentres []`.

## Cause

Local biocentres are searched only among non-forest vegetation (NDV, meadows) outside the forest complex; the forest
complex itself is always classified as a regional biocorridor placeholder. No RÚSES/NÚSES data are downloaded,
so regional and supra-regional biocentres are never placed, even in national parks and Natura 2000 sites which are
already downloaded (`osm_protected`).

## Fix (partial, local biocentres)

`scripts/mspa.py` is a numpy/scipy port of MSPA (Soille & Vogt 2009) after miallib `core/c/mspa.c`
(ec-jrc/jeolib-miallib, GPL-3.0). Core, islet, edge and perforation follow mspa.c; connectors (bridge, loop,
branch) are classified per component instead of the anchored skeleton and watershed of mspa.c, so they are not
pixel-identical with GuidosToolbox. Tests: `tests/test_mspa.py`.

`build_design.forest_core_biocentres`: when the largest forest patch becomes the forest complex (RBk L), forest
and NDV are rasterised at 5 m, MSPA with a 50 m edge gives the core, and the largest core parts in the obvod
(≥ 3 ha, at most 2) each give one MBc: the part farthest from the forest edge, 10 ha. Options
`muses.mspa.{okraj_m, mbc_ha, max_mbc, pixel_m}` (see `sites/sablona.yaml`). A run with no biocentre at all
prints `WARNING: no local biocentre – doplniť biocentrum (E13)`.

Verified on t_herlany: MSPA core 315 ha in 11 parts; MBc 1 Ružový dol 10.1 ha, MBc 2 Stráne 11.6 ha inside
RBk L (516 ha); before: no biocentre.

## Still to do

- Compare `mspa.py` with GuidosToolbox on one site (core/edge should match; connectors may differ).
- Re-run the other five sites with 0 MBc (Kremnické Bane, Malinec, Nová Sedlica, Olejníkov, Smolnícka Huta).
- Prefer protected areas (NPR/PR, Natura 2000) when choosing the core, and use them as candidate RBc/NRBc.
- Load the RÚSES of the district where available; RBc/NRBc are still never placed.
