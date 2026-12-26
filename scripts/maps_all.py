# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# All 13 maps of MÚSES (B_UM-1 – B_UM-7, VM 1 – VM 3).
# Notes and legend labels: generated from the data; a site may replace them in sites/*.yaml
#   texty.poznamky.<sheet>: [lines with {placeholders}], texty.zdroje.<sheet>: "...", texty.legenda.<key>: "..."
import os
import sys, csv, json
from contextlib import nullcontext
from layout import *
import history_map
import windbreaks
from common import GPKG, processing
from build_helpers import clipped_polygons
from site_cfg import WITHOUT_VUPOP
from functools import lru_cache
from raster_io import clip_to_boundary, portable_history_vrt
from cadastral import overview_source
from slovakia_overview import CREDIT as INSET_CREDIT, slovakia_inset
from qgis.PyQt.QtGui import QColor

SRC_BASE = (("hranica obvodu PPÚ zo zadania" if cfg("obvod_shp") else "odvodený obvod z hranice k. ú.")
            + ", ZBGIS © ÚGKK SR, OpenStreetMap")
RUSES = cfg("ruses.skratka", "RÚSES")
RUSES_N = cfg("ruses.nazov", "")
NREF = cfg("navrhovana_cesta.ref", "")
NOTE = lambda key, default, **v: text("poznamky." + key, default, **v)
def SRC(key, default, **v):
    if WITHOUT_VUPOP:
        return "Pracovná verzia bez VÚPOP. " + default
    return text("zdroje." + key, default, **v)
LEG = lambda key, default, **v: text("legenda." + key, default, **v)

def clip(name, alias=None, subset=None):
    src = vlayer(name, subset=subset)
    r = processing.run("native:clip", {"INPUT": src, "OVERLAY": vlayer("obvod"), "OUTPUT": "memory:"})["OUTPUT"]
    r.setName(alias or name); return r

@lru_cache(maxsize=8)
def rclip(path, name):
    out = os.path.join(RAST, name + "_clip.tif")
    clip_to_boundary(path, out, GPKG)
    return out

def add_obvod(s):
    for l in obvod_layers(): s.add(l)

def add_if(s, layer, legend=True):
    """add a layer only when it has features (empty layers would still show in the legend)"""
    if layer is not None and layer.isValid() and layer.featureCount() > 0: s.add(layer, legend)

def water(s, legend=True, alpha=255):
    w = vlayer("vm1_raw", "Vodný tok, kanál, vodná plocha", "kod IN (9,10)")
    single(w, fill_sym("#2b7bd6", "#2b7bd6", 0.05, alpha)); s.add(w, legend)
    n = vlayer("osm_water_l", "x", "name <> ''"); single(n, line_sym("#2b7bd6", 0.0, alpha=0))
    label(n, "name", 7, "#1f4fa0", True, italic=True); n.labeling().settings().placement = Qgis.LabelPlacement.Curved
    s.add(n, False)

def roads(s, legend=True):
    c = vlayer("vm1_raw", "Cesta II. a III. triedy", "kod = 15"); single(c, fill_sym("#555555", "#555555", 0.1)); s.add(c, legend)

def pal_raster(path, name, classes):
    r = QgsRasterLayer(path, name)
    cl = [QgsPalettedRasterRenderer.Class(v, QColor(c), l) for v, l, c in classes]
    r.setRenderer(QgsPalettedRasterRenderer(r.dataProvider(), 1, cl)); return r

def class_raster(path, name, breaks, opacity=1.0):
    """breaks: [(upper, color, label)]  -> discrete pseudocolor"""
    r = QgsRasterLayer(path, name)
    sh = QgsColorRampShader(); sh.setColorRampType(QgsColorRampShader.Discrete)
    sh.setColorRampItemList([QgsColorRampShader.ColorRampItem(u, QColor(c), l) for u, c, l in breaks])
    rs = QgsRasterShader(); rs.setRasterShaderFunction(sh)
    ren = QgsSingleBandPseudoColorRenderer(r.dataProvider(), 1, rs); ren.setOpacity(opacity)
    r.setRenderer(ren); return r

def hillshade(s, opacity=0.35):
    h = QgsRasterLayer(rclip(os.path.join(RAST, "hillshade.tif"), "hillshade"), "Tieňovaný reliéf (DMR 5.0)")
    h.renderer().setOpacity(opacity) if h.renderer() else None
    s.add(h, False)

import numpy as np
from osgeo import gdal

def rstats(path, breaks):
    """area (ha) of raster classes inside obvod; breaks = upper bounds"""
    a = gdal.Open(path).ReadAsArray().astype(float); gt = gdal.Open(path).GetGeoTransform()
    v = a[(a > -9000) & np.isfinite(a)]; px = abs(gt[1] * gt[5]) / 1e4
    out, lo = [], -1e9
    for b in breaks:
        out.append(((v > lo) & (v <= b)).sum() * px); lo = b
    return v, out

def ha(x): return ("%.1f" % x).replace(".", ",")
def pct(x): return "%.0f" % x

def OBV(): return next(vlayer("obvod").getFeatures()).geometry()

def area_by(layer, field, geom=None):
    a = {}
    for f in layer.getFeatures():
        g = f.geometry() if geom is None else f.geometry().intersection(geom)
        a[f[field]] = a.get(f[field], 0) + g.area() / 1e4
    return a

def listing(items, n=3):
    items = [i for i in items if i]
    return ", ".join(items[:n]) if items else "–"

def vm1_areas():
    a = {}
    for f in vlayer("vm1").getFeatures(): a[f["kod"]] = a.get(f["kod"], 0) + f.geometry().area() / 1e4
    return a

def named_streams():
    o = OBV(); L = {}
    for f in vlayer("osm_water_l", "x", "name <> ''").getFeatures():
        if f.geometry().intersects(o): L[f["name"]] = L.get(f["name"], 0) + f.geometry().intersection(o).length()
    return [k for k, v in sorted(L.items(), key=lambda x: -x[1]) if v > 200]

def protected_text():
    ch = sorted(vlayer("chranene").getFeatures(), key=lambda f: f["vzdialenost_m"])
    inside = [f["nazov"] for f in ch if f["v_obvode"]]
    if inside:
        return "V obvode: %s (podľa OSM, overiť v ŠOP SR)." % listing(inside, 4)
    if ch:
        return "Chránené územia v obvode nie sú; najbližšie %s (%s km, overiť v ŠOP SR)." % (ch[0]["nazov"], ha(ch[0]["vzdialenost_m"] / 1000))
    return "Chránené územia v okolí obvodu neboli nájdené (OSM) – overiť v ŠOP SR."

def ruses_text():
    pr = cfg("ruses.prvky")
    return "Prvky %s v k. ú.: %s." % (RUSES, ", ".join(pr)) if pr else "Prvky RÚSES doplniť z %s." % (RUSES_N or "RÚSES okresu " + KU["okres"])

# ------------------------------------------------------------------ B_UM-1
def bum1():
    ext = vlayer("obvod").extent(); ext.grow(6500)
    s = Sheet("B_UM-1", "Mapa širších vzťahov", scale=75000, extent=ext)
    add_obvod(s)
    pl = vlayer("osm_places", "Sídla", "type IN ('village','town','city')")
    single(pl, marker_sym("#000000", 1.6)); label(pl, "name", 8, "#000000", True, bold=True); s.add(pl, False)
    ku = vlayer("katastre", "Hranice katastrálnych území")
    single(ku, QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#555555", "outline_width": "0.3", "outline_style": "dash"}))
    label(ku, "nazov", 7, "#444444", True, italic=True); s.add(ku)
    tr = vlayer("katastre", "Katastrálne územie " + KU["nazov"], "kod = '%s'" % str(KU_KOD).replace("'", "''"))
    single(tr, fill_sym("#ffe9a8", "#b8860b", 0.6, 160)); s.add(tr)
    rd = vlayer("osm_roads", "Cesty I. a II. triedy, diaľnica", "type IN ('primary','secondary','trunk','motorway')"); single(rd, line_sym("#d0302a", 0.7)); s.add(rd)
    rd3 = vlayer("osm_roads", "Cesty III. triedy", "type IN ('tertiary')"); single(rd3, line_sym("#e08a2a", 0.45)); s.add(rd3)
    if NREF:
        r6 = vlayer("osm_roads", "Navrhovaná %s" % cfg("navrhovana_cesta.nazov", NREF), "type = 'proposed' AND ref LIKE '%s%%'" % NREF)
        single(r6, line_sym("#d0302a", 0.6, "dash")); add_if(s, r6)
    rl = vlayer("osm_rail", "Železnica", "type = 'rail'"); single(rl, line_sym("#000000", 0.5, "dash")); s.add(rl)
    big = cfg("mapy.toky_sirsie_vztahy") or named_streams()[:2]
    wl = vlayer("osm_water_l", "Vodné toky", "type IN ('river','canal')" + (" OR name IN (%s)" % ",".join("'%s'" % n.replace("'", "''") for n in big) if big else ""))
    single(wl, line_sym("#2b7bd6", 0.7))
    label(wl, "name", 7, "#1f4fa0", True, italic=True); s.add(wl)
    wa = vlayer("osm_water_a", "Vodné plochy"); single(wa, fill_sym("#9cc7ef", "#2b7bd6", 0.1)); s.add(wa)
    ps = vlayer("chranene", "Chránené územia a územia NATURA 2000 (podľa OSM, overiť v ŠOP SR)")
    single(ps, fill_sym("#2e8b57", "#1b5e3a", 0.4, 255, "b_diagonal")); label(ps, "nazov", 6.5, "#1b5e3a", True, italic=True); s.add(ps)
    les = vlayer("osm_landuse", "Lesy", "type IN ('forest','wood')"); single(les, fill_sym("#7fbf7a", "#7fbf7a", 0.05, 200)); s.add(les)
    s.inset = slovakia_inset(ext.center())
    for layer in s.inset["layers"]: QgsProject.instance().addMapLayer(layer, False)
    o = OBV()
    vicinity = o.buffer(50, 2)
    sus = sorted({f["nazov"] for f in ku.getFeatures()
                  if str(f["kod"]) != str(KU_KOD) and f.geometry().intersects(vicinity)})
    s.notes = NOTE("B_UM-1", [
        "K. ú. %s, okres %s, %s kraj. Obvod PPÚ %s ha netto" % (KU["nazov"], KU["okres"], KU["kraj"], ha(o.area() / 1e4)),
        "(bez intravilánu a enkláv). Susedné k. ú.: %s." % listing(sus, 6),
        ruses_text(), protected_text()])
    s.source = SRC("B_UM-1", "%s, OpenStreetMap (chránené územia, cesty)%s." %
                   (overview_source(RAW), ", " + RUSES_N if RUSES_N else ""))
    s.source += " " + INSET_CREDIT
    s.render("B_UM_1_sirsie_vztahy")

# ------------------------------------------------------------------ B_UM-2
GEO_COL = ["#f4e3a1", "#e8c37a", "#c9b38a", "#a8d1e7", "#d9a7c7", "#bfbfbf", "#f2c4a0", "#9fc79a", "#cfe0a0", "#e0a090", "#8fb8c8", "#d8d8f0",
           "#b0a0d0", "#e8e0a0", "#a0c0a0", "#d0b0a0", "#c0d8e8", "#e0c0d8", "#b8b8b8", "#f0d8b0", "#a8c8b8"]
def bum2():
    s = Sheet("B_UM-2", "Geologické pomery")
    add_obvod(s); water(s, False)
    g = clip("geologia50", "Geologické jednotky (GM SR 1 : 50 000)")
    vals = {}
    for f in g.getFeatures():
        p = f["popis"] or "-"
        if p == "-": continue
        vals[p] = vals.get(p, 0) + f.geometry().area()
    cats = []
    for i, (p, a) in enumerate(sorted(vals.items(), key=lambda x: -x[1])):
        idx = next((f["in_tl"] for f in g.getFeatures() if f["popis"] == p), "")
        short = p.split(":")[0] if len(p) > 70 else p
        cats.append((p, "%s – %s (%s ha)" % (idx, short, ha(a / 1e4)), fill_sym(GEO_COL[i % len(GEO_COL)], "#7a7a7a", 0.1)))
    categorized(g, "popis", cats); label(g, "if($area > 150000, in_tl, '')", 6, "#333333")
    s.add(g)
    vek = {}
    for f in g.getFeatures(): vek[f["utv"] or "-"] = vek.get(f["utv"] or "-", 0) + f.geometry().area() / 1e4
    tot = sum(vek.values()) or 1
    top = sorted(vals.items(), key=lambda x: -x[1])[:3]
    zos = sum(f.geometry().area() for f in g.getFeatures() if f["in_tl"] == "z") / 1e4
    s.notes = NOTE("B_UM-2", [
        "Podľa veku prevláda: " + "; ".join("%s %s %%" % (k_, pct(100 * v / tot)) for k_, v in sorted(vek.items(), key=lambda x: -x[1])[:3] if k_ != "-") + ".",
        "Najväčšie jednotky: " + "; ".join(p.split(":")[0][:45] for p, _ in top) + ".",
        ("Zosuvy (z) zaberajú %s ha – nevhodné na rozorávanie a stavby." % ha(zos)) if zos > 0.05 else "Zosuvy (z) v obvode GM SR neuvádza."], zosuvy=ha(zos))
    if g.featureCount() == 0:
        s.notes = ["V obvode sa nenašli geologické jednotky. Pokrytie územia treba overiť v podkladoch ŠGÚDŠ."]
    s.source = SRC("B_UM-2", "ŠGÚDŠ – Geologická mapa SR 1 : 50 000 (ags.geology.sk), hranica obvodu PPÚ.")
    s.render("B_UM_2_geologicke_pomery")

# ------------------------------------------------------------------ B_UM-3a
SLOPE_BR = [(3, "#fff7c4", "0° – 3°"), (7, "#f6d36b", "3° – 7°"), (12, "#f0a040", "7° – 12°"),
            (17, "#e0702a", "12° – 17°"), (25, "#b8321e", "17° – 25°"), (90, "#6e0f0f", "> 25°")]
def bum3a():
    s = Sheet("B_UM-3a", "Sklon reliéfu")
    add_obvod(s); water(s, False); roads(s, False)
    p = rclip(os.path.join(RAST, "sklon_deg.tif"), "sklon")
    v, a = rstats(p, [b[0] for b in SLOPE_BR]); tot = sum(a)
    r = class_raster(p, "Sklon reliéfu (°)", [(u, c, "%s (%s ha, %.0f %%)" % (l, ha(x), 100 * x / tot)) for (u, c, l), x in zip(SLOPE_BR, a)], 0.85)
    s.add(r)
    hillshade(s, 1.0)
    z = gdal.Open(rclip(os.path.join(RAST, "dmr_10m.tif"), "dmr10")).ReadAsArray().astype(float); z = z[z > -9000] - bpv_offset()
    d = dict(zmin="%d" % z.min(), zmax="%d" % z.max(), zmed="%d" % np.median(z), sklon=ha(v.mean()), nad7="%.0f" % (100 * sum(a[2:]) / tot),
             bpv=ha(bpv_offset()))
    typ = "Rovinatý reliéf" if v.mean() < 2 else "Pahorkatinný reliéf" if v.mean() < 7 else "Členitý reliéf vrchoviny"
    s.notes = NOTE("B_UM-3a", [
        "%s: %s – %s m n. m. Bpv (medián %s m)." % (typ, d["zmin"], d["zmax"], d["zmed"]),
        "Priemerný sklon %s°; svahy nad 7° tvoria %s %% obvodu." % (d["sklon"], d["nad7"]),
        "Vodná erózia podľa BPEJ nebola hodnotená." if WITHOUT_VUPOP else
        "Svahy nad 7° na ornej pôde sú ohrozené vodnou eróziou (B_UM-4b)."], **d)
    s.source = SRC("B_UM-3a", "DMR 5.0 © ÚGKK SR (INSPIRE WCS, výšky Bpv = h(ETRS89) − %s m), prevzorkované na 10 m, gdal slope." % d["bpv"], **d)
    s.render("B_UM_3a_sklon_reliefu")

# ------------------------------------------------------------------ B_UM-3b
LS_BR = [(0.5, "#f3f7d2", "< 0,5"), (1.0, "#cfe3a0", "0,5 – 1"), (2.0, "#8cc07a", "1 – 2"), (4.0, "#3f8f5a", "2 – 4"),
         (8.0, "#14514a", "4 – 8"), (1000, "#062a26", "> 8")]
def bum3b():
    s = Sheet("B_UM-3b", "Dĺžka svahu (LS faktor)")
    add_obvod(s); water(s, False)
    p = rclip(os.path.join(RAST, "dlzka_svahu.tif"), "ls")
    v, a = rstats(p, [b[0] for b in LS_BR]); tot = sum(a)
    r = class_raster(p, "Topografický faktor LS (dĺžka a sklon svahu)", [(u, c, "%s (%.0f %%)" % (l, 100 * x / tot)) for (u, c, l), x in zip(LS_BR, a)], 0.9)
    s.add(r)
    hillshade(s, 0.5)
    d = dict(priemer=ha(v.mean()), median=ha(np.median(v)), nad2="%.0f" % (100 * sum(a[3:]) / tot))
    s.notes = NOTE("B_UM-3b", [
        "LS faktor (USLE) z DMR 5.0 (GRASS r.watershed, bunka 10 m, max. dĺžka 2 km).",
        "Priemer %s, medián %s; LS > 2 na %s %% obvodu – dlhé strmé svahy," % (d["priemer"], d["median"], d["nad2"]),
        "kde je orná pôda vysoko ohrozená vodnou eróziou (podklad pre IP a OP 5)."], **d)
    s.source = SRC("B_UM-3b", "DMR 5.0 © ÚGKK SR, výpočet GRASS GIS r.watershed (length_slope).")
    s.render("B_UM_3b_dlzka_svahu")

# ------------------------------------------------------------------ B_UM-4a
HPJ_COL = {"00": "#8a8a8a", "02": "#e9c97a", "12": "#6fb3a6", "64": "#d9b27a", "69": "#ecd29a", "70": "#c89a5a",
           "78": "#b58a5a", "82": "#9a7048", "87": "#c4c4e6", "90": "#b0b0dc", "92": "#8f8fc8", "93": "#d8b0b0"}
_AUTO = ["#e9c97a", "#6fb3a6", "#d9b27a", "#c89a5a", "#b58a5a", "#c4c4e6", "#8f8fc8", "#d8b0b0", "#a8c890", "#e0b0d0", "#b0d0e0", "#f0e0a0"]
def bum4a():
    s = Sheet("B_UM-4a", "BPEJ a hlavné pôdne jednotky")
    add_obvod(s); water(s, False)
    b = clip("bpej", "Hlavné pôdne jednotky (HPJ)")
    present = sorted(set(f["BPEJ"][2:4] for f in b.getFeatures()))
    rows, desc, areah = [], {}, {}
    for f in b.getFeatures():
        h = f["BPEJ"][2:4]; a = f.geometry().area() / 1e4
        rows.append((f["BPEJ"], f["Skupina"], f["Podne_typy"], f["Popis_Zrnitost"], a))
        desc.setdefault(h, set()).add("%s, %s" % (f["Podne_typy"], f["Popis_Zrnitost"])); areah[h] = areah.get(h, 0) + a
    cats = [(h, "HPJ %s – %s (%s ha)" % (h, "; ".join(sorted(desc[h])), ha(areah[h])), fill_sym(HPJ_COL.get(h, _AUTO[i % len(_AUTO)]), "#555555", 0.15))
            for i, h in enumerate(present) if areah[h] >= 0.05]
    categorized(b, "substr(\"BPEJ\",3,2)", cats)  # wraps long HPJ labels for the legend
    label(b, "if($area > 20000, BPEJ, '')", 6, "#000000"); s.add(b)
    agg = {}
    for c, sk, t, z, a in rows:
        agg.setdefault(c, [sk, t, z, 0])[3] += a
    with open(os.path.join(TAB, "BPEJ_vymery.csv"), "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";"); w.writerow(["kód BPEJ", "HPJ", "skupina kvality", "pôdny typ", "zrnitosť", "výmera v obvode (ha)"])
        for c in sorted(agg): w.writerow([c, c[2:4], agg[c][0], agg[c][1], agg[c][2], round(agg[c][3], 2)])
        w.writerow(["Spolu", "", "", "", "", round(sum(v[3] for v in agg.values()), 2)])
    tot = sum(areah.values())
    kl = {}
    for f in b.getFeatures(): kl[(f["BPEJ"][:2], f["Popis_Klima"])] = kl.get((f["BPEJ"][:2], f["Popis_Klima"]), 0) + f.geometry().area()
    k0 = max(kl, key=kl.get) if kl else ("–", "–")
    pt = {}
    for c, sk, t, z, a in rows: pt[t] = pt.get(t, 0) + a
    sk = sorted(set(int(r[1]) for r in rows if r[1] is not None))
    chr_ha = sum(r[4] for r in rows if r[1] is not None and int(r[1]) <= 4)
    s.notes = NOTE("B_UM-4a", [
        "BPEJ len na poľnohospodárskej pôde (%s ha); lesy sú bez BPEJ. Klimatický" % ha(tot),
        "región %s (%s). Prevládajú: %s." % (k0[0], k0[1], listing([k_ for k_, _ in sorted(pt.items(), key=lambda x: -x[1])], 2)),
        "Skupiny kvality %s – %s; chránená pôda 1. – 4. skupiny: %s ha." % (sk[0] if sk else "–", sk[-1] if sk else "–", ha(chr_ha)),
        "Výmery: tabulky/BPEJ_vymery.csv."], bpej_ha=ha(tot))
    s.source = SRC("B_UM-4a", "NPPC–VÚPOP, Bonitované pôdno-ekologické jednotky (portal.vupop.sk), hranica obvodu PPÚ.")
    s.render("B_UM_4a_BPEJ_HPJ")

# ------------------------------------------------------------------ B_UM-4b
WE = [("0", "žiadna až slabá – 0° – 3° (5. číslica 0, 1)", "#eef6e0"), ("1", "stredná – 3° – 7° (2, 3)", "#fde08a"),
      ("2", "silná – 7° – 12° (4, 5)", "#f39a3a"), ("3", "veľmi silná – 12° – 17° (6, 7)", "#d0402a"),
      ("4", "extrémna – 17° – 25° (8, 9) a zrázy > 25° (HPJ 00)", "#7a1010")]
WE_EXPR = ("CASE WHEN substr(\"BPEJ\",3,2) = '00' THEN '4' WHEN substr(\"BPEJ\",5,1) IN ('0','1') THEN '0' "
           "WHEN substr(\"BPEJ\",5,1) IN ('2','3') THEN '1' WHEN substr(\"BPEJ\",5,1) IN ('4','5') THEN '2' "
           "WHEN substr(\"BPEJ\",5,1) IN ('6','7') THEN '3' ELSE '4' END")
def we_class(b):
    if b[2:4] == "00": return "4"
    return {"0": "0", "1": "0", "2": "1", "3": "1", "4": "2", "5": "2", "6": "3", "7": "3"}.get(b[4], "4")
def bum4b():
    s = Sheet("B_UM-4b", "Intenzita vodnej erózie podľa BPEJ")
    add_obvod(s); water(s, False)
    b = clip("bpej", "Ohrozenosť pôdy vodnou eróziou (podľa sklonu – 5. číslica BPEJ)")
    a = {}
    for f in b.getFeatures(): a[we_class(f["BPEJ"])] = a.get(we_class(f["BPEJ"]), 0) + f.geometry().area() / 1e4
    cats = [(k, "%s (%s ha)" % (l, ha(a[k])), fill_sym(c, "#8a8a8a", 0.15)) for k, l, c in WE if a.get(k, 0) > 0.05]
    b.setRenderer(QgsCategorizedSymbolRenderer(WE_EXPR, [QgsRendererCategory(v, sy, l) for v, l, sy in cats]))
    label(b, "if($area > 20000, BPEJ, '')", 6, "#333333"); s.add(b)
    tot = sum(a.values()) or 1
    op5 = [f["vymera_bloku_ha"] for f in vlayer("opatrenia", "x", "kod = 'OP 5'").getFeatures()]
    d = dict(nad7="%.0f" % (100 * sum(a.get(k, 0) for k in "234") / tot), orna7=("%.0f" % op5[0]) if op5 else "0")
    s.notes = NOTE("B_UM-4b", [
        "%s %% poľnohospodárskej pôdy leží na svahoch nad 7° (silná až extrémna" % d["nad7"],
        "ohrozenosť vodnou eróziou). Orná pôda na svahoch nad 7° (cca %s ha) potrebuje" % d["orna7"],
        "protierózne pásy po vrstevnici (IP) a protieróznu organizáciu (OP 5)."], **d)
    s.source = SRC("B_UM-4b", "NPPC–VÚPOP (BPEJ), kategórie sklonu podľa 5. číslice kódu BPEJ (vyhl. 59/2013 Z. z.).")
    s.render("B_UM_4b_vodna_erozia")

# ------------------------------------------------------------------ B_UM-4c
def add_windbreaks(s, labels=False):
    """Report the saved proposal, including when a map is redrawn without redesign."""
    layer = vlayer("interakcne", "Navrhované vetrolamy (IP)", "stav = '%s'" % windbreaks.STATUS)
    if not layer.isValid() or layer.featureCount() == 0:
        return ""
    # A 12 m belt is only 0.24 mm wide at 1:50,000. Keep a contrasting centre
    # visible over both pale cropland and the darkest erosion class.
    symbol = fill_sym("#13e5bc", "#003c45", 0.95)
    inner = fill_sym("#13e5bc", "#13e5bc", 0.4)
    symbol.appendSymbolLayer(inner.symbolLayer(0).clone())
    single(layer, symbol)
    if labels:
        types = {f["typ"] for f in layer.getFeatures() if f["typ"]}
        if len(types) == 1:
            description = types.pop()
            layer.setName("Navrhovaný " + description)
            chart = os.path.join(TAB, "veterna_ruzica.svg")
            if "ERA5" in description and os.path.isfile(chart):
                s.legend_picture = (chart, 800 / 500)
        label(layer, "kod", 7, "#004e55", True, placement=Qgis.LabelPlacement.OutsidePolygons, bold=True)
        settings = layer.labeling().settings()
        settings.dist = 1.5
        settings.priority = 10
        layer.setLabeling(QgsVectorLayerSimpleLabeling(settings))
    s.add(layer)
    length = sum(f["dlzka_m"] for f in layer.getFeatures()) / 1000
    area = sum(f.geometry().area() for f in layer.getFeatures()) / 1e4
    return "Návrh vetrolamov – počet %d, dĺžka %s km, výmera %s ha." % (layer.featureCount(), fnum(length, 2), fnum(area, 2))

def bum4c():
    s = Sheet("B_UM-4c", "Intenzita veternej erózie podľa BPEJ")
    add_obvod(s); water(s, False)
    wind_note = add_windbreaks(s, labels=True)
    v = clip("veterna_erozia", "Ohrozenosť pôdy veternou eróziou")
    colors = {1: "#f6f1c7", 2: "#f5a54a", 3: "#ed6146", 4: "#a21546"}
    categorized(v, "Erozia", [(k, name, fill_sym(colors[k], "#9a9a9a", 0.1)) for k, name in windbreaks.EROSION.items()])
    label(v, "if($area > 30000, BPEJ, '')", 5.5, "#333333"); s.add(v)
    a = sum(f.geometry().area() for f in v.getFeatures()) / 1e4
    ac = area_by(v, "Erozia")
    ohr = sum(ac.get(k, 0) for k in (2, 3, 4))
    s.notes = NOTE("B_UM-4c", [
        "Hodnotená pôda v obvode %s ha, z toho v triedach 2 až 4 spolu %s ha." % (ha(a), ha(ohr)),
        "Stredná erózia %s ha, silná %s ha, extrémna %s ha." % tuple(ha(ac.get(k, 0)) for k in (2, 3, 4)),
        wind_note or "V návrhu nie sú vyznačené vetrolamy.",
        "Smer vetra a vhodnosť výsadby treba overiť v území." if ohr else ""], ha=ha(a))
    s.notes = [n for n in s.notes if n]
    s.source = SRC("B_UM-4c", "NPPC–VÚPOP, Degradácia pôd – veterná erózia podľa BPEJ (portal.vupop.sk)." +
                   (" Vetrolamy – vlastný návrh podľa VM 1 a smeru vetra." if wind_note else ""))
    if s.legend_picture:
        s.source += " Vietor – vlastný výpočet z ERA5 (ECMWF), Open-Meteo.com, CC BY 4.0."
    s.render("B_UM_4c_veterna_erozia")

# ------------------------------------------------------------------ B_UM-5
IG_COL = {"Sf": "#e8d8a0", "Sw": "#c9a0dc", "Fh": "#8fc0d8", "Sk": "#d9b27a", "C": "#c8c8c8", "Dz": "#d0402a", "Ss": "#b8c8a0", "P": "#f0c890"}
def bum5():
    s = Sheet("B_UM-5", "Inžinierskogeologické a hydrogeologické pomery")
    add_obvod(s); water(s, False)
    ig = clip("igr50", "Inžinierskogeologické rajóny (IG rajonizácia 1 : 50 000)")
    a = {}
    for f in ig.getFeatures(): a[(f["rajon_symb"], f["rajon_nazo"])] = a.get((f["rajon_symb"], f["rajon_nazo"]), 0) + f.geometry().area() / 1e4
    categorized(ig, "rajon_symb", [(k, "%s – %s (%s ha)" % (k, n.replace("\xa0", " "), ha(v)), fill_sym(IG_COL.get(k, _AUTO[i % len(_AUTO)]), "#666666", 0.2))
                                   for i, ((k, n), v) in enumerate(sorted(a.items(), key=lambda x: -x[1]))])
    label(ig, "if($area > 50000, rajon_symb, '')", 8, "#000000", True, bold=True); s.add(ig)
    ob = OBV()
    hgr = [f for f in vlayer("hgr").getFeatures() if f.geometry().intersects(ob)]
    d = dict(hgr="; ".join(f["hgr"] for f in hgr), utp="; ".join(f["utp"] for f in hgr))
    top = sorted(a.items(), key=lambda x: -x[1])[:2]
    dz = sum(v for (k_, n), v in a.items() if k_ == "Dz")
    s.notes = NOTE("B_UM-5", [
        "Hydrogeologický rajón: %s (%s priepustnosť)." % (d["hgr"] or "–", d["utp"] or "–"),
        "Prevládajú IG rajóny: " + "; ".join("%s – %s" % (k_, n.replace("\xa0", " ")[:40]) for (k_, n), _ in top) + ".",
        ("Zosuvné delúviá (Dz, %s ha) – nevhodné na rozorávanie a stavby." % ha(dz)) if dz > 0.05 else "Zosuvné delúviá (Dz) sa v obvode nevyskytujú.",
        "CHVO a PHO vodných zdrojov overiť (enviroportal, VÚVH)."], **d)
    if ig.featureCount() == 0:
        s.notes = [s.notes[0], "V obvode sa nenašli IG rajóny. Pokrytie územia treba overiť v podkladoch ŠGÚDŠ."]
    s.source = SRC("B_UM-5", "ŠGÚDŠ – IG rajonizácia 1 : 50 000, Atlas krajiny SR – hydrogeologické rajóny (ags.geology.sk).")
    s.render("B_UM_5_IG_HG_pomery")

# ------------------------------------------------------------------ B_UM-6
def bum6():
    with open(os.path.join(ROOT, "data", "ppv_classes.json"), encoding="utf8") as file:
        PPV = json.load(file)
    s = Sheet("B_UM-6", "Potenciálna prirodzená vegetácia")
    add_obvod(s); water(s, False)
    p = vlayer("ppv", "Jednotky potenciálnej prirodzenej vegetácie (Michalko et al. 1986)")
    a = {f["kod"]: f["vymera_ha"] for f in p.getFeatures()}
    categorized(p, "kod", [(k, "%s – %s (%s ha)" % (k, v[0], ha(a[k])), fill_sym(v[1], "#555555", 0.15)) for k, v in PPV.items() if k in a])
    label(p, "if($area > 300000, kod, '')", 9, "#000000", True, bold=True)
    s.add(p)
    R = {"niva": "nivy tokov (IG rajóny %s a 15 m pri tokoch)", "ig_rajony": "IG rajóny %s", "nad": "polohy nad %s m n. m.", "pod": "polohy pod %s m n. m.",
         "ostatne": "ostatné územie"}
    rl = []
    for r in ppv_rules():
        arg = ", ".join(r.get("ig_rajony", [])) if r["pravidlo"] in ("niva", "ig_rajony") else r.get("vyska", "")
        rl.append("%s – %s" % (r["kod"], R[r["pravidlo"]] % arg if "%s" in R[r["pravidlo"]] else R[r["pravidlo"]]))
    s.notes = NOTE("B_UM-6", ["Jednotky a kódy podľa Michalko et al. (1986)%s. Hranice odvodené:" % (" a " + RUSES if cfg("ruses.skratka") else ""),
                              "; ".join(rl[:2]) + ";", "; ".join(rl[2:]) + ".",
                              "Porovnať s Geobotanickou mapou ČSSR (Michalko et al. 1986)."])
    s.source = SRC("B_UM-6", "Michalko et al. (1986)%s; odvodenie z DMR 5.0 a IG rajonizácie ŠGÚDŠ." % (", " + RUSES_N if RUSES_N else ""))
    s.render("B_UM_6_PPV")

# ------------------------------------------------------------------ B_UM-7
def bum7():
    s = Sheet("B_UM-7", "Historické využitie pozemkov (1876 – 1884)")
    add_obvod(s)
    scan = os.path.join(RAW, "img", "hm3.jpg")
    local_scan = WITHOUT_VUPOP or os.path.isfile(scan)
    if not local_scan:
        msk = vlayer("obvod", "maska")
        msk.setRenderer(QgsInvertedPolygonRenderer(QgsSingleSymbolRenderer(fill_sym("#ffffff", "#ffffff", 0, 190))))
        s.add(msk, False)
    les = vlayer("vm1", "Súčasné lesy a nelesná drevinová vegetácia (NDV)", "kod IN (5,6,7)")
    single(les, QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#004d00", "outline_width": "0.3"}))
    add_if(s, les)
    hv = vlayer("hist_vyuzitie", "Využitie pozemkov 1876 – 1884 (interpretácia III. VM)")
    a = area_by(hv, "kat")
    unknown, unknown_pct = history_map.coverage(a)
    incomplete = unknown * 1e4 > 1   # 1 m² partition tolerance in build_hist.py
    qa_path = os.path.join(TAB, "history_qa.json")
    manual = False
    if os.path.isfile(qa_path):
        with open(qa_path, encoding="utf-8") as file:
            manual = bool(json.load(file).get("reviewed_features"))
    styles = [
        ("les", "les" if manual else "les podľa mapových značiek", fill_sym("#5f9e55", "#2f5e2a", 0.15, 190)),
        ("lúky a pasienky", "lúky a pasienky" if manual else "lúky a pasienky podľa značiek", fill_sym("#b5de7a", "#5a8a2a", 0.15, 170)),
        ("orná pôda", "orná pôda" if manual else "orná pôda (odhad bez značiek)", fill_sym("#f7e59a", "#8a8a8a", 0.15, 170)),
        ("zastavané plochy (domy, dvory)", LEG("hist_zastavane", "zastavané plochy (domy, dvory)"), fill_sym("#b78d7f", "#5a3a2a", 0.3, 230)),
        ("vodné toky", LEG("hist_toky", "vodné toky"), fill_sym("#2b7bd6", "#2b7bd6", 0.1, 230)),
    ]
    for key in a:
        if history_map.unknown_class(key):
            styles.append((key, "neurčené využitie", fill_sym("#84509b", "#7a4a8a", 0.15, 64)))
    categorized(hv, "kat", [(k, f"{name} ({history_map.amount(a[k])} ha)", sym)
                             for k, name, sym in styles if a.get(k, 0) > 0])
    label(hv, "if($area > 400000 AND kat NOT LIKE 'nerozpoznané%', kat, '')", 7, "#333333", True, italic=True)
    s.add(hv)
    title = "Podklad: III. vojenské mapovanie (1876 – 1884), v sivej škále"
    if local_scan:
        # Display the same scan that was interpreted, even in a full calculation.
        vrt = os.path.join(RAST, "hist_podklad.vrt")
        x0, y0, x1, y1 = BBOX
        image = gdal.Translate(vrt, scan, format="VRT",
                               outputBounds=[x0, y1, x1, y0], outputSRS="EPSG:5514")
        if image is None:
            raise RuntimeError("Cannot georeference historical mosaic")
        image = None
        portable_history_vrt(vrt, scan)
    if incomplete:
        s.notes = history_map.incomplete_notes(unknown, unknown_pct, les.featureCount() > 0)
    else:
        cur = vm1_areas()
        notes = [
            "Využitie pôdy je odhadnuté podľa značiek III. vojenského mapovania.",
            "Rozpoznané plochy treba overiť na origináli."]
        if les.featureCount() > 0:
            notes.append("Zelený obrys označuje dnešné lesy a NDV.")
        s.notes = NOTE("B_UM-7", notes,
            orna=ha(a.get("orná pôda", 0)), les=ha(a.get("les", 0)), orna_dnes="%.0f" % cur.get(1, 0),
            les_dnes="%.0f" % sum(cur.get(k_, 0) for k_ in (5, 6, 7)), necit=ha(unknown))
    if manual:
        s.notes = [*s.notes, "Ručné opravy a ich zdroje sú v hist_overene.gpkg."]
    s.source = SRC("B_UM-7", "III. vojenské mapovanie © ÚGKK SR (WMS hm_III_vm), vlastná interpretácia a ZBGIS (súčasný stav).")
    with (history_map.masked_backdrop(vrt, GPKG) if local_scan else nullcontext((None, None))) as (view, alpha):
        h = (QgsRasterLayer(view, title) if local_scan else
             wms("https://zbgisws.skgeodesy.sk/hm_III_vm/service.svc/get", "1", title))
        if not h.isValid():
            raise ValueError("Invalid history backdrop")
        if alpha:
            h.renderer().setAlphaBand(alpha)
        hs = QgsHueSaturationFilter()
        hs.setGrayscaleMode(QgsHueSaturationFilter.GrayscaleLuminosity)
        h.pipe().set(hs)
        h.renderer().setOpacity(0.42 if unknown_pct > 50 else 0.75)
        s.add(h)
        s.render("B_UM_7_historicke_vyuzitie")

# ------------------------------------------------------------------ VM1
def vm1_raster(op=1.0):
    with open(os.path.join(ROOT, "data", "vm1_classes.csv"), encoding="utf8") as file:
        cl = [tuple(r) for r in csv.reader(file)]
    r = pal_raster(os.path.join(RAST, "vm1_landuse.tif"), "Súčasná krajinná štruktúra", [(int(c), n, col) for c, n, col in cl])
    r.renderer().setOpacity(op)
    return r

def vm1():
    s = Sheet("č. 1", "Mapa súčasného využívania územia (súčasná krajinná štruktúra)", kind="Výsledná mapa")
    add_obvod(s)
    n = vlayer("osm_water_l", "x", "name <> ''"); single(n, line_sym("#2b7bd6", 0.0, alpha=0)); label(n, "name", 7, "#1f4fa0", True, italic=True)
    s.add(n, False)
    s.add(vm1_raster())
    A = vm1_areas(); tot = sum(A.values()) or 1
    if WITHOUT_VUPOP:
        s.notes = [
            "ZBGIS a OSM bez doplnenia LPIS. Využitie poľnohospodárskej pôdy treba overiť.",
            "Lesy tvoria %s %%, orná pôda %s %%, TTP %s %%, sady a záhrady %s %% obvodu." % tuple(
                pct(100 * A.get(code, 0) / tot) for code in (5, 1, 2, 3)),
            "Bilancia v tabuľke VM1_bilancia_sucasne_vyuzitie.csv."]
        s.source = SRC("VM 1", "ZBGIS © ÚGKK SR, OpenStreetMap.")
        s.render("VM_1_sucasne_vyuzitie_SKS")
        return
    lp = max((part.area() / 1e4 for part in clipped_polygons(vlayer("lpis"), OBV())), default=0)
    s.notes = NOTE("VM 1", [
        "Plochy SKŠ z ZBGIS, LPIS a OSM, kontrola na ortofote. Lesy tvoria %s %%," % pct(100 * A.get(5, 0) / tot),
        "orná pôda %s %%, TTP %s %%, sady, vinice a záhrady %s %% (najväčšia časť dielu LPIS v obvode %s ha)." % (
            pct(100 * A.get(1, 0) / tot), pct(100 * A.get(2, 0) / tot), pct(100 * A.get(3, 0) / tot), "%.0f" % lp),
        "Vekové triedy lesa nie sú verejne dostupné (NLC) – doplniť z LHP.",
        "Bilancia: tabulky/VM1_bilancia_sucasne_vyuzitie.csv."])
    s.source = SRC("VM 1", "ZBGIS © ÚGKK SR, LPIS © PPA/NPPC, OpenStreetMap, ortofotomozaika SR.")
    s.render("VM_1_sucasne_vyuzitie_SKS")

# ------------------------------------------------------------------ VM2
def vm2():
    s = Sheet("č. 2", "Mapa priemetu pozitívnych a negatívnych prvkov a javov v krajine", kind="Výsledná mapa")
    add_obvod(s)
    r6 = vlayer("r6_navrh", "(–) navrhovaná %s – budúca bariéra, záber pôdy, hluk" % cfg("navrhovana_cesta.nazov", NREF)); single(r6, line_sym("#c0261c", 1.2, "dash")); add_if(s, r6)
    rd = vlayer("vm1_raw", LEG("vm2_cesty", "(–) cesty I. – III. triedy – líniová bariéra, hluk, emisie"), "kod = 15"); single(rd, fill_sym("#000000", "#000000", 0.4)); add_if(s, rd)
    el = clip("el_vedenie", "(–) elektrické vedenie VN/VVN"); single(el, fill_sym("#ff00ff", "#ff00ff", 0.05)); add_if(s, el)
    dv = vlayer("vm1_raw", "(–) hospodársky dvor, areál", "kod = 12"); single(dv, fill_sym("#7b2cbf", "#000000", 0.2)); add_if(s, dv)
    zo = clip("geologia50", "(–) zosuvné územia (GM SR, z)", "in_tl = 'z'"); single(zo, fill_sym("#8b4513", "#8b4513", 0.3, 220, "dense6")); add_if(s, zo)
    er = vlayer("opatrenia", "(–) orná pôda na svahoch > 7° – silná vodná erózia", "kod = 'OP 5'"); single(er, fill_sym("#c0261c", "#c0261c", 0.3, 200, "f_diagonal")); add_if(s, er)
    pos = vlayer("vm1_raw", "(+) lesy a plošná NDV – ekologicky stabilné plochy", "kod IN (5,6)"); single(pos, fill_sym("#2f8a3a", "#0b4f1a", 0.2, 200)); add_if(s, pos)
    lin = vlayer("vm1_raw", "(+) líniová NDV – stromoradia, medze", "kod = 7"); single(lin, fill_sym("#0b4f1a", "#0b4f1a", 0.3)); add_if(s, lin)
    tp = vlayer("vm1_raw", "(+) trvalé trávne porasty – extenzívne lúky a pasienky", "kod = 2"); single(tp, fill_sym("#9dbb70", "#5a8a2a", 0.1, 200)); add_if(s, tp)
    sd = vlayer("vm1_raw", LEG("vm2_sady", "(+) sady, vinice a záhrady"), "kod = 3"); single(sd, fill_sym("#c9d77a", "#7a8a2a", 0.1, 200, "dense6")); add_if(s, sd)
    st = named_streams()
    w = vlayer("vm1_raw", LEG("vm2_toky", "(+) vodné toky" + (" – " + listing(st, 3) if st else "")), "kod IN (9,10)"); single(w, fill_sym("#1f63c6", "#1f63c6", 0.2)); add_if(s, w)
    s.add(vm1_raster(0.25), False)
    A = vm1_areas(); tot = sum(A.values()) or 1
    r6l = sum(f["dlzka_v_obvode_m"] for f in vlayer("r6_navrh").getFeatures())
    zos = sum(f.geometry().area() for f in zo.getFeatures()) / 1e4
    neg = []
    if r6l: neg.append("%s pretína obvod v dĺžke %s km" % (NREF, ha(r6l / 1000)))
    if er.featureCount(): neg.append("erózia na ornej pôde na svahoch")
    if zos > 0.05: neg.append("zosuvy %s ha" % ha(zos))
    s.notes = NOTE("VM 2", [
        "(+) lesy a NDV %s %%, TTP %s %%, sady a vinice %s %% obvodu." % (pct(100 * sum(A.get(k_, 0) for k_ in (5, 6, 7)) / tot),
                                                                       pct(100 * A.get(2, 0) / tot), pct(100 * A.get(3, 0) / tot)),
        "(–) " + ("; ".join(neg) if neg else "cesty, elektrické vedenia, intenzívne obrábaná orná pôda") + ".",
        protected_text(),
        "Skládky, invázne druhy a meliorácie doplniť terénnym prieskumom."])
    s.source = SRC("VM 2", "ZBGIS © ÚGKK SR, ŠGÚDŠ, OpenStreetMap." if WITHOUT_VUPOP else
                   "ZBGIS © ÚGKK SR, LPIS, NPPC–VÚPOP, ŠGÚDŠ, OpenStreetMap%s; vlastná interpretácia." % (", " + RUSES if cfg("ruses.skratka") else ""))
    s.render("VM_2_pozitivne_negativne_javy")

# ------------------------------------------------------------------ VM3
def vm3():
    s = Sheet("č. 3", "Mapa návrhu MÚSES pre účely pozemkových úprav", kind="Výsledná mapa")
    add_obvod(s)
    bc = vlayer("biocentra", "Biocentrá miestneho významu (MBc)")
    categorized(bc, "stav", [(v, "MBc – " + v, fill_sym("#d7191c", "#8b0000", 0.6, 150, st)) for v, st in
                             [("existujúce – funkčné", "solid"), ("existujúce – čiastočne funkčné, navrhované rozšírenie na 3 ha", "b_diagonal")]])
    label(bc, "kod", 9, "#8b0000", True, bold=True); s.add(bc)
    bk = vlayer("biokoridory", "Biokoridory")
    categorized(bk, "kod", [(f["kod"], "%s – %s" % (f["kod"], f["stav"]),
                             fill_sym("#ff8c00" if f["kod"].startswith("RBk") else "#ffd000", "#b35900", 0.4, 110 if f["sirka_m"] is None else 170,
                                      "solid" if "existuj" in f["stav"] else "f_diagonal")) for f in vlayer("biokoridory").getFeatures()])
    label(bk, "kod", 8.5, "#7a3d00", True, bold=True); add_if(s, bk)
    wind_note = add_windbreaks(s)
    ip = vlayer("interakcne", "Interakčné prvky", "stav IN ('existujúci','navrhovaný')")
    kinds = {f["stav"] for f in ip.getFeatures()}
    ip_styles = [("existujúci", "IP líniový – existujúca NDV (stromoradie, medza s drevinami)", fill_sym("#1a7a2a", "#1a7a2a", 0.3)),
                 ("navrhovaný", "IP líniový – navrhovaný protierózny pás po vrstevnici (š. 10 m)", fill_sym("#7fff00", "#2e8b00", 0.5))]
    categorized(ip, "stav", [style for style in ip_styles if style[0] in kinds])
    add_if(s, ip)
    al = vlayer("ip_osi", "IP líniový – navrhovaná aleja pozdĺž poľnej cesty (š. 6 m)", "stav = 'navrhovaná aleja'")
    single(al, line_sym("#006d2c", 0.7, "dash")); add_if(s, al)
    op = vlayer("opatrenia", "Ekostabilizačné opatrenia")
    present = set(f["kod"] for f in op.getFeatures())
    categorized(op, "kod", [c for c in [("OP 1", "OP 1 – ochranný trávnatý pás pozdĺž tokov na ornej pôde (š. 10 m)", fill_sym("#b2df8a", "#33a02c", 0.3, 255)),
                            ("OP 2", "OP 2 – izolačná zeleň okolo hospodárskeho dvora", fill_sym("#6a3d9a", "#6a3d9a", 0.3, 160, "dense6")),
                            ("OP 3", "OP 3 – izolačná a sprievodná zeleň pozdĺž navrhovanej %s" % NREF, fill_sym("#9e9ac8", "#54278f", 0.3, 170, "dense6")),
                            ("OP 4", "OP 4 – zosuvné územia: ponechať TTP a les, nerozorávať", fill_sym("#8b4513", "#8b4513", 0.3, 120, "cross")),
                            ("OP 5", "OP 5 – protierózna organizácia ornej pôdy na svahoch > 7°", QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#e31a1c", "outline_width": "0.5", "outline_style": "dash"})),
                            ("OP 6", "OP 6 – zatrávnenie ornej pôdy na svahoch > 12°", fill_sym("#33a02c", "#33a02c", 0.3, 220, "horizontal"))] if c[0] in present])
    label(op, "if(kod IN ('OP 5','OP 4'), kod, '')", 7, "#b00000", True, bold=True)
    add_if(s, op)
    r6 = vlayer("r6_navrh", "Navrhovaná %s" % cfg("navrhovana_cesta.nazov", NREF)); single(r6, line_sym("#555555", 0.9, "dash")); add_if(s, r6)
    w = vlayer("vm1_raw", "Vodné toky a plochy", "kod IN (9,10)"); single(w, fill_sym("#1f63c6", "#1f63c6", 0.1)); s.add(w)
    s.add(vm1_raster(0.28), False)
    ips = [f for f in vlayer("ip_osi").getFeatures() if f["stav"] == "navrhovaný"]
    PP = {r["kod"]: r.get("dreviny", "") for r in ppv_rules()}
    pv = {f["kod"]: f["vymera_ha"] for f in vlayer("ppv").getFeatures()}
    p0 = max(pv, key=pv.get) if pv else None
    s.notes = NOTE("VM 3", [
        "Bez OP 6 a návrhu vetrolamov. Návrh vytvorený automaticky" if WITHOUT_VUPOP else
        "Podklady: VM 1, B_UM-3, 4b, 4c, 5 – 7%s. Návrh vytvorený automaticky" % (", " + RUSES if cfg("ruses.skratka") else ""),
        "(scripts/build_design.py) – overiť a upraviť: %d MBc, %d biokoridorov," % (bc.featureCount(), bk.featureCount()),
        "%d protieróznych pásov po vrstevnici (%s km) na ornej pôde nad 7°." % (len(ips), ha(sum(f["dlzka_m"] for f in ips) / 1000)),
        wind_note,
        ("Dreviny podľa PPV (%s): %s." % (p0, PP.get(p0, "")))[:110] if p0 else "",
        "Názvy MBc podľa OSM – overiť na ZM SR. Bilancia: tabulky/bilancia_prvkov_MUSES.csv."])
    s.notes = [n for n in s.notes if n]
    s.source = SRC("VM 3", "Vlastný návrh zo ZBGIS © ÚGKK SR, ŠGÚDŠ a OSM." if WITHOUT_VUPOP else
                   "Vlastný návrh; podklady ZBGIS © ÚGKK SR, LPIS, NPPC–VÚPOP%s." % (", " + RUSES_N if RUSES_N else ""))
    s.render("VM_3_navrh_MUSES")

MAPS = {"1": bum1, "2": bum2, "3a": bum3a, "3b": bum3b, "4a": bum4a, "4b": bum4b, "4c": bum4c, "5": bum5, "6": bum6, "7": bum7,
        "vm1": vm1, "vm2": vm2, "vm3": vm3}
if __name__ == "__main__":
    from partial_catalog import FRESH_MUSES_KEYS, automatic_partial

    default_keys = FRESH_MUSES_KEYS if automatic_partial(WITHOUT_VUPOP) else MAPS.keys()
    failed = []
    keys = sys.argv[1:] or default_keys
    for index, a in enumerate(keys, 1):
        if os.environ.get("MUSES_PROJECT_LAYOUTS") == "1":
            print(f"[mapy] MÚSES · {index}/{len(keys)} · {a}", flush=True)
        try:
            MAPS[a]()
        except Exception:
            import traceback; traceback.print_exc(); print("FAILED", a); failed.append(a)
    if failed:   # run.py must see that sheets are missing (before 12/2026 this exited 0)
        print("FAILED sheets:", " ".join(failed)); sys.exit(1)
