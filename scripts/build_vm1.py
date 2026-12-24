# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# VM1 – current land use (SKŠ) built from ZBGIS WMS masks + LPIS + OSM, raster 1 m -> polygons
import os, sys, csv
import numpy as np
from scipy import ndimage as ndi
from osgeo import gdal, ogr, osr
gdal.UseExceptions()
sys.path.insert(0, os.path.dirname(__file__))
from site_cfg import ROOT, RAW, RAST, GPKG, TAB, BBOX, cfg, WITHOUT_VUPOP
from vm1_grid import clean, counts
WMSD = os.path.join(RAW, "wms")
X0, Y0, X1, Y1 = BBOX
W, H = int(X1 - X0), int(Y1 - Y0)
GT = (X0, 1.0, 0, Y1, 0, -1.0)
srs = osr.SpatialReference(); srs.ImportFromEPSG(5514)

def m(name):
    p = os.path.join(WMSD, name + ".tif")
    if not os.path.exists(p):
        raise FileNotFoundError(f"Missing WMS mask {name}: rerun fetch_wms.py")
    a = gdal.Open(p).ReadAsArray().astype(bool)
    if a.shape != (H, W):
        raise ValueError(f"{name}: wrong mask size {a.shape}")
    return a

def rast(layer, where=None, burn_all=False):
    ds = gdal.GetDriverByName("MEM").Create("", W, H, 1, gdal.GDT_Byte)
    ds.SetGeoTransform(GT); ds.SetProjection(srs.ExportToWkt())
    src = ogr.Open(GPKG); l = src.GetLayerByName(layer)
    if l is None:
        raise RuntimeError("Missing VM1 input: " + layer)
    if where and l.SetAttributeFilter(where) != 0:
        raise ValueError(f"{layer}: invalid filter {where}")
    if gdal.RasterizeLayer(ds, [1], l, burn_values=[1], options=["ALL_TOUCHED=TRUE"] if burn_all else []) != 0:
        raise RuntimeError(f"Cannot rasterize {layer}")
    return ds.ReadAsArray().astype(bool)

def close(a, r):
    st = ndi.generate_binary_structure(2, 1)
    return ndi.binary_closing(a, st, iterations=r)

def dil(a, r):
    return ndi.binary_dilation(a, ndi.generate_binary_structure(2, 1), iterations=r)

obvod = rast("obvod")
if not obvod.any():
    raise RuntimeError("Empty project mask")
CLASSES = [  # code, name (legend VM1), color
    (1, "Orná pôda", "#f7e59a"),
    (2, "Trvalé trávne porasty (extenzívne využívané lúky)", "#b5d98a"),
    (3, "Sady a záhrady", "#e7a6c6"),
    (4, "Sídelná a úžitková zeleň", "#9fd4a6"),
    (5, "Lesné pozemky", "#2f8a3a"),
    (6, "NDV plošná (krovinaté a stromové porasty)", "#6bb04f"),
    (7, "NDV líniová (stromoradia, živé ploty, vetrolamy)", "#1e6b2a"),
    (8, "Mokrade, močiare", "#8fc9c4"),
    (9, "Vodné plochy", "#5aa4e6"),
    (10, "Vodné toky a kanály", "#1f63c6"),
    (11, "Zastavané územie, budovy", "#c96b5a"),
    (12, "Hospodársky dvor, priemyselný areál", "#9c6bb0"),
    (13, "Skládka, devastovaná plocha", "#7a5a3a"),
    (14, "Cintorín", "#6f7f6f"),
    (15, "Cesty I. – III. triedy", "#d0302a"),
    (16, "Miestne komunikácie", "#8a8a8a"),
    (17, "Poľné cesty", "#c4a07a"),
    (18, "Ostatné plochy", "#e6e6e6"),
]
_names = {int(k): v for k, v in ((cfg("vm1.nazvy") or {}).items())}      # e.g. 3: "Sady, vinice a záhrady"
CLASSES = [(c, _names.get(c, n), col) for c, n, col in CLASSES]

lu = np.zeros((H, W), np.uint8)
def put(mask, code):
    lu[mask] = code

def agriculture(mask, where):
    observed = m(mask)
    if not WITHOUT_VUPOP:
        observed |= rast("lpis", where)
    return observed


put(agriculture("orna", "KULTURA_SK = 'OP'"), 1)
put(clean(agriculture("luka", "KULTURA_SK = 'TTP'"), 200), 2)
put(clean(agriculture("sad_zahrada", "KULTURA_SK IN ('SAD','VIN','TP','OS','VO','VI')"), 200), 3)
put(clean(m("uzitkova_zelen"), 200), 4)
put(clean(close(m("travnaty_krovinaty"), 2), 150), 6)
put(clean(m("les"), 300), 5)
put(clean(close(m("mociar"), 4), 300), 8)
put(m("vodna_plocha") | m("plocha_toku"), 9)
tree = dil(close(m("stromoradie"), 3), 3)
put(clean(tree, 60), 7)
del tree
put(dil(m("strom"), 2), 7)
water = dil(close(m("vodny_tok"), 3), 2) | dil(rast("osm_water_l", "type IN ('ditch','drain','canal','stream')", True), 2)
put(clean(water, 40), 10)
del water
put(rast("osm_landuse", "type IN ('residential','retail','commercial')"), 11)
put(dil(m("budova"), 1), 11)
put(rast("osm_landuse", "type IN ('farmyard','industrial','farm')") | m("skladisko") | m("silo"), 12)
put(rast("osm_landuse", "type IN ('landfill','brownfield','quarry')") | clean(close(m("skladka_mat"), 3), 100), 13)
put(rast("osm_landuse", "type IN ('cemetery')"), 14)
put(dil(close(m("polna_cesta"), 4), 1), 17)
put(m("ulica"), 16)
put(dil(m("cesta123"), 1), 15)
lu[(lu == 0) & obvod] = 18
lu[~obvod] = 0
area_cells = int(obvod.sum())
tot = area_cells / 1e4
cells = counts(lu, len(CLASSES) + 1)
if cells[1:].sum() != area_cells:
    raise RuntimeError("VM1 cells do not cover the project")
del obvod
out = os.path.join(RAST, "vm1_landuse.tif")
ds = gdal.GetDriverByName("GTiff").Create(out, W, H, 1, gdal.GDT_Byte, ["COMPRESS=DEFLATE"])
ds.SetGeoTransform(GT); ds.SetProjection(srs.ExportToWkt()); b = ds.GetRasterBand(1)
ct = gdal.ColorTable()
for c, n, col in CLASSES:
    ct.SetColorEntry(c, tuple(int(col[i:i + 2], 16) for i in (1, 3, 5)) + (255,))
b.SetColorTable(ct); b.SetNoDataValue(0); b.WriteArray(lu); ds.FlushCache()
lu = None
if not np.array_equal(counts(b.ReadAsArray(), len(cells)), cells):
    raise RuntimeError("VM1 class counts changed while saving the raster")

# polygonize
drv = ogr.GetDriverByName("GPKG"); g = drv.Open(GPKG, 1)
if g.GetLayerByName("vm1_raw"): g.DeleteLayer("vm1_raw")
lyr = g.CreateLayer("vm1_raw", srs, ogr.wkbPolygon); lyr.CreateField(ogr.FieldDefn("kod", ogr.OFTInteger))
if gdal.Polygonize(b, b, lyr, 0, []) != 0 or lyr.GetFeatureCount() == 0:
    raise RuntimeError("Failed to polygonize VM 1")
g = None; ds = None
# area table
rows = []
for c, n, col in CLASSES:
    a = int(cells[c]) / 1e4
    rows.append((c, n, round(a, 2), round(100 * a / tot, 2)))
with open(os.path.join(TAB, "VM1_bilancia_sucasne_vyuzitie.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f, delimiter=";"); w.writerow(["kód", "kategória SKŠ", "výmera (ha)", "podiel (%)"])
    for r in rows: w.writerow(r)
    w.writerow(["", "Spolu obvod PPÚ", round(tot, 2), 100])
for r in rows: print(r)
print("total", tot)
csvp = os.path.join(ROOT, "data", "vm1_classes.csv")
with open(csvp, "w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows(x for x in CLASSES if cells[x[0]])
