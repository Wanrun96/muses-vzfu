# E02 – ŠGÚDŠ download fails silently and MÚSES / VZFU crash later

- **Severity:** critical (MÚSES, KES, evidenčné listy and VZFU are not computed)
- **Found on:** t_mojs (Mojš, 838187), 2026-12-14 22:40
- **Step:** `stiahnut` (`fetch.py`), consequences in `muses`, `vzfu`

## Symptom

`https://ags.geology.sk/arcgis/rest/services/...` did not answer (WinError 10060, connection timeout; `www.geology.sk` answered 200).
All 7 ŠGÚDŠ layers failed (`geologia50`, `geologia50_linie`, `igr50`, `hg50_vrchny`, `kvarter`, `hgr`, `ig_rajon_atlas`).
`fetch.py` printed `FAIL ...` and exited with 0, so the run continued, and then:

```
build_design.py  RuntimeError: missing layer geologia50
step3_kes.py     RuntimeError: missing layer opatrenia
step3_ev.py      RuntimeError: missing layer geologia50
build_vzfu.py    RuntimeError: missing layer opatrenia
```

## Cause

`scripts/fetch.py:99-103` catches every exception per layer and only prints `FAIL`. The step `stiahnut` is not mandatory in run.py,
and `build_design.py` requires `geologia50` (landslides for OP 4, IG rajóny for PPV) without a fallback.

## Fix

1. `fetch.py` must exit non-zero when a required layer (`geologia50`, `igr50`) fails; run.py should stop with a clear message
   ("ŠGÚDŠ nedostupné, spusti znova neskôr") instead of a cascade of 4 unrelated errors.
2. Longer retry with pauses for `ags.geology.sk` (like `overpass_query`).
3. Optionally: let `build_design.py` continue without geology (no OP 4, default PPV) and write a warning to the map notes.
