# E14 – a hon larger than 100 ha

- **Severity:** low
- **Found on:** t_pliesovce (Hon 24: 115.5 ha, TTP)
- **Step:** `vzfu` (`build_vzfu.py`)

## Symptom

`VZFU_hony.csv`: Hon 24, 115.52 ha, TPK T2, function TTP. All other sites have hony below 100 ha (typically 5–50 ha).

## Cause

Hony are split only by fixed barriers (roads, MÚSES, forest, built-up). A large continuous grassland block without
roads or streams stays one hon.

## Fix

Not fixed.

## Still to do

- Split hony above a size limit (config, e.g. 50 ha for arable, 100 ha for TTP) along proposed field roads or contour
  lines; or at least print a WARNING.
