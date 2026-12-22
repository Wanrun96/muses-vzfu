# SPDX-License-Identifier: GPL-3.0-only
"""Hourly ERA5 winds for preliminary windbreak orientation. No QGIS dependency."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


START = datetime(2016, 1, 1)
END = datetime(2026, 1, 1)  # exclusive, fixed so the design is reproducible
MONTHS = tuple(range(1, 13))
SPEED, DIRECTION = "wind_speed_10m", "wind_direction_10m"
SECTORS = "S SSV SV VSV V VJV JV JJV J JJZ JZ ZJZ Z ZSZ SZ SSZ".split()
MANUAL = "Zadaj overený smer číslom v muses.vetrolamy.smer_vetra_deg."


@dataclass(frozen=True)
class Rose:
    months: tuple
    valid: int
    calm: int
    p90: float
    all_counts: tuple
    strong_counts: tuple
    direction: float
    concentration: float
    grid: tuple = ()

    @property
    def belt(self):
        return (self.direction + 90) % 180


def _counts(angles):
    bins = [0] * len(SECTORS)
    for angle in angles:
        bins[int((angle + 11.25) // 22.5) % 16] += 1
    return tuple(bins)


def analyse(samples, months=MONTHS, grid=()):
    """Each sample is (speed in m/s, meteorological direction in degrees)."""
    pairs = []
    total = calm = 0
    for speed, angle in samples:
        total += 1
        if type(speed) not in (int, float) or not math.isfinite(speed) or speed < 0:
            continue
        if speed == 0:
            calm += 1
        elif type(angle) in (int, float) and 0 <= angle <= 360:
            pairs.append((speed, angle % 360))
    valid = len(pairs) + calm
    if not pairs or valid < 0.9 * total:
        raise ValueError(f"Chýba smer vetra alebo viac ako 10 % hodín ERA5. {MANUAL}")
    p90 = sorted(v for v, _ in pairs)[math.ceil(0.9 * len(pairs)) - 1]
    strong = [a for v, a in pairs if v >= p90]
    # Doubling the angles puts opposite winds on the same axis. All qualifying
    # hours have equal weight, including ties at the 90th percentile.
    radians = [math.radians(a) for a in strong]
    c = math.fsum(math.cos(2 * a) for a in radians)
    s = math.fsum(math.sin(2 * a) for a in radians)
    concentration = math.hypot(c, s) / len(strong)
    if concentration < 0.2:
        raise ValueError(f"Nevýrazná os silného vetra (R₂ = {concentration:.2f}). {MANUAL}")
    axis = math.atan2(s, c) / 2
    # Name the end towards which more of the wind origins project.
    if math.fsum(math.cos(a - axis) for a in radians) < -1e-10:
        axis += math.pi
    direction = round(math.degrees(axis), 8) % 360
    return Rose(months, valid, calm, p90, _counts(a for _, a in pairs),
                _counts(strong), direction, concentration, grid)


def _hourly(raw, lat, lon):
    response = json.loads(raw)
    units, data = response["hourly_units"], response["hourly"]
    hours = (END - START).days * 24
    if (units[SPEED] != "m/s" or units[DIRECTION] != "°" or response["utc_offset_seconds"] != 0
            or abs(response["latitude"] - lat) > 0.4 or abs(response["longitude"] - lon) > 0.4
            or any(len(data[key]) != hours for key in ("time", SPEED, DIRECTION))):
        raise ValueError("Neočakávané jednotky, poloha alebo počet hodín ERA5")
    for i, t in enumerate(data["time"]):
        if datetime.fromisoformat(t) != START + timedelta(hours=i):
            raise ValueError("Nesúvislý časový rad ERA5")
    return data, (response["latitude"], response["longitude"])


def estimate(raw_dir, latitude, longitude, months=MONTHS):
    if (not isinstance(months, (list, tuple)) or not months
            or any(type(m) is not int or m not in MONTHS for m in months)):
        raise ValueError("muses.vetrolamy.mesiace_vetra – zadaj zoznam mesiacov 1 až 12")
    months = tuple(sorted(set(months)))
    lat, lon = round(latitude, 4), round(longitude, 4)
    cache = Path(raw_dir) / f"era5_{lat:.4f}_{lon:.4f}_{START.year}_{END.year - 1}.json"
    url = "https://archive-api.open-meteo.com/v1/archive?" + urlencode(dict(
        latitude=f"{lat:.4f}", longitude=f"{lon:.4f}", start_date=START.date(),
        end_date=(END - timedelta(days=1)).date(), hourly=f"{SPEED},{DIRECTION}",
        wind_speed_unit="ms", timezone="UTC", models="era5"))
    try:
        if cache.exists():
            data, grid = _hourly(cache.read_bytes(), lat, lon)
        else:
            request = Request(url, headers={"User-Agent": "muses-vzfu/1.0 (academic project)"})
            with urlopen(request, timeout=45) as response:
                raw = response.read()
            data, grid = _hourly(raw, lat, lon)
            cache.parent.mkdir(parents=True, exist_ok=True)
            tmp = cache.with_suffix(".tmp")
            tmp.write_bytes(raw)
            tmp.replace(cache)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise RuntimeError(f"Skontroluj údaje ERA5 ({cache}) a pripojenie k Open-Meteo. {MANUAL}") from exc
    samples = ((v, a) for t, v, a in zip(data["time"], data[SPEED], data[DIRECTION])
               if int(t[5:7]) in months)
    return analyse(samples, months, grid)
