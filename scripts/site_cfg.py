# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Nastavenia katastrálneho územia (sites/<nazov>.yaml) a cesty k pracovnému priečinku.
# Modul nepotrebuje QGIS – používajú ho aj sťahovacie skripty a skripty len s GDAL/numpy.
import os, sys, math
import yaml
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
    cfg = yaml.safe_load(open(path, encoding="utf8")) or {}
    base = os.path.dirname(path)
    rel = lambda p: p if os.path.isabs(p) else os.path.normpath(os.path.join(base, p))
    cfg["_path"] = path
    cfg["_slug"] = os.path.splitext(os.path.basename(path))[0]
    cfg["_work"] = rel(cfg.get("pracovny_priecinok", os.path.join("..", "work", cfg["_slug"])))
    # no shp from the assignment: the obvod is built from the k. ú. boundary minus the built-up area (step 'obvod_ku')
    cfg["_obvod_shp"] = rel(cfg["obvod_shp"]) if cfg.get("obvod_shp") else os.path.join(cfg["_work"], "data", "obvod_z_ku.gpkg")
    return cfg


SITE = _load()


def cfg(key, default=None):
    """Hodnota SITE podľa bodkovanej cesty, napr. cfg('vzfu.ttp_podiel_svahy_12', 0.5)."""
    v = SITE
    for k in key.split("."):
        if not isinstance(v, dict) or k not in v:
            return default
        v = v[k]
    return v


def qgis_paths():
    """(prefix, plugins) pre QgsApplication: inštalácia QGIS pre Windows (apps/qgis) alebo Linux (/usr)."""
    root = os.environ.get("QGIS_ROOT") or cfg("qgis") or (r"C:\Program Files\QGIS 4.2.3" if os.name == "nt" else "/usr")
    if os.path.isdir(os.path.join(root, "apps", "qgis")) or os.name == "nt":
        prefix = os.path.join(root, "apps", "qgis")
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
def bpv_offset():
    """ellipsoidal (ETRS89) DMR heights -> Bpv: sites/*.yaml 'bpv_offset', otherwise estimated by step 'bpv' from OSM peaks"""
    v = cfg("bpv_offset")
    if v is not None:
        return float(v)
    p = os.path.join(ROOT, "data", "bpv_offset.txt")
    if os.path.exists(p):
        return float(open(p).read().split()[0])
    raise SystemExit(cli_text("bpv_missing"))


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


def ppv_rules():
    return [dict(r) for r in (cfg("ppv") or PPV_DEFAULT)]
