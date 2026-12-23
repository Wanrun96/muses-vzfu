# E08 – map scripts exit 0 when sheets fail

- **Severity:** high for automation (missing sheets are invisible to `run.py`, CI and the batch runner)
- **Found on:** every site with missing sheets: t_herlany (36/39), t_lutise (38), t_zborov (37), t_zdiar (37),
  t_tatranska_javorina (38), t_zolna and t_pecovska_nova_ves (30); terrain batch 2026-12-15/16
- **Step:** `mapy` (`maps_all.py`, `maps_vzfu.py`)

## Symptom

`run.py` prints `maps_vzfu.py OK` and `Hotovo.`, while the log contains `FAILED A3b` and the PDF is missing.
Herľany, Lutiše, Zborov, Ždiar and Tatranská Javorina ended with exit code 0 although sheets were missing.

## Cause

Both scripts catch every exception per sheet, print the traceback and `FAILED <sheet>`, and continue; nothing is
remembered, so the process ends with 0. Already noted as point 2 of E01.

## Fix applied on branch `test/terrain-batch`

Failed sheets are collected; after the loop the script prints `FAILED sheets: …` and exits 1. Remaining sheets are
still rendered.

## Still to do

- `run.py` continues after a failed step (see E09); a missing-sheet summary at the end of `run.py` would help users.
