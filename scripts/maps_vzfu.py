# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# VZFU – maps of part A (prieskumy a rozbory) and part C (návrh); notes as in maps_all.py (generated or from sites/*.yaml)
import os
import sys, csv, math
import maps_all as M
from maps_all import *
from hon_summary import summarize_hony
import layout

os.makedirs(os.path.join(OUT, "VZFU"), exist_ok=True); os.makedirs(os.path.join(OUT, "nahlad", "VZFU"), exist_ok=True)
A, C = layout.PART_A, layout.PART_C

def ovr(code, part, fname, title=None, kind="Účelová mapa"):
    overrides = {"code": code, "part": part, "fname": "VZFU/" + fname, "kind": kind}
    if title:
        overrides["title"] = title
    layout.queue_sheet_overrides(overrides)

def tab(name):
    with open(os.path.join(ROOT, "tabulky", name), encoding="utf-8-sig") as file:
        return list(csv.reader(file, delimiter=";"))[1:]

def marker_line(color, shape="cross2", interval=4, size=2.2, width=0.4):
    s = QgsLineSymbol.createSimple({"line_color": color, "line_width": str(width), "line_style": "dot"})
    ml = QgsMarkerLineSymbolLayer(); ml.setInterval(interval)
    ml.setSubSymbol(QgsMarkerSymbol.createSimple({"name": shape, "color": color, "outline_color": color, "size": str(size), "outline_width": "0.4"}))
    s.appendSymbolLayer(ml); return s

def scv_label(s):
    n = vlayer("osm_water_l", "x", "name <> ''"); single(n, line_sym("#2b7bd6", 0.0, alpha=0))
    label(n, "name", 7, "#1f4fa0", True, italic=True); s.add(n, False)

def r6(s, legend=True):
    l = vlayer("r6_navrh", "Navrhovaná %s (koridor podľa OSM)" % cfg("navrhovana_cesta.nazov", NREF)); single(l, line_sym("#555555", 0.9, "dash")); add_if(s, l, legend)

VZ = lambda k, d=None: cfg("vzfu." + k, d)
KAT = VZ("cesty") or {"primary": "cesty I. triedy", "secondary": "cesty II. triedy", "tertiary": "cesty III. triedy",
                      "residential": "miestna komunikácia", "track": "poľná a lesná cesta", "service": "obslužná cesta"}
def kods(layer, prefix):
    k = sorted([f["kod"] for f in vlayer(layer).getFeatures() if f["kod"].startswith(prefix)], key=lambda x: int(x.split()[-1]) if x.split()[-1].isdigit() else 0)
    return ("%s – %s" % (k[0], k[-1].split()[-1]) if len(k) > 1 else k[0]) if k else ""
def bk_names():
    return ", ".join(sorted(set(f["kod"].replace(", ", "/").replace("/RBk ", "/") for f in vlayer("biokoridory").getFeatures())))

# ================================================================== PART A
def a3a():
    ovr("A_UM-3a", A, "A_UM_3a_digitalny_model_reliefu")
    s = Sheet("A_UM-3a", "Digitálny model reliéfu (hypsometria)")
    add_obvod(s); scv_label(s)
    cols = ["#1a6b3a", "#2f8a4a", "#5aa35a", "#8cbf6a", "#bcd77a", "#e6e48a", "#f2cf7a", "#e3aa5f", "#c98648", "#a0603a", "#7a4a2a"]
    p = os.path.join(RAST, "dmr_bpv_10m_clip.tif")
    z = gdal.Open(p).ReadAsArray().astype(float); z = z[z > -9000]
    step = cfg("mapy.hypsometria.krok") or next((x for x in (5, 10, 20, 25, 40, 50, 100, 200, 250, 500) if (z.max() - z.min()) / x <= 9), 500)
    v = cfg("mapy.hypsometria.od") or int(math.floor(z.min() / step) * step + step)
    br = [(v, cols[0], "< %d m" % v)]
    for c in cols[1:-1]:
        br.append((v + step, c, "%d – %d m" % (v, v + step))); v += step
    br.append((9000, cols[-1], "> %d m" % v))
    r = class_raster(p, "Nadmorská výška (m n. m. Bpv)", br, 0.9)
    s.add(r); hillshade(s, 0.5)
    offset, source = bpv_offset_with_source()
    offset_note = {"DVRM05": "Oficiálny model DVRM05, GKÚ.", "OSM": "Odhad z výškových kót OSM a DMR.",
                   "manual": "Posun podľa nastavení územia."}
    d = dict(zmin="%d" % z.min(), zmax="%d" % z.max(), zmed="%d" % np.median(z), bpv=ha(offset))
    s.notes = NOTE("A_UM-3a", ["Nadmorská výška obvodu %s – %s m n. m. Bpv (medián %s m)." % (d["zmin"], d["zmax"], d["zmed"]),
                               "Výšky Bpv = elipsoidická výška DMR 5.0 (ETRS89) − %s m." % d["bpv"],
                               offset_note.get(source, source)], **d)
    s.source = SRC("A_UM-3a", "DMR 5.0 © ÚGKK SR (INSPIRE WCS), prevzorkované na 10 m, prepočet do Bpv; tieňovaný reliéf (gdal hillshade).")
    s.render("x")

def a3b():
    ovr("A_UM-3b", A, "A_UM_3b_expozicia_reliefu")
    s = Sheet("A_UM-3b", "Expozícia reliéfu voči svetovým stranám")
    add_obvod(s); scv_label(s)
    cl = [(0, "rovina (sklon < 1°)", "#f2f2f2"), (1, "S", "#3a5fcd"), (2, "SV", "#4aa0d8"), (3, "V", "#7fd0a0"), (4, "JV", "#d8e06a"),
          (5, "J", "#f0b040"), (6, "JZ", "#e8703a"), (7, "Z", "#c03a5a"), (8, "SZ", "#7a4aa8")]
    p = os.path.join(RAST, "expozicia_10m_clip.tif")
    c = gdal.Open(p).ReadAsArray(); c = c[c != 255]
    sh = {k: 100 * (c == k).mean() for k, _, _ in cl}
    s.add(pal_raster(p, "Expozícia svahov", [(k, "%s (%.0f %%)" % (l, sh[k]), col) for k, l, col in cl])); hillshade(s, 0.35)
    top = sorted([(v_, l) for k, l, _ in cl if k for v_ in [sh[k]]], reverse=True)[:3]
    juh = sum(sh[k] for k in (4, 5, 6))
    s.notes = NOTE("A_UM-3b", ["Prevládajú expozície %s; rovina (sklon < 1°) %s %% obvodu." % (", ".join("%s (%.0f %%)" % (l, v_) for v_, l in top), pct(sh[0])),
                               "Južné (JV, J, JZ – teplejšie) svahy %s %% – vhodné pre sady, vinice a extenzívne" % pct(juh),
                               "lúky, severné pre les (podklad pre funkciu honov)."])
    s.source = SRC("A_UM-3b", "DMR 5.0 © ÚGKK SR, gdal aspect (10 m), reklasifikácia na 8 smerov, sklon < 1° = rovina.")
    s.render("x")

TPK_COL = {"O1": "#5a2e12", "O2": "#8f5428", "O3": "#c48a4c", "O4": "#ecc98e", "O5": "#d9b27a", "O6": "#e8cfa0", "O7": "#f3e3c4",
           "OT1": "#a8b86a", "OT3": "#c4d08a", "T1": "#4f9a3a", "T2": "#79b85a", "T3": "#a9d48a", "N": "#8a8a8a"}
TPK_TXT = {"O5": "menej produkčné orné pôdy", "O6": "málo produkčné orné pôdy", "O7": "veľmi málo produkčné orné pôdy",
           "OT1": "orné pôdy a TTP – produkčné", "OT3": "orné pôdy a TTP – menej produkčné", "T1": "najprodukčnejšie TTP",
           "T2": "produkčné TTP", "T3": "menej produkčné TTP", "N": "pôdy nevhodné pre poľnohospodárske využitie (zrázy)"}
def a5a():
    ovr("A_UM-5a", A, "A_UM_5a_typologicko_produkcne_kategorie")
    s = Sheet("A_UM-5a", "Typologicko-produkčné kategórie poľnohospodárskej pôdy")
    add_obvod(s); water(s, False)
    hh = {r[0]: float(r[1]) for r in tab("A_UM5a_TPK_vymery.csv")}
    b = vlayer("bpej_obvod", "Typologicko-produkčné kategórie (TPK)")
    present = sorted(k for k in hh if k in TPK_COL and hh[k] >= 0.05)
    categorized(b, "TPK", [(k, "%s – %s (%s ha)" % (k, TPK_TXT.get(k, k), ha(hh[k])), fill_sym(TPK_COL[k], "#555555", 0.1)) for k in present])
    label(b, "if($area > 150000, TPK, '')", 7, "#000000", True, bold=True); s.add(b)
    n = vlayer("nepolnohosp", "Nepoľnohospodárske plochy (%s ha)" % ha(hh.get("nepoľnohospodárske plochy", 0)))
    single(n, fill_sym("#d9d9d9", "#9a9a9a", 0.1)); s.add(n)
    agri = sum(v for k, v in hh.items() if k in TPK_COL)
    agri = agri or 1
    top = sorted([(v_, k_) for k_, v_ in hh.items() if k_ in TPK_COL], reverse=True)[:2]
    s.notes = NOTE("A_UM-5a", ["TPK podľa BPEJ (VÚPOP). Prevládajú %s (%s %% poľnohospodárskej pôdy)." % (
                                   " a ".join("%s – %s" % (k_, TPK_TXT.get(k_, k_)) for _, k_ in top), pct(100 * sum(v_ for v_, _ in top) / agri)),
                               "Orné pôdy O1 – O4 (produkčné): %s ha; TTP T1 – T3: %s ha." % (
                                   ha(sum(hh.get(k_, 0) for k_ in ("O1", "O2", "O3", "O4"))), ha(sum(hh.get(k_, 0) for k_ in ("T1", "T2", "T3")))),
                               "Výmery: tabulky/A_UM5a_TPK_vymery.csv."], t2ot3=pct(100 * (hh.get("T2", 0) + hh.get("OT3", 0)) / agri))
    s.source = SRC("A_UM-5a", "NPPC–VÚPOP – BPEJ, atribút TPK; výmery vypočítané v GIS (S-JTSK).")
    s.render("x")

def a5b():
    ovr("A_UM-5b", A, "A_UM_5b_ochrana_pody_pred_zaberom")
    s = Sheet("A_UM-5b", "Ochrana poľnohospodárskej pôdy pred záberom na nepoľnohospodársku činnosť")
    add_obvod(s); water(s, False)
    b = vlayer("bpej_obvod", "Poľnohospodárska pôda podľa skupín kvality BPEJ (zák. č. 220/2004 Z. z.)")
    a = {}
    for f in b.getFeatures(): a[f["Skupina"]] = a.get(f["Skupina"], 0) + f["vymera_ha"]
    COL = {1: "#7a1010", 2: "#b8321e", 3: "#e0702a", 4: "#f0a040", 5: "#e8c37a", 6: "#efd394", 7: "#f4e1b0", 8: "#f8ecd0", 9: "#fbf5e6"}
    categorized(b, "Skupina", [(k, "%d. skupina kvality (%s ha) – %s" % (k, ha(a[k]), "chránená" if k <= 4 else "nechránená"),
                                fill_sym(COL.get(k, "#eeeeee"), "#9a9a9a", 0.1)) for k in sorted(a)])
    label(b, "if($area > 100000, Skupina, '')", 7, "#555555", True); s.add(b)
    n = vlayer("nepolnohosp", "nepoľnohospodárska pôda (lesy, zastavané, vody)"); single(n, fill_sym("#d9d9d9", "#9a9a9a", 0.1)); s.add(n)
    chr_ = sum(v_ for k_, v_ in a.items() if k_ <= 4)
    s.notes = NOTE("A_UM-5b", ["Chránená poľnohospodárska pôda = BPEJ 1. – 4. skupiny kvality (zák. č. 220/2004",
                               "Z. z. v znení zák. č. 82/2025 Z. z.). V obvode %s." % (
                                   "je chránenej pôdy %s ha – nové cesty a prvky viesť mimo nej, kde sa dá" % ha(chr_) if chr_ > 0.05 else
                                   "sú len BPEJ 5. – 9. skupiny, chránená pôda sa tu nenachádza"),
                               "Skupiny podľa atribútu VÚPOP – overiť v prílohe NV SR č. 58/2013 Z. z."])
    s.source = SRC("A_UM-5b", "NPPC–VÚPOP (BPEJ, skupiny kvality); zák. č. 220/2004 Z. z. v platnom znení (slov-lex.sk).")
    s.render("x")

def a6a():
    ovr("A_UM-6a", A, "A_UM_6a_obmedzenia_technickeho_charakteru")
    s = Sheet("A_UM-6a", "Obmedzenia technického charakteru (ochranné pásma)")
    add_obvod(s); scv_label(s); r6(s)
    el = vlayer("el_vedenie_obvod", "Vonkajšie elektrické vedenie VN / VVN (ZBGIS)"); single(el, fill_sym("#d000d0", "#d000d0", 0.4)); add_if(s, el)
    r = vlayer("cesty_sucasne", LEG("a6a_cesty", "Cesty I. – III. triedy"), "typ IN ('primary','secondary','tertiary')"); single(r, line_sym("#000000", 1.0)); add_if(s, r)
    op = vlayer("ochranne_pasma", "Ochranné pásma a pobrežné pozemky")
    PAL = [("#555555", 200, "b_diagonal"), ("#888888", 200, "f_diagonal"), ("#d000d0", 200, "f_diagonal"), ("#7a007a", 200, "cross"), ("#1f63c6", 170, "solid"), ("#7fb8e8", 200, "solid")]
    categorized(op, "kat", [(f["kat"], "%s (%s ha)" % (f["kat"], ha(f["vymera_ha"])), fill_sym(c, c, 0.2, a_, st)) for f, (c, a_, st) in
                            zip(vlayer("ochranne_pasma").getFeatures(), PAL)])
    s.add(op)
    k = vlayer("kanaly", "Vodné toky"); single(k, fill_sym("#1f63c6", "#1f63c6", 0.1)); s.add(k)
    s.add(vm1_raster(0.25), False)
    s.notes = NOTE("A_UM-6a", ["Ochranné pásma: cesta I. triedy 50 m, II. triedy 25 m, III. triedy 20 m od osi mimo",
                               "zastavaného územia (zák. 135/1961 Zb.); vedenie VN 10 m, VVN 110 kV 15 m od",
                               "krajného vodiča (zák. 251/2012 Z. z.); pobrežné pozemky 10 m / 5 m (zák. 364/2004 Z. z.).",
                               "Plynovod, vodovod a telekomunikácie neboli k dispozícii – doplniť od správcov sietí."])
    s.source = SRC("A_UM-6a", "ZBGIS © ÚGKK SR (el. vedenia, vodstvo), OpenStreetMap (cesty), vlastný výpočet ochranných pásiem.")
    s.render("x")

def a6b(code="A_UM-6b", part=A, fname="A_UM_6b_obmedzenia_ekologicko_environmentalneho_charakteru"):
    ovr(code, part, fname)
    s = Sheet(code, "Obmedzenia ekologicko-environmentálneho charakteru")
    add_obvod(s); scv_label(s)
    bk = vlayer("biokoridory", LEG("a6b_biokoridory", "Biokoridory (%s)" % bk_names()), None)
    categorized(bk, "kod", [(f["kod"], "%s – %s" % (f["kod"], f["nazov"][:70]), fill_sym("#ff8c00" if f["kod"].startswith("RBk") else "#ffd000", "#b35900", 0.4, 150))
                            for f in vlayer("biokoridory").getFeatures()])
    label(bk, "kod", 8, "#7a3d00", True, bold=True); add_if(s, bk)
    bc = vlayer("biocentra", "Biocentrá %s (existujúce lesíky a NDV)" % kods("biocentra", "MBc"))
    single(bc, fill_sym("#d7191c", "#8b0000", 0.5, 170)); label(bc, "kod", 7.5, "#8b0000", True, bold=True); s.add(bc)
    zo = clip("geologia50", "Zosuvné územia (GM SR 1 : 50 000)", "in_tl = 'z'"); single(zo, fill_sym("#8b4513", "#8b4513", 0.3, 220, "dense6")); add_if(s, zo)
    ps = vlayer("chranene", "Chránené územia a NATURA 2000 (OSM, overiť v ŠOP SR)", "v_obvode = 1")
    single(ps, fill_sym("#2e8b57", "#1b5e3a", 0.4, 200, "b_diagonal")); add_if(s, ps)
    k = vlayer("kanaly", "Vodné toky"); single(k, fill_sym("#1f63c6", "#1f63c6", 0.1)); s.add(k)
    zos = sum(f.geometry().area() for f in zo.getFeatures()) / 1e4
    s.notes = NOTE("A_UM-6b", [protected_text(),
                               "Obmedzenia vyplývajú z prvkov ÚSES (%s)%s" % (bk_names() or "–", (", zo zosuvov (%s ha)" % ha(zos)) if zos > 0.05 else ""),
                               "a z ochrany vodných tokov. CHVO a PHO vodných zdrojov overiť (enviroportal)."])
    s.source = SRC("A_UM-6b", "%sOpenStreetMap (chránené územia), ŠGÚDŠ (GM SR), vlastný návrh MÚSES (VM 3)." % (RUSES_N + ", " if RUSES_N else ""))
    s.render("x")

_RS = {"primary": line_sym("#d0302a", 1.6), "secondary": line_sym("#e0502a", 1.3), "tertiary": line_sym("#e08a2a", 1.1),
       "residential": line_sym("#555555", 0.9), "track": line_sym("#b8860b", 0.6, "dash"), "service": line_sym("#888888", 0.5),
       "unclassified": line_sym("#777777", 0.7)}
ROAD_SYM = {nm: _RS.get(t, line_sym("#888888", 0.5)) for t, nm in KAT.items()}
def a7(code="A_UM-7", part=A, fname="A_UM_7_prieskum_dopravnych_pomerov"):
    ovr(code, part, fname)
    s = Sheet(code, "Prieskum dopravných pomerov")
    add_obvod(s); scv_label(s); r6(s)
    mp = vlayer("mosty_priepusty", "Most / priepust (kríženie cesty s tokom)")
    single(mp, marker_sym("#000000", 2.4, "square", "#000000")); s.add(mp)
    rl = vlayer("osm_rail", LEG("zeleznica", "Železničná trať"), "type = 'rail'"); single(rl, line_sym("#000000", 0.7, "dash")); add_if(s, rl)
    L = {r[0]: (r[1], r[2]) for r in tab("A_UM7_dlzky_ciest.csv")}
    c = vlayer("cesty_sucasne", "Cestná sieť – súčasný stav")
    categorized(c, "kat", [(k, "%s – %s, %s km" % (k, L[k][0], L[k][1].replace(".", ",")), ROAD_SYM[k].clone()) for k in ROAD_SYM if k in L and float(L[k][1]) > 0])
    s.add(c)
    s.add(vm1_raster(0.3), False)
    pk = L.get(KAT.get("track", "poľná a lesná cesta"), ("", "0"))[1].replace(".", ",")
    s.notes = NOTE("A_UM-7", ["Cestná sieť v obvode: " + "; ".join("%s %s km" % (k_, v_[1].replace(".", ",")) for k_, v_ in L.items() if float(v_[1]) > 0) + ".",
                              "Poľné a lesné cesty (%s km) sú prevažne nespevnené. Povrch odhadnutý podľa OSM," % pk,
                              "overiť v teréne. Dĺžky: tabulky/A_UM7_dlzky_ciest.csv."], polne_km=pk)
    s.source = SRC("A_UM-7", "OpenStreetMap (cestná sieť), ZBGIS © ÚGKK SR, vlastné spracovanie.")
    s.render("x")

def a9(code="A_UM-9", part=A, fname="A_UM_9_prieskum_vodohospodarskych_pomerov", design=False):
    ovr(code, part, fname)
    s = Sheet(code, "Prieskum a návrh vodohospodárskych pomerov" if design else "Prieskum vodohospodárskych pomerov")
    add_obvod(s); scv_label(s)
    mp = vlayer("mosty_priepusty", "Priepust / most"); single(mp, marker_sym("#000000", 2.4, "square")); s.add(mp)
    if design:
        o1 = vlayer("opatrenia", "OP 1 – ochranný trávnatý pás pozdĺž tokov (š. 10 m)", "kod = 'OP 1'"); single(o1, fill_sym("#8fd16a", "#33a02c", 0.3)); add_if(s, o1)
        ip = vlayer("interakcne", "Protierózne pásy po vrstevnici – zachytenie povrchového odtoku (IP)", "stav = 'navrhovaný'")
        single(ip, fill_sym("#7fff00", "#2e8b00", 0.3)); add_if(s, ip)
        o4 = vlayer("opatrenia", "OP 4 – zosuvy: zachytiť a odviesť povrchový odtok, nerozorávať", "kod = 'OP 4'")
        single(o4, fill_sym("#8b4513", "#8b4513", 0.3, 120, "cross")); add_if(s, o4)
    k = vlayer("kanaly", "Vodné toky")
    kn = {f["typ"]: f["nazov"] for f in k.getFeatures()}
    categorized(k, "typ", [c for c in [
        ("vodohospodársky významný tok", "%s – vodohospodársky významný tok (SVP, š. p.)" % kn.get("vodohospodársky významný tok", ""), fill_sym("#0b3a8a", "#0b3a8a", 0.3)),
        ("drobný vodný tok", "%s – drobné vodné toky%s" % (kn.get("drobný vodný tok", ""), " – zachovať prirodzené koryto" if design else ""),
         fill_sym("#1f9fe0", "#1f63c6", 0.3)),
        ("ostatné drobné toky, rigoly a vodné plochy", "ostatné drobné toky, rigoly a vodné plochy", fill_sym("#5ac8f0", "#1f63c6", 0.2))] if c[0] in kn])
    s.add(k)
    pb = vlayer("ochranne_pasma", LEG("a9_pobrezne", "Pobrežné pozemky (10 m pri vodohospodársky významných tokoch, 5 m pri drobných tokoch)"), "kat LIKE 'pobrežné%'")
    single(pb, fill_sym("#9cc7ef", "#5a8ac0", 0.1, 200, "dense6")); add_if(s, pb)
    s.add(vm1_raster(0.25), False)
    st = named_streams()
    s.notes = NOTE("A_UM-9", ["Územie odvodňujú toky: %s." % (listing(st, 4) if st else "bez pomenovaných tokov (OSM)"),
                              "Závlahy ani odvodnenie (meliorácie) nie sú vo verejných dátach –",
                              "overiť u Hydromeliorácií, š. p. Inundačné územia: mpompr.svp.sk.",
                              "Hlavný problém na svahoch: povrchový odtok a splach pôdy do tokov."])
    if design:
        s.notes += NOTE("C_UM-3a", ["Návrh: pásy po vrstevnici a OP 5 spomaľujú odtok, OP 1 zachytáva splach,",
                                    "nové vodohospodárske stavby (nádrže, poldre) sa nenavrhujú."])
    s.source = SRC("A_UM-9", "ZBGIS © ÚGKK SR (vodstvo), OpenStreetMap, SVP, š. p.; vlastné spracovanie.")
    s.render("x")

def a10(code="A_UM-10", part=A, fname="A_UM_10_prieskum_ekologickych_a_krajinotvornych_pomerov"):
    ovr(code, part, fname)
    s = Sheet(code, "Prieskum ekologických a krajinotvorných pomerov")
    add_obvod(s); scv_label(s)
    st = vlayer("strom", "x")
    pts = QgsVectorLayer("Point?crs=EPSG:5514", "Solitérne stromy (ZBGIS)", "memory")
    obv = next(vlayer("obvod").getFeatures()).geometry()
    fs = []
    for f in st.getFeatures():
        c = f.geometry().centroid()
        if obv.contains(c): q = QgsFeature(); q.setGeometry(c); fs.append(q)
    pts.dataProvider().addFeatures(fs); single(pts, marker_sym("#1a6b2a", 1.4, "circle", "#0b3a12")); s.add(pts)
    ip = vlayer("interakcne", "Líniová NDV – stromoradia, medze s drevinami (IP existujúce)", "stav = 'existujúci'")
    single(ip, fill_sym("#0b5a1a", "#0b5a1a", 0.4)); s.add(ip)
    bc = vlayer("biocentra", "Biocentrá miestneho významu %s" % kods("biocentra", "MBc"))
    single(bc, QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#c00000", "outline_width": "0.7"}))
    label(bc, "kod", 8, "#8b0000", True, bold=True); s.add(bc)
    bk = vlayer("biokoridory", LEG("a10_biokoridory", "Biokoridory %s" % bk_names()))
    single(bk, QgsFillSymbol.createSimple({"color": "255,140,0,70", "outline_color": "#b35900", "outline_width": "0.4"})); add_if(s, bk)
    for kod, nm, c in [(5, "Lesy", "#2f8a3a"), (6, "NDV plošná (krovinaté a stromové porasty)", "#6bb04f"), (2, "TTP – extenzívne lúky a pasienky", "#b5d98a"),
                       (3, LEG("a10_sady", "Sady, vinice a záhrady"), "#e7a6c6"), (10, "Vodné toky", "#1f63c6")]:
        l = vlayer("vm1_raw", nm, "kod = %d" % kod); single(l, fill_sym(c, c, 0.1)); add_if(s, l)
    k = [r for r in tab("KES.csv") if r and r[0] == "súčasný"]
    kes = k[0][1].replace(".", ",") if k else "–"
    s.notes = NOTE("A_UM-10", ["Koeficient ekologickej stability KES = %s (%s ekologická stabilita," % (kes, k[0][2] if k else "–"),
                               "tabulky/KES.csv). Kultúrne prvky (kríže, kaplnky, staré sady, vinice, kamenné",
                               "medze) doplniť terénnym prieskumom."], kes=kes)
    s.source = SRC("A_UM-10", "ZBGIS © ÚGKK SR (vegetácia, solitéry), vlastný návrh MÚSES." if WITHOUT_VUPOP else
                   "ZBGIS © ÚGKK SR (vegetácia, solitéry), LPIS, vlastný návrh MÚSES (VM 2, VM 3).")
    s.render("x")

def a11():
    ovr("A_UM-11", A, "A_UM_11_prieskum_verejnych_zariadeni_a_opatreni")
    s = Sheet("A_UM-11", "Prieskum verejných zariadení a opatrení")
    add_obvod(s); scv_label(s); r6(s)
    b = vlayer("osm_buildings", "x"); single(b, fill_sym("#bbbbbb", "#888888", 0.05)); s.add(b, False)
    el = vlayer("el_vedenie_obvod", "Elektrické vedenie VN / VVN"); single(el, fill_sym("#d000d0", "#d000d0", 0.4)); add_if(s, el)
    VUC = VZ("spravca_vuc", "VÚC")
    r = vlayer("cesty_sucasne", LEG("a11_cesta1", "%s (verejná, SSC)" % KAT.get("primary", "cesty I. triedy")), "typ = 'primary'"); single(r, line_sym("#d0302a", 1.4)); add_if(s, r)
    r2 = vlayer("cesty_sucasne", LEG("a11_cesta2", "%s (verejné, %s)" % (KAT.get("secondary", "cesty II. triedy"), VUC)), "typ = 'secondary'"); single(r2, line_sym("#e0502a", 1.2)); add_if(s, r2)
    r3 = vlayer("cesty_sucasne", LEG("a11_cesta3", "%s (verejné, %s)" % (KAT.get("tertiary", "cesty III. triedy"), VUC)), "typ = 'tertiary'")
    single(r3, line_sym("#e08a2a", 1.1)); add_if(s, r3)
    m = vlayer("cesty_sucasne", "Miestne komunikácie (obec %s)" % KU["obec"], "typ = 'residential'"); single(m, line_sym("#555555", 0.9)); add_if(s, m)
    rl = vlayer("osm_rail", "Železničná trať (ŽSR)", "type = 'rail'"); single(rl, line_sym("#000000", 0.7, "dash")); add_if(s, rl)
    kv = vlayer("kanaly", "x", "typ = 'vodohospodársky významný tok'")
    kv.setName("Vodný tok %s (verejný, SVP, š. p.)" % ", ".join(f["nazov"] for f in kv.getFeatures()))
    single(kv, fill_sym("#0b3a8a", "#0b3a8a", 0.3)); add_if(s, kv)
    s.add(vm1_raster(0.2), False)
    s.notes = NOTE("A_UM-11", ["ÚPN obce %s nebol v digitálnej podobe k dispozícii – vodovod," % KU["obec"],
                               "kanalizácia a verejnoprospešné stavby doplniť po georeferencovaní výkresu ÚPN",
                               "(obecný úrad, register ÚPD)."])
    s.source = SRC("A_UM-11", "OpenStreetMap, ZBGIS © ÚGKK SR; ÚPN obce %s – nespracovaný (nedostupný v digitálnej podobe)." % KU["obec"])
    s.render("x")

# ================================================================== PART C
def roads_design(s, legend=True):
    c = vlayer("cesty_navrh", "Návrh siete poľných ciest", "kat <> 'lesná'")
    cats = [("HPC|existujúca – rekonštrukcia", "hlavná poľná cesta HPC – spevnená, P 4,5/30 (rekonštrukcia)", line_sym("#8b0000", 1.5)),
            ("VPC|existujúca – rekonštrukcia", "vedľajšia poľná cesta VPC – P 4/30 (rekonštrukcia existujúcej)", line_sym("#e06a00", 1.0)),
            ("VPC|existujúca – ponechaná nespevnená (biokoridor, pobrežné pozemky)", "VPC – existujúca, ponechaná nespevnená (pri toku a v biokoridore)", line_sym("#e06a00", 0.6, "dot")),
            ("VPC|navrhovaná – nová (pri protieróznom páse)", "VPC – nová, pri protieróznom páse po vrstevnici", line_sym("#2e8b00", 1.0, "dash")),
            ("VPC|navrhovaná – nová (delenie honu)", "VPC – nová, delenie honu > 60 ha", line_sym("#c04a9a", 1.0, "dash")),
            ("prístupová|existujúca – ponechaná", "prístupová cesta P 3,5/30", line_sym("#b8860b", 0.5)),
            ("existujúca|ponechaná bez zmeny", LEG("c1_existujuce", "existujúce cesty ponechané bez zmeny (cesty I. – III. triedy, miestne kom.)"), line_sym("#555555", 1.1)),
            ("zrušená|navrhnutá na zrušenie", "cesty navrhnuté na zrušenie", marker_line("#d00000"))]
    present = set("%s|%s" % (f["kat"], f["stav"]) for f in c.getFeatures())
    rc = [QgsRendererCategory(v, sy, wrap(l)) for v, l, sy in cats if v in present]
    c.setRenderer(QgsCategorizedSymbolRenderer("kat || '|' || stav", rc))
    if legend: label(c, "if(kat in ('HPC','VPC') and $length > 400, kod, '')", 6.5, "#5a1a00", True)
    s.add(c, legend)
    lc = vlayer("cesty_navrh", "Lesné cesty (mimo návrhu PPÚ)", "kat = 'lesná'"); single(lc, line_sym("#6a8a5a", 0.4, "dash")); s.add(lc, legend)

def c1():
    ovr("C_UM-1", C, "C_UM_1_navrh_komunikacnych_zariadeni")
    s = Sheet("C_UM-1", "Návrh komunikačných zariadení a opatrení")
    add_obvod(s); scv_label(s); r6(s)
    vy = vlayer("vyhybne", "Výhybne (cca á 300 m na jednopruhových cestách)"); single(vy, marker_sym("#000000", 1.6, "triangle")); s.add(vy)
    roads_design(s)
    add_windbreaks(s)
    al = vlayer("ip_osi", "Aleje pozdĺž ciest (IP z MÚSES)", "stav = 'navrhovaná aleja'"); single(al, line_sym("#006d2c", 0.5, "dot")); s.add(al)
    ip = vlayer("interakcne", "Protierózne pásy po vrstevnici (MÚSES)", "stav = 'navrhovaný'"); single(ip, fill_sym("#7fff00", "#2e8b00", 0.3)); add_if(s, ip)
    k = vlayer("kanaly", "Vodné toky"); single(k, fill_sym("#1f63c6", "#1f63c6", 0.1)); s.add(k)
    s.add(vm1_raster(0.25), False)
    T = tab("C_UM1_cesty_navrh.csv")
    km = lambda kat, pref="": sum(float(r[3]) for r in T if r[0] == kat and r[1].startswith(pref))
    hh = sum(float(r[7]) for r in T if r[7])
    s.notes = NOTE("C_UM-1", [("HPC %.1f km, VPC %.1f km (z toho nové %.1f km), prístupové %.1f km;" % (km("HPC"), km("VPC"), km("VPC", "navrhovaná"), km("prístupová"))).replace(".", ","),
               ("pozemky ciest %.1f ha (š. 8 / 7 / 5 m vrátane krajníc a priekop)." % hh).replace(".", ","),
               "Nové VPC vedú po vrstevnici pri protieróznych pásoch (sklon nivelety ≤ 8 %),",
               "priečne odvodnenie (rigoly) zachytáva odtok zo svahov. Cesty pri tokoch",
               "a v biokoridoroch ostávajú nespevnené. Lesné cesty nie sú súčasťou návrhu.",
               "Tabuľka: tabulky/C_UM1_cesty_navrh.csv."])
    s.source = SRC("C_UM-1", "Vlastný návrh podľa STN 73 6109 a TP pre poľné cesty; podklady A_UM-7, VM 3 (MÚSES), OSM, ZBGIS.")
    s.render("x")

def c2a():
    ovr("C_UM-2a", C, "C_UM_2a_vodna_eroz_a_protierozne_opatrenia")
    s = Sheet("C_UM-2a", "Prieskum ohrozenosti pôdy vodnou eróziou a návrh protieróznych opatrení")
    add_obvod(s); scv_label(s)
    h = vlayer("hony", "Hranice nových honov"); single(h, QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#333333", "outline_width": "0.25"})); s.add(h)
    wind_note = add_windbreaks(s)
    ip = vlayer("interakcne", "Protierózne pásy po vrstevnici (š. 10 m, trávnatý pás s drevinami)", "stav = 'navrhovaný'")
    single(ip, fill_sym("#2e8b00", "#1d5a00", 0.4)); add_if(s, ip)
    o5 = vlayer("opatrenia", "OP 5 – protierózna organizácia ornej pôdy (vrstevnicové obrábanie, pásové striedanie plodín)", "kod = 'OP 5'")
    single(o5, QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#e31a1c", "outline_width": "0.5", "outline_style": "dash"})); s.add(o5)
    o6 = vlayer("opatrenia", "OP 6 – zatrávnenie ornej pôdy na svahoch > 12°", "kod = 'OP 6'"); single(o6, fill_sym("#33a02c", "#33a02c", 0.3, 220, "horizontal")); s.add(o6)
    o4 = vlayer("opatrenia", "OP 4 – zosuvné územia (nerozorávať)", "kod = 'OP 4'"); single(o4, fill_sym("#8b4513", "#8b4513", 0.3, 120, "cross")); s.add(o4)
    nd = vlayer("vm1_raw", "Existujúce lesy, NDV a TTP (protierózne účinné)", "kod IN (2,5,6)"); single(nd, fill_sym("#9fcf8a", "#9fcf8a", 0.05, 150)); s.add(nd)
    b = clip("bpej", "Ohrozenosť poľnohospodárskej pôdy vodnou eróziou (podľa BPEJ)")
    b.setRenderer(QgsCategorizedSymbolRenderer(M.WE_EXPR, [QgsRendererCategory(k, fill_sym(c, "#8a8a8a", 0.1, 170), l) for k, l, c in M.WE if k != "0"]))
    s.add(b)
    ipk = sum(f["dlzka_m"] for f in vlayer("ip_osi").getFeatures() if f["stav"] == "navrhovaný") / 1000
    s.notes = NOTE("C_UM-2a", [wind_note or "Ohrozenie veternou eróziou zobrazuje mapa A_UM-8b.",
               "Proti vodnej erózii: pásy po vrstevnici á cca 15 m výšky (%s km), vrstevnicové" % ha(ipk),
               "obrábanie a pásové striedanie plodín na ornej pôde nad 7°, zatrávnenie svahov",
               "nad 12° a zosuvov; hony s funkciou TTP (výsledná mapa). Bez úzkoriadkových",
               "plodín (kukurica, slnečnica) na svahoch nad 7°."], ip_km=ha(ipk))
    s.source = SRC("C_UM-2a", "NPPC–VÚPOP (BPEJ – 5. číslica, sklon), DMR 5.0, vlastný návrh (VM 3, C_UM-1).")
    if os.environ.get("KP_COMPLETE_VUPOP") == "1":
        s.source = "Pracovný návrh s pôvodnými hranicami honov. NPPC–VÚPOP (BPEJ), DMR 5.0, VM 3, C_UM-1."
    s.render("x")

def c5a():
    ovr("C_UM-5a", C, "C_UM_5a_verejne_a_spolocne_zariadenia")
    s = Sheet("C_UM-5a", "Prieskum a návrh verejných a spoločných zariadení a opatrení")
    add_obvod(s)
    z = vlayer("szo", "Verejné a spoločné zariadenia a opatrenia")
    COLS = [("verejné", "#000000", "solid"), ("spoločné – komunikačné", "#e06a00", "solid"), ("spoločné – vodohospodárske", "#1f63c6", "solid"),
            ("spoločné – ekologické", "#d7191c", "b_diagonal"), ("spoločné – protierózne", "#7fff00", "solid"), ("spoločné – krajinotvorné", "#6a3d9a", "dense6")]
    G = {}
    for f in z.getFeatures(): G[f["skupina"]] = G.get(f["skupina"], 0) + f["vymera_bil_ha"]
    tot = [r for r in tab("VZFU_bilancia_SZO.csv") if r[1].startswith("SPOLU – verejné a spoločné")][0]
    categorized(z, "skupina", [(g, "%s (%s ha)" % (g, ha(G.get(g, 0))), fill_sym(c, c, 0.3, 200, st)) for g, c, st in COLS if g in G])
    label(z, "if($area > 10000 or (skupina = 'spoločné – komunikačné' and dlzka_m > 700), kod, '')", 5.5, "#000000", True)
    ls = z.labeling().settings()
    try: ls.placementSettings().setOverlapHandling(Qgis.LabelOverlapHandling.PreventOverlap); ls.placementSettings().setAllowDegradedPlacement(False)
    except Exception as e: print("overlap setting", e)
    ls.priority = 5; z.setLabeling(QgsVectorLayerSimpleLabeling(ls))
    s.add(z)
    s.add(vm1_raster(0.2), False)
    spolu = ("Spolu po zjednotení vrstiev %s ha (%s); výmery skupín bez prekrytí." % (tot[5], tot[2].split(" výmery")[0])).replace(".", ",")
    s.notes = NOTE("C_UM-5a", ["Kódy podľa bilancie 6.2: VZ – verejné, SZO-DOP – komunikačné,",
               "SZO-VOD – vodohospodárske, SZO-EKOL – ekologické, SZO-PEO – protierózne,",
               "SZO-KRAJ – krajinotvorné. Cesty s pozemkom š. 5 – 8 m. Lesné pozemky",
               "v biocentrách a biokoridoroch ostávajú lesom (nie sú súčasťou SZO).",
               spolu, "Kódy menších prvkov len v tabuľke: tabulky/VZFU_bilancia_SZO.csv."], spolu=spolu)
    s.source = SRC("C_UM-5a", "Vlastný návrh (C_UM-1, C_UM-3a, VM 3), OSM, ZBGIS © ÚGKK SR." if WITHOUT_VUPOP else
                   "Vlastný návrh (C_UM-1, C_UM-2a, C_UM-3a, VM 3); OSM, ZBGIS © ÚGKK SR.")
    s.render("x")

def vysledna():
    ovr("č. 1", C, "VZFU_vysledna_mapa_1_funkcne_usporiadanie", kind="Výsledná mapa")
    s = Sheet("č. 1", "Návrh funkčného usporiadania územia v obvode PPÚ")
    add_obvod(s); scv_label(s); r6(s)
    vy = vlayer("vyhybne", "x"); single(vy, marker_sym("#000000", 1.2, "triangle")); s.add(vy, False)
    roads_design(s)
    add_windbreaks(s)
    al = vlayer("ip_osi", "Aleje pozdĺž ciest", "stav = 'navrhovaná aleja'"); single(al, line_sym("#006d2c", 0.5, "dot")); s.add(al)
    ip = vlayer("interakcne", "Interakčné prvky – protierózne pásy po vrstevnici a líniová NDV", "stav IN ('existujúci','navrhovaný')"); single(ip, fill_sym("#4fbf00", "#1d5a00", 0.3)); add_if(s, ip)
    bc = vlayer("biocentra", "Biocentrá %s" % kods("biocentra", "MBc")); single(bc, fill_sym("#d7191c", "#8b0000", 0.5, 160, "b_diagonal")); label(bc, "kod", 7.5, "#8b0000", True, bold=True); add_if(s, bc)
    bk = vlayer("biokoridory", LEG("a10_biokoridory", "Biokoridory %s" % bk_names())); single(bk, fill_sym("#ff8c00", "#b35900", 0.4, 110)); add_if(s, bk)
    op = vlayer("opatrenia", "OP 1 – 3, OP 6 – ochranné pásy, izolačná zeleň, zatrávnenie", "kod IN ('OP 1','OP 2','OP 3','OP 6')"); single(op, fill_sym("#b2df8a", "#33a02c", 0.2)); s.add(op)
    o4 = vlayer("opatrenia", "OP 4 – zosuvné územia", "kod = 'OP 4'"); single(o4, fill_sym("#8b4513", "#8b4513", 0.3, 120, "cross")); s.add(o4)
    pa = vlayer("ochranne_pasma", "Ochranné pásma (cesty, el. vedenia, pobrežné pozemky)"); single(pa, fill_sym("#555555", "#555555", 0.05, 120, "f_diagonal")); s.add(pa)
    k = vlayer("kanaly", "Vodné toky a vodné plochy"); single(k, fill_sym("#1f63c6", "#1f63c6", 0.1)); s.add(k)
    h = vlayer("hony", "Nové hony – funkčné využitie")
    hl = list(h.getFeatures())
    used = set(f["funkcia"] for f in hl)
    nh = lambda fn: sum(1 for f in hl if f["funkcia"] == fn and f["kod"].startswith("Hon"))
    summary = summarize_hony((f["kod"], f["vymera_ha"]) for f in hl)
    nz = summary.remnant_count
    remnants = " + zvyšok Z 1" if nz == 1 else (" + zvyšky Z 1 – %d" % nz if nz else "")
    categorized(h, "funkcia", [c for c in [("orná pôda", "orná pôda s protieróznou organizáciou (n = %d)" % nh("orná pôda"), fill_sym("#f7e59a", "#555555", 0.3)),
                               ("TTP", "trvalé trávne porasty (n = %d honov%s)" % (nh("TTP"), remnants), fill_sym("#b5d98a", "#555555", 0.3)),
                               ("sady a záhrady", "sady a záhrady (n = %d)" % nh("sady a záhrady"), fill_sym("#e7a6c6", "#555555", 0.3)),
                               ("ostatné", "ostatné plochy", fill_sym("#e6e6e6", "#555555", 0.3))] if c[0] in used])
    label(h, "kod || '\\n' || format_number(vymera_ha, 1) || ' ha'", 6, "#333333", True)
    add_if(s, h)
    nd = vlayer("vm1_raw", "Lesy a plošná NDV", "kod IN (5,6,8)"); single(nd, fill_sym("#2f8a3a", "#2f8a3a", 0.1)); s.add(nd)
    ttp = [f for f in hl if f["kod"].startswith("Hon ") and f["funkcia"] == "TTP"]
    conv = [f for f in ttp if (f["dovod"] or "").startswith("zatrávnenie")]
    notes = [summary.description()]
    if summary.count:
        svah = f'{100 * VZ("ttp_podiel_svahy_12", 0.5):g}'.replace(".", ",")
        zosuv = f'{100 * VZ("ttp_podiel_zosuvy", 0.3):g}'.replace(".", ",")
        notes.extend([
            "Počet honov TTP je %d (%.0f ha), z toho %d na zatrávnenie ornej pôdy." % (len(ttp), sum(f["vymera_ha"] for f in ttp), len(conv)),
            f"Zatrávnenie pri TPK T, podiele svahov nad 12° ≥ {svah} % alebo zosuvov ≥ {zosuv} %.",
            "Orná pôda TPK O1 sa ponecháva. Dôvody sú v stĺpci „dôvod funkcie“ v tabuľke honov."])
    s.notes = NOTE("VZFU-1", notes)
    if nz: s.notes.append(summary.remnant_note())
    s.notes.append("Tabuľky: tabulky/VZFU_hony.csv, VZFU_bilancia_SZO.csv, VZFU_bilancia_druhov.csv.")
    s.source = "Vlastný návrh VZFU; podklady VM 3 (MÚSES), C_UM-1 až C_UM-5a, ZBGIS © ÚGKK SR, NPPC–VÚPOP."
    if os.environ.get("KP_COMPLETE_VUPOP") == "1":
        s.source = "Pracovný návrh s pôvodnými hranicami honov. VM 3, C_UM-1 až C_UM-5a, ZBGIS © ÚGKK SR, NPPC–VÚPOP."
    s.render("x")

# ================================================================== copies with new numbers
COPIES = {"A1": ("A_UM-1", A, "A_UM_1_sirsie_vztahy", M.bum1), "A2": ("A_UM-2", A, "A_UM_2_BPEJ_HPJ", M.bum4a),
          "A3c": ("A_UM-3c", A, "A_UM_3c_sklon_reliefu", M.bum3a), "A3d": ("A_UM-3d", A, "A_UM_3d_dlzka_svahu", M.bum3b),
          "A4": ("A_UM-4", A, "A_UM_4_sucasne_vyuzitie_uzemia", M.vm1), "A8a": ("A_UM-8a", A, "A_UM_8a_vodna_erozia", M.bum4b),
          "A8b": ("A_UM-8b", A, "A_UM_8b_veterna_erozia", M.bum4c), "C4": ("C_UM-4", C, "C_UM_4_navrh_MUSES", M.vm3)}
def copy(key):
    code, part, fname, fn = COPIES[key]
    ovr(code, part, fname); fn()

def geol():
    ovr("k časti A", A, "A_doplnkova_mapa_geologicke_pomery", kind="Doplnková mapa"); M.bum2()

MAPS = {"A3a": a3a, "A3b": a3b, "A5a": a5a, "A5b": a5b, "A6a": a6a, "A6b": a6b, "A7": a7, "A9": a9, "A10": a10, "A11": a11,
        "C1": c1, "C1a": lambda: a7("C_UM-1a", C, "C_UM_1a_prieskum_dopravnych_pomerov"), "C2a": c2a,
        "C3a": lambda: a9("C_UM-3a", C, "C_UM_3a_prieskum_a_navrh_vodohospodarskych_pomerov", True),
        "C4a": lambda: a10("C_UM-4a", C, "C_UM_4a_ekologicke_a_krajinotvorne_pomery"), "C5a": c5a, "VYS": vysledna, "AG": geol}
for k_ in COPIES: MAPS[k_] = (lambda kk: (lambda: copy(kk)))(k_)
if __name__ == "__main__":
    from partial_catalog import FRESH_VZFU_KEYS, automatic_partial

    default_keys = FRESH_VZFU_KEYS if automatic_partial(WITHOUT_VUPOP) else MAPS.keys()
    failed = []
    keys = sys.argv[1:] or default_keys
    for index, a in enumerate(keys, 1):
        if os.environ.get("MUSES_PROJECT_LAYOUTS") == "1":
            print(f"[mapy] VZFU · {index}/{len(keys)} · {a}", flush=True)
        try:
            MAPS[a]()
        except Exception:
            import traceback; traceback.print_exc(); print("FAILED", a); failed.append(a)
        layout.clear_sheet_overrides()
    if failed:   # run.py must see that sheets are missing (before 12/2026 this exited 0)
        print("FAILED sheets:", " ".join(failed)); sys.exit(1)
