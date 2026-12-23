# E11 – historical land use: everything unrecognised counts as arable land

- **Severity:** high (B_UM-7 and its table are wrong for mountain and forest sites)
- **Found on:** 33 sites where today >50 % is forest/NDV but >50 % is "arable" in 1876–1884; worst: t_tatranska_javorina (95 % arable in 1876–1884), t_blatnica (8193 ha arable,
  109 ha forest), t_nova_sedlica (3145 ha arable, 11 ha forest), t_demanovska_dolina, t_olejnikov, t_vikartovce
- **Step:** `historia` (`hist_detect.py`, `build_hist.py`)

## Symptom

`B_UM7_historicke_vs_sucasne.csv` for Tatranská Javorina: arable 8910 ha (95 %) in 1876–1884, 3 ha today;
forest 170 ha then, 7227 ha now. Historically these areas were forest, mountain pasture and rock.

## Cause

`hist_detect.py` finds forest only by the open-circle tree signs of the III. military survey. In mountains the sheet
is covered by dense relief hachures; the circles merge with the hachures and are not found (the control image shows a
handful of detections in a fully forested valley). `build_hist.py` then assigns the whole remainder of the obvod to
arable land ("Plochy bez rozpoznaných značiek sa zaraďujú do ornej pôdy"). This assumption holds for lowland
cadastres only (it was tuned on Modra/Mojš-type sites).

## Fix applied on branch `test/terrain-batch`

New class **"nerozpoznané"** (unreadable): where the sheet is densely covered by relief hachures, rock drawing or
lettering, a missing sign says nothing, so the cell is not assigned to arable land.

- `hist_detect.py`: share of dark pixels in a 100 m window; cells above 0.30 that survive an 80 m morphological
  opening (removes roads, streams and lettering lines) become class 4. Configurable as
  `historia.necitatelne_prah` and `historia.necitatelne_otvorenie_m`. Magenta in `hist_kontrola.png`.
- `build_hist.py`: class 4 is assigned before the arable remainder; new table row "nerozpoznané (III. VM nečitateľná)".
- `maps_all.py` (B_UM-7): hatched category and a note with its area.

Calibration (share of the sheet marked unreadable): Bučany 7 % (only village cores and road crossings, where houses
are detected first), Žolná 47 %, Sebechleby 69 %, Blatnica 80 %, Herľany 92 %, Tatranská Javorina 94 %.

Result:

| Site | arable 1876–84 before | after | unreadable | arable today |
|---|---|---|---|---|
| Žolná | 1221.5 ha (95 %) | 521.6 ha (40 %) | 699.8 ha (54 %) | 361.9 ha |
| Herľany | (0 ha, E12) | 40.4 ha (7 %) | 514.2 ha (90 %) | 37.4 ha |

The B_UM-7 map of Žolná shows the unreadable class on the hachured slopes and arable land on the valley floor and
flat ridges, as on the sheet.

## Still to do

- Forest under hachures is still not recognised; the unreadable share in the mountains is honest but large. Use the
  colour III. VM or II. VM, or the coniferous/deciduous signs at a lower threshold inside unreadable areas.
- Re-run `historia` on all sites; check the threshold on lowland sites with dense lettering (towns).
