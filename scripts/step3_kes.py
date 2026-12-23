# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# KES podľa Reháčkovej a Pauditšovej (2007): súčasný stav z VM 1, návrh z vrstiev MÚSES, raster 2 m.
import csv, json, collections
import numpy as np
from osgeo import gdal, ogr, osr
from common import *
import windbreaks
from site_cfg import ppv_rules

R = 2.0
obv = next(gpkg_layer("obvod").getFeatures()).geometry()
bb = obv.boundingBox()
X0, Y1 = bb.xMinimum() - 50, bb.yMaximum() + 50
W = int((bb.width() + 100) / R) + 1; H = int((bb.height() + 100) / R) + 1
srs = osr.SpatialReference(); srs.ImportFromEPSG(5514)
A = R * R / 1e4

def rast_geoms(items, dtype=gdal.GDT_Int16):
    """items: [(QgsGeometry, value)] -> array"""
    ds = gdal.GetDriverByName("MEM").Create("", W, H, 1, dtype); ds.SetGeoTransform((X0, R, 0, Y1, 0, -R)); ds.SetProjection(srs.ExportToWkt())
    src = ogr.GetDriverByName("Memory").CreateDataSource("m"); l = src.CreateLayer("l", srs, ogr.wkbMultiPolygon)
    l.CreateField(ogr.FieldDefn("v", ogr.OFTInteger))
    for g, v in items:
        f = ogr.Feature(l.GetLayerDefn()); f.SetGeometry(ogr.CreateGeometryFromWkt(g.asWkt())); f.SetField("v", int(v)); l.CreateFeature(f)
    gdal.RasterizeLayer(ds, [1], l, options=["ATTRIBUTE=v"])
    return ds.ReadAsArray()

# Predvolené stupne ekologickej stability S (tab. 4); úpravy v sites/*.yaml, kes.stupne: {kód VM 1: S}.
S = {1: 1,    # orná pôda – polia intenzívne (1; 2)
     2: 3,    # TTP – extenzívne lúky a pasienky (3)
     3: 2,    # sady, záhrady (1; 2) – staré extenzívne sady
     4: 2,    # sídelná a úžitková zeleň
     5: 4,    # lesy – listnaté porasty pôvodných drevín (dub, hrab, buk)
     6: 3,    # NDV plošná (2; 3)
     7: 2,    # NDV líniová (2; 3)
     8: 4,    # mokrade (3 – 5)
     9: 3,    # vodné plochy (2 – 5)
     10: 3,   # toky – podhorské potoky s brehovými porastmi, len čiastočne regulované (2; 3)
     11: 0, 12: 0, 13: 0, 15: 0, 16: 0,
     14: 1, 17: 1, 18: 1}
S.update({int(k): int(v) for k, v in (cfg("kes.stupne") or {}).items()})
OB = rast_geoms([(obv, 1)]) > 0
VM = rast_geoms([(f.geometry(), f["kod"]) for f in gpkg_layer("vm1").getFeatures()])
VM[OB & (VM == 0)] = 18
Scur = np.vectorize(lambda k: S.get(int(k), 1))(VM).astype(float)
# conifer-dominated / mixed stands detected on the orthophoto (step5_ihlic.py) -> S = 3 instead of 4 (nepôvodné ihličnany, overiť v LHP)
# unless conifers are native to this location according to PPV rules
if os.path.exists(os.path.join(RAST, "ihlic_mask.tif")) and cfg("kes.ihlicnany", True):
    _w = gdal.Warp("", os.path.join(RAST, "ihlic_mask.tif"), format="MEM", outputBounds=(X0, Y1 - H * R, X0 + W * R, Y1), xRes=R, yRes=R, resampleAlg="near")
    IH = (_w.ReadAsArray() == 1) & (VM == 5)
    # check if conifers are native in PPV: if so, do not penalize to S=3
    ppv_native_conif = False
    for rule in ppv_rules():
        drv = rule.get("dreviny", "")
        if any(c in drv.lower() for c in ["smrek", "jedľa", "borovica", "ihličnan"]):
            ppv_native_conif = True
            break
    if ppv_native_conif:
        print("Conifers detected as native in PPV – not penalizing to S=3")
        IH = np.zeros(VM.shape, bool)
else:
    IH = np.zeros(VM.shape, bool)
Scur[IH] = 3
ih_ha = float((IH & OB).sum() * A)
p = OB.sum() * A
kc = (Scur * OB).sum() * A / p
cur = {k: float(((VM == k) & OB).sum() * A) for k in S}
cur[5] -= ih_ha

# proposal: priority low -> high (high overwrites)
built = np.isin(VM, [11, 12, 15, 16])
layers = []
for f in gpkg_layer("interakcne").getFeatures():
    if f["stav"] == "navrhovaný": layers.append((5, 3, f.geometry(), False, "IP pás"))
    elif f["stav"] == "navrhovaná aleja": layers.append((5, 2, f.geometry(), False, "IP aleja"))
    elif f["stav"] == windbreaks.STATUS: layers.append((5, S[7], f.geometry(), False, "vetrolam"))
for f in gpkg_layer("opatrenia").getFeatures():
    if f["kod"] == "OP 5": continue          # whole block – only its strips (IP) count
    s = {"OP 1": 3, "OP 2": 2, "OP 3": 2, "OP 4": 3, "OP 6": 3}[f["kod"]]
    layers.append((4, s, f.geometry(), f["kod"] == "OP 4", f["kod"]))
for f in gpkg_layer("biokoridory").getFeatures():
    layers.append((2, 3, f.geometry(), True, f["kod"]))
for f in gpkg_layer("biocentra").getFeatures():
    layers.append((1, 3, f.geometry(), True, "MBc"))
layers.sort(key=lambda l: -l[0])
Snew = Scur.copy(); tag = np.zeros(VM.shape, "U10")
for pr, s, g, exist, nm in layers:
    m = (rast_geoms([(g, 1)]) > 0) & OB & ~built
    if nm == "vetrolam": m &= VM == 1
    if exist: m &= np.isin(VM, [1, 17, 18])     # in existing elements / OP 4 only arable and other land change
    Snew[m] = np.maximum(Scur[m], s); tag[m] = nm
kn = (Snew * OB).sum() * A / p
chg = {}
for nm in sorted(set(tag.flatten())):
    if nm:
        mm = (tag == nm) & OB
        chg[nm] = dict(arable_ha=float((mm & (VM == 1)).sum() * A), dS=float(((Snew - Scur) * mm).sum() * A))
def scale(k):
    return ("veľmi nízka" if k < 1.5 else "nízka" if k < 2.5 else "stredná" if k < 3.5 else "vysoká" if k < 4.5 else "veľmi vysoká")
NAMES = {int(r[0]): r[1] for r in csv.reader(open(os.path.join(ROOT, "data", "vm1_classes.csv"), encoding="utf8"))}; NAMES.setdefault(14, "Cintorín")
with open(os.path.join(ROOT, "tabulky", "KES.csv"), "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh, delimiter=";")
    w.writerow(["kód VM 1", "kategória SKŠ", "výmera (ha)", "stupeň ES (S)", "S × p"])
    for k in sorted(S):
        if cur[k] > 0.005:
            # TODO (FIX-3.8): generate forest type description from PPV instead of hardcoded text
            nm = NAMES.get(k, "") + (" – listnaté a zmiešané s prevahou listnáčov" if k == 5 else "")
            w.writerow([k, nm, round(cur[k], 2), S[k], round(S[k] * cur[k], 2)])
        if k == 5 and ih_ha > 0: w.writerow(["5i", "Lesné pozemky – porasty s prevahou ihličnanov (ortofoto, overiť v LHP)", round(ih_ha, 2), 3, round(3 * ih_ha, 2)])
    w.writerow(["", "Spolu", round(p, 2), "", round(kc * p, 2)])
    w.writerow([]); w.writerow(["stav", "KES", "hodnotenie (tab. 5 metodiky)", "poznámka"])
    w.writerow(["súčasný", round(kc, 2), scale(kc), "VM 1, stupne S podľa Reháčková & Pauditšová (2007)"])
    w.writerow(["navrhovaný", round(kn, 2), scale(kn), "po realizácii MÚSES; OP 5 (celý blok) sa nezapočítava, len pásy IP"])
    if cfg("kes.ruses"):
        w.writerow(["KES obce v %s" % cfg("ruses.skratka", "RÚSES"), cfg("kes.ruses.hodnota"), "", cfg("kes.ruses.poznamka", "iná metodika – len pre porovnanie")])
json.dump(dict(p=p, kc=kc, kn=kn, cur=cur, chg=chg, S=S), open(os.path.join(ROOT, "tabulky", "kes.json"), "w"), indent=1)
print("p", round(p, 2), "KES now", round(kc, 3), scale(kc), "-> new", round(kn, 3), scale(kn))
for k, v in chg.items(): print(" ", k, {a: round(b, 2) for a, b in v.items()})
print("conifer ha", round(ih_ha, 2)); print("check sum S*p manual:", round((sum(S[k] * cur[k] for k in S) + 3 * ih_ha) / (sum(cur.values()) + ih_ha), 3))
