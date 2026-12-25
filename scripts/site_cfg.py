# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Nastavenia katastrálneho územia (sites/<nazov>.yaml) a cesty k pracovnému priečinku.
# Modul nepotrebuje QGIS – používajú ho aj sťahovacie skripty a skripty len s GDAL/numpy.
import os, math, sys
import yaml
import numpy as np
from cli_i18n import cli_text

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _find(name):
    for p in (name, os.path.join(REPO, "sites", name), os.path.join(REPO, "sites", name + ".yaml")):
        if os.path.isfile(p):
            return os.path.abspath(p)
    raise SystemExit(cli_text("site_not_found", name=name))


def _load():
    name = os.environ.get("KP_SITE")
    if not name:
        raise SystemExit(cli_text("site_required"))
    path = _find(name)
    with open(path, encoding="utf8") as file:
        cfg = yaml.safe_load(file) or {}
    base = os.path.dirname(path)
    rel = lambda p: p if os.path.isabs(p) else os.path.normpath(os.path.join(base, p))
    cfg["_path"] = path
    cfg["_slug"] = os.path.splitext(os.path.basename(path))[0]
    cfg["_work"] = rel(cfg.get("pracovny_priecinok", os.path.join("..", "work", cfg["_slug"])))
    # no shp from the assignment: the obvod is built from the k. ú. boundary minus the built-up area (step 'obvod_ku')
    cfg["_obvod_shp"] = rel(cfg["obvod_shp"]) if cfg.get("obvod_shp") else os.path.join(cfg["_work"], "data", "obvod_z_ku.gpkg")
    return cfg


SITE = _load()
# An automatic service outage keeps the user's chosen working directory and boundary.
TERRAIN_WITHOUT_VUPOP = os.environ.get("KP_TERRAIN_MODE") == "without-vupop"
AUTO_WITHOUT_VUPOP = os.environ.get("KP_AUTO_WITHOUT_VUPOP") == "1"
WITHOUT_VUPOP = TERRAIN_WITHOUT_VUPOP or AUTO_WITHOUT_VUPOP
if TERRAIN_WITHOUT_VUPOP:
    if not SITE["_slug"].startswith("t_") or SITE.get("obvod_shp"):
        raise ValueError("This mode requires a terrain campaign site with a derived boundary")
    SITE["_work"] = os.path.join(REPO, "work", "bez_vupop", SITE["_slug"])
    SITE["_obvod_shp"] = os.path.join(SITE["_work"], "data", "obvod_z_ku.gpkg")


def cfg(key, default=None):
    """Hodnota SITE podľa bodkovanej cesty, napr. cfg('vzfu.ttp_podiel_svahy_12', 0.5)."""
    v = SITE
    for k in key.split("."):
        if not isinstance(v, dict) or k not in v:
            return default
        v = v[k]
    return v


QGIS = (os.environ.get("QGIS_ROOT") or cfg("qgis") or os.environ.get("OSGEO4W_ROOT")
        or (os.path.dirname(os.path.dirname(sys.executable)) if os.name == "nt" else "/usr"))


def qgis_paths():
    """(prefix, plugins) pre QgsApplication: inštalácia QGIS pre Windows (apps/qgis) alebo Linux (/usr)."""
    root = QGIS
    if os.path.isdir(os.path.join(root, "apps", "qgis")) or os.name == "nt":
        prefix = os.environ.get("MUSES_QGIS_PREFIX") or os.path.join(root, "apps", "qgis")
        return prefix, os.path.join(prefix, "python", "plugins")
    return root, os.path.join(root, "share", "qgis", "python", "plugins")


KU = SITE["ku"]
ROOT = SITE["_work"]
RAW = os.path.join(ROOT, "data", "raw")
RAST = os.path.join(ROOT, "data", "raster")
GPKG = os.path.join(ROOT, "data", cfg("gpkg", SITE["_slug"] + ".gpkg"))
ZBGIS_GPKG = os.path.join(ROOT, "data", "zbgis_wms.gpkg")
OUT = os.path.join(ROOT, "mapy")
TAB = os.path.join(ROOT, "tabulky")
SRC_OBVOD = SITE["_obvod_shp"]
for _d in (RAW, RAST, OUT, TAB, os.path.join(OUT, "nahlad")):
    os.makedirs(_d, exist_ok=True)


# ---------------------------------------------------------------- extents (S-JTSK, EPSG:5514)
def _obvod_extent():
    from osgeo import ogr
    if not os.path.exists(SRC_OBVOD):
        return None          # not built yet (step 'obvod_ku')
    ds = ogr.Open(SRC_OBVOD)
    if ds is None:
        raise SystemExit(cli_text("boundary_unreadable", path=SRC_OBVOD))
    x0, x1, y0, y1 = ds.GetLayer(0).GetExtent()
    ds = None
    return math.floor(x0), math.floor(y0), math.ceil(x1), math.ceil(y1)


def _grow(e, d, step=50):
    return (math.floor((e[0] - d) / step) * step, math.floor((e[1] - d) / step) * step,
            math.ceil((e[2] + d) / step) * step, math.ceil((e[3] + d) / step) * step)


# EXT: obvod; BBOX: raster grid of WMS masks, images and VM 1 (obvod + 400 m); DMR_EXT: DMR 5.0 grid (BBOX + 300 m)
EXT = cfg("rozsah.obvod") or _obvod_extent()
if EXT:
    EXT = tuple(EXT)
    BBOX = tuple(cfg("rozsah.wms") or _grow(EXT, 400))
    DMR_EXT = tuple(cfg("rozsah.dmr") or (BBOX[0] - 300, BBOX[1] - 300, BBOX[2] + 300, BBOX[3] + 300))
else:
    BBOX = DMR_EXT = None


def fnum(x, n=1):
    """number with a decimal comma: fnum(3.14159, 2) -> '3,14'"""
    return ("%.*f" % (n, x)).replace(".", ",")


class _Keep(dict):
    def __missing__(self, k):
        return "{" + k + "}"


def text(key, default=None, **v):
    """Text from sites/*.yaml (texty.<key>), {placeholders} filled with v; default when the site has none.
    Lists are returned as lists of lines (notes on map sheets)."""
    t = cfg("texty." + key)
    if t is None:
        return default
    fill = lambda s: str(s).format_map(_Keep(v))
    return [fill(s) for s in t] if isinstance(t, list) else fill(t)


# ---------------------------------------------------------------- shared design inputs
def bpv_offset_with_source():
    """Return the height offset and its source. Legacy OSM files contain only two numbers."""
    v = cfg("bpv_offset")
    if v is not None:
        return float(v), "manual"
    p = os.path.join(ROOT, "data", "bpv_offset.txt")
    if os.path.exists(p):
        with open(p, encoding="ascii") as file:
            parts = file.read().split()
        return float(parts[0]), parts[2] if len(parts) > 2 else "OSM"
    raise SystemExit(cli_text("bpv_missing"))


def bpv_offset():
    return bpv_offset_with_source()[0]


# Predvolené jednotky PPV pre karpatskú pahorkatinu; upravujú sa položkou ppv v sites/*.yaml.
PPV_DEFAULT = [
    {"kod": "Al", "nazov": "Jelšové lesy na nivách podhorských a horských vodných tokov", "farba": "#5b9bd5", "pravidlo": "niva",
     "ig_rajony": ["Fh", "P"], "dreviny": "jelša lepkavá a sivá, vŕba krehká, jaseň štíhly"},
    {"kod": "Fc", "nazov": "Bukové lesy na vápencových a dolomitových podložiach", "farba": "#c9a0dc", "pravidlo": "ig_rajony",
     "ig_rajony": ["Sw"], "dreviny": "buk lesný, javor horský, jaseň, mukyňa, drieň; na okrajoch dub zimný"},
    {"kod": "Fs", "nazov": "Podhorské bukové lesy", "farba": "#3f8f5a", "pravidlo": "nad", "vyska": 550,
     "dreviny": "buk lesný, dub zimný, hrab, javor horský"},
    {"kod": "C", "nazov": "Karpatské dubovo-hrabové lesy", "farba": "#b9c95a", "pravidlo": "ostatne",
     "dreviny": "dub zimný, hrab obyčajný, lipa malolistá, javor poľný, čerešňa vtáčia; kry lieska, svíb, hloh"},
]

# PPV presets for different terrain types (selected by elevation and slope if ppv not explicitly set)
PPV_LOWLAND = [
    {"kod": "Al", "nazov": "Jelšové lesy na nivách podhorských a horských vodných tokov", "farba": "#5b9bd5", "pravidlo": "niva",
     "ig_rajony": ["Fh", "P"], "dreviny": "jelša lepkavá a sivá, vŕba krehká, jaseň štíhly"},
    {"kod": "C", "nazov": "Dubovo-habríkové lesy nížin", "farba": "#c9d957", "pravidlo": "ostatne",
     "dreviny": "dub letný, dub zimný, habrik, lipa, hrab"},
]

PPV_HIGHLAND = [
    {"kod": "Al", "nazov": "Jelšové lesy na nivách podhorských a horských vodných tokov", "farba": "#5b9bd5", "pravidlo": "niva",
     "ig_rajony": ["Fh", "P"], "dreviny": "jelša lepkavá a sivá, vŕba krehká, jaseň štíhly"},
    {"kod": "Fs", "nazov": "Podhorské bukové lesy", "farba": "#3f8f5a", "pravidlo": "nad", "vyska": 500,
     "dreviny": "buk lesný, dub zimný, hrab, javor horský, smrek"},
    {"kod": "Fms", "nazov": "Horské ihličnaté lesy", "farba": "#1f5a3f", "pravidlo": "nad", "vyska": 800,
     "dreviny": "smrek obyčajný, pichľavá jedľa, borovica horská, javor horský, vrba alpínska"},
]

PPV_MOUNTAIN = [
    {"kod": "Al", "nazov": "Jelšové lesy na nivách podhorských a horských vodných tokov", "farba": "#5b9bd5", "pravidlo": "niva",
     "ig_rajony": ["Fh", "P"], "dreviny": "jelša lepkavá a sivá, vŕba krehká, jaseň štíhly"},
    {"kod": "Fms", "nazov": "Horské ihličnaté lesy", "farba": "#1f5a3f", "pravidlo": "nad", "vyska": 600,
     "dreviny": "smrek obyčajný, pichľavá jedľa, borovica horská, javor horský"},
    {"kod": "Fs", "nazov": "Horská trávna zväčša otvorená spoločenstva (trávna tundra, kroviny)", "farba": "#d4d490", "pravidlo": "nad", "vyska": 1400,
     "dreviny": "bez stromov alebo karpatský rododendrón, baza"},
]


def _height_preset(median_bpv):
    """The first matching rule wins. More specific altitude bands go first."""
    if median_bpv < 300:
        return PPV_LOWLAND
    if median_bpv > 1000:
        rules = PPV_MOUNTAIN
    elif median_bpv > 500:
        rules = PPV_HIGHLAND
    else:
        return PPV_DEFAULT
    upper = sorted(rules[1:], key=lambda rule: rule["vyska"], reverse=True)
    return [rules[0], *upper, PPV_DEFAULT[-1]]


def median_height_bpv():
    """Mask the actual 10 m terrain grid by all project polygons, including holes."""
    from osgeo import gdal, ogr
    grid = gdal.Open(os.path.join(RAST, "dmr_10m.tif"))
    src = ogr.Open(GPKG)
    if grid is None or src is None or src.GetLayerByName("obvod") is None:
        raise RuntimeError("PPV requires the project boundary and dmr_10m.tif")
    mask = gdal.GetDriverByName("MEM").Create(
        "", grid.RasterXSize, grid.RasterYSize, 1, gdal.GDT_Byte
    )
    mask.SetGeoTransform(grid.GetGeoTransform())
    mask.SetProjection(grid.GetProjection())
    if gdal.RasterizeLayer(mask, [1], src.GetLayerByName("obvod"), burn_values=[1]) != 0:
        raise RuntimeError("PPV: cannot rasterize project boundary")
    band = grid.GetRasterBand(1)
    heights = band.ReadAsArray()
    valid = (mask.ReadAsArray() == 1) & np.isfinite(heights) & (heights > -9000)
    nodata = band.GetNoDataValue()
    if nodata is not None:
        valid &= heights != nodata
    if not valid.any():
        raise RuntimeError("PPV: no valid height samples inside the boundary")
    return float(np.median(heights[valid])) - bpv_offset()


def ppv_rules():
    custom = cfg("ppv")
    if custom:
        return [dict(rule) for rule in custom]
    median = median_height_bpv()
    rules = _height_preset(median)
    print("PPV median (m Bpv)", round(median, 2), "rules", [r["kod"] for r in rules])
    return [dict(rule) for rule in rules]
