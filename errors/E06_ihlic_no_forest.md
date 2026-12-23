# E06 – conifer detection crashes when the obvod has no forest

- **Severity:** low (no sheet missing, but the step fails and the run exits 1)
- **Found on:** t_maly_cepcin (Malý Čepčín, 0 % forest land), terrain batch 2026-12-15
- **Step:** `muses` (`step5_ihlic.py`)

## Symptom

```
IndexError: index -1 is out of bounds for axis 0 with size 0      (np.percentile of an empty array, step5_ihlic.py:28)
```

## Cause

`les = rast("vm1", "kod = 5") & rast("obvod", ...)` is all False in a cadastre without forest land; the brightness
threshold is a percentile of an empty selection.

## Fix applied on branch `test/terrain-batch`

If there is no forest, the conifer mask is empty and a WARNING is printed; the N-facing share prints 0.

## Still to do

- Nothing for this case. Consider whether NDV (VM 1 code 6) should also be searched for conifers (Malý Čepčín has 6 % NDV).
