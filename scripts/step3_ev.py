# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Evidenčné listy prvkov MÚSES z prekrytia VM 1, BPEJ, TPK, PPV a geológie: tabulky/ev.json, el.txt.
import csv, json, collections
from common import *

obv = next(gpkg_layer("obvod").getFeatures()).geometry()
with open(os.path.join(ROOT, "data", "vm1_classes.csv"), encoding="utf8") as file:
    NAMES = {int(r[0]): r[1] for r in csv.reader(file)}
NAMES.update({4: "Sídelná a úžitková zeleň", 13: "Skládka, devastovaná plocha", 14: "Cintorín"})
with open(os.path.join(ROOT, "data", "ppv_classes.json"), encoding="utf8") as file:
    PPVN = {k: v[0] for k, v in json.load(file).items()}
_rules = ppv_rules()
DREV = {r["kod"]: r.get("dreviny", "pôvodné dreviny podľa PPV") for r in _rules}
PPV_NIVA = next((r["kod"] for r in _rules if r["pravidlo"] == "niva"), _rules[0]["kod"])      # trees along streams
PPV_ZVYSOK = next((r["kod"] for r in _rules if r["pravidlo"] == "ostatne"), _rules[-1]["kod"])
vm1 = [(f["kod"], f.geometry()) for f in gpkg_layer("vm1").getFeatures()]
bp = [] if WITHOUT_VUPOP else [(f["BPEJ"], f["TPK"], str(f["Skupina"]), f.geometry())
                              for f in gpkg_layer("bpej").getFeatures() if f.geometry().intersects(obv)]
ppv = [(f["kod"], f.geometry()) for f in gpkg_layer("ppv").getFeatures()]
geo = [(f["in_tl"], f["popis"], f.geometry()) for f in gpkg_layer("geologia50").getFeatures() if f.geometry().intersects(obv)]
_r6 = list(gpkg_layer("r6_navrh").getFeatures())
r6 = _r6[0].geometry() if _r6 else None
NREF = cfg("navrhovana_cesta.ref", "")
RUSES = cfg("ruses.skratka", "RÚSES")
ops = {f["kod"]: f.geometry() for f in gpkg_layer("opatrenia").getFeatures()}
ipn = QgsGeometry.unaryUnion([f.geometry() for f in gpkg_layer("interakcne").getFeatures() if f["stav"] != "existujúci"])

def nullable_attribute(feature, name):
    value = feature[name]
    is_null = getattr(value, "isNull", None)
    return None if value is None or (callable(is_null) and is_null()) else value

els = [(f["kod"], f["nazov"], f["stav"], None, None, f["popis"], f.geometry()) for f in gpkg_layer("biocentra").getFeatures()] + \
      [(f["kod"], f["nazov"], f["stav"], nullable_attribute(f, "dlzka_m"),
        nullable_attribute(f, "sirka_m"), "", f.geometry()) for f in gpkg_layer("biokoridory").getFeatures()]
def comp(g, items):
    c = collections.Counter()
    for k, gg in items:
        if gg.intersects(g): c[k] += gg.intersection(g).area() / 1e4
    return c
res = {}
arable = QgsGeometry.unaryUnion([gg for k, gg in vm1 if k == 1])
for kod, nm, st, dl, sir, popis, g in els:
    g = g.intersection(obv)
    vm = comp(g, vm1)
    b = collections.Counter(); tp = collections.Counter(); sk = collections.Counter()
    for code, t, s, gg in bp:
        if gg.intersects(g):
            a = gg.intersection(g).area() / 1e4; b[(code, s)] += a; tp[t] += a; sk[s] += a
    pv = comp(g, ppv)
    gl = collections.Counter()
    for t, p, gg in geo:
        if gg.intersects(g):
            desc = p.split(":", 1)[0] if isinstance(p, str) and p.strip() else "bez popisu"
            gl[(t, desc)] += gg.intersection(g).area() / 1e4
    nb = [k2 for k2, _, _, _, _, _, g2 in els if k2 != kod and g2.distance(g) < 60]
    c = g.pointOnSurface().asPoint()
    ar_adj = 0 if arable.isEmpty() else g.buffer(15, 2).difference(g).intersection(arable).area() / 1e4
    res[kod] = dict(nazov=nm, stav=st, dlzka=dl, sirka=sir, popis=popis, area=g.area() / 1e4, Y=-c.x(), X=-c.y(),
                    vm={NAMES.get(k, str(k)): round(v, 2) for k, v in vm.most_common()},
                    bpej={"%s|%s" % k: round(v, 2) for k, v in b.most_common()}, tpk={k: round(v, 2) for k, v in tp.most_common()},
                    ppv={k: round(v, 2) for k, v in pv.most_common()}, geo={"%s|%s" % k: round(v, 2) for k, v in gl.most_common()},
                    vazby=nb, r6_m=round(r6.distance(g)) if r6 else 99999, arable_edge_ha=round(ar_adj, 2),
                    zosuv_ha=round(g.intersection(ops["OP 4"]).area() / 1e4, 2) if "OP 4" in ops else 0,
                    ip_ha=round(g.buffer(50, 2).intersection(ipn).area() / 1e4, 2))
if WITHOUT_VUPOP:
    for record in res.values():
        record.update(bpej=None, tpk=None, mode="without-vupop")
with open(os.path.join(ROOT, "tabulky", "ev.json"), "w", encoding="utf8") as file:
    json.dump(res, file, ensure_ascii=False, indent=1)

# ---------------------------------------------------------------- evidenčné listy el.txt
f = lambda x, n=2: f"{x:,.{n}f}".replace(",", " ").replace(".", ",")
KAT = {"MBc": "miestne biocentrum (MBc)", "MBk": "miestny biokoridor (MBk), hydrický", "RBk": "regionálny biokoridor (RBk), hydrický"}
KAT.update(cfg("evidencne_listy.kategorie") or {})
# hand-written texts for RÚSES elements: sites/*.yaml evidencne_listy.texty.<kód>: [charakteristika, ohrozenia, opatrenia, väzby]
MANUAL = {k: tuple(v) for k, v in (cfg("evidencne_listy.texty") or {}).items()}
def auto(kod, e):
    v = e["vm"]; tot = sum(v.values())
    les = v.get("Lesné pozemky", 0) + v.get("NDV plošná (krovinaté a stromové porasty)", 0)
    ppv0 = max(e["ppv"], key=e["ppv"].get) if e["ppv"] else PPV_ZVYSOK
    g0 = max(e["geo"], key=e["geo"].get).split("|")[1] if e["geo"] else ""
    if kod.startswith("MBc"):
        ch = "%s v lokalite %s (les a NDV %s %% plochy); podložie: %s; PPV: %s" % (
            ("lesný porast" if e["area"] > 20 else "lesík") + (" na vápencovom bradle" if "bradle" in e["popis"] else " a NDV"), e["nazov"], f(100 * les / tot, 0), g0, PPVN.get(ppv0, ppv0))
        oh = []
        if e["area"] < 3.05 and "rozšírenie" in e["stav"]: oh.append("malá výmera pôvodného porastu (pod 3 ha)")
        if e["arable_edge_ha"] > 0.05: oh.append("orná pôda priamo na okraji porastu bez ochranného lemu")
        if e["r6_m"] == 0: oh.append("prvok pretína navrhovaná %s – záber a fragmentácia, potrebný ekodukt alebo priepust pre živočíchy" % NREF)
        elif e["r6_m"] < 300: oh.append("navrhovaná %s vo vzdialenosti %d m" % (NREF, e["r6_m"]))
        if e["zosuv_ha"] > 0.1: oh.append("zosuvné územie (%s ha)" % f(e["zosuv_ha"], 1))
        oh.append("invázne druhy a sukcesia na lemoch – overiť terénnym prieskumom")
        op = []
        if "rozšírenie" in e["stav"]: op.append("rozšírenie na min. 3 ha výsadbou na priľahlej TTP alebo ornej pôde")
        op.append("dosadba drevín podľa PPV (%s)" % DREV.get(ppv0, DREV[PPV_ZVYSOK]))
        if e["arable_edge_ha"] > 0.05: op.append("trávnatý lem š. 10 m na styku s ornou pôdou")
        op.append("ponechať odumreté drevo, odstraňovať invázne druhy")
        return ch, "; ".join(oh), "; ".join(op)
    # MBk
    # TODO (FIX-3.8): generate description from channel type and elevation instead of hardcoded "podhorský potok"
    return ("%s – potok s brehovými porastmi v doline (%s), dĺžka v obvode %s km" % (e["nazov"], "; ".join(list(v)[:3]), f((e["dlzka"] or 0) / 1000, 2)),
            "chýbajúce brehové porasty na úsekoch, splachy z ornej pôdy a TTP, priepusty pod cestami",
            "doplnenie brehových porastov (%s), ochranný pás bez orby š. 10 m, zachovať prirodzené koryto" % DREV[PPV_NIVA])
out = ["# !Príloha č. 1: Evidenčné listy prvkov MÚSES",
       "Evidenčné listy sú vyplnené z údajov projektu (GIS). Výmery a zloženie sú vypočítané v S-JTSK prekrytím prvku s vrstvami VM 1, BPEJ, PPV "
       "a geologickej mapy; malé rozdiely oproti tabuľke bilancie sú dôsledkom orezania na obvod. Položky, ktoré vyžadujú terénny prieskum, sú označené „terénny prieskum“."]
if WITHOUT_VUPOP:
    out[1] = ("Pracovná verzia bez VÚPOP. Výmery v S-JTSK vychádzajú zo ZBGIS, OSM, PPV a geologickej mapy. "
              "Kategórie pôdy a ochrana pôdy sa neposudzovali.")
for kod, e in res.items():
    kat = KAT.get(kod, KAT.get(kod.split()[0], ""))
    rozm = f"{f(e['area'])} ha" if kod.startswith("MBc") else (
        f"dĺžka v obvode {f((e['dlzka'] or 0) / 1000, 2)} km, šírka {f(e['sirka'], 0)} m, výmera {f(e['area'])} ha" if e["sirka"] else
        f"výmera v obvode {f(e['area'])} ha (lesný komplex), dĺžka cca {f((e['dlzka'] or 0) / 1000, 1)} km")
    tot = sum(e["vm"].values())
    pc = lambda x: "< 1" if x < 0.5 else f(x, 0)
    vm = "; ".join(f"{n} {f(v)} ha ({pc(100 * v / tot)} %)" for n, v in e["vm"].items() if v >= 0.05)
    if WITHOUT_VUPOP:
        soil = tpk = "nehodnotené, bez údajov VÚPOP"
    else:
        bps = [(k.split("|"), v) for k, v in e["bpej"].items() if v >= 0.05]
        nob = e["area"] - sum(e["bpej"].values())
        bt = "; ".join([f"bez BPEJ (nepoľnohospodárska pôda) {f(nob)} ha"] * (nob >= 0.05) + [f"{c} (sk. {s}) {f(v)} ha" for (c, s), v in bps])
        prot = sum(v for k, v in e["bpej"].items() if k.split("|")[1] in "1234")
        soil = f"{bt}; z toho chránená pôda sk. 1 – 4: {f(prot)} ha"
        tpk = "; ".join(f"{t} {f(v)} ha" for t, v in e["tpk"].items() if v >= 0.05) or "–"
    pt = sum(e["ppv"].values())
    ppv_s = "; ".join(f"{p} – {PPVN.get(p, p)} ({pc(100 * v / pt)} %)" for p, v in e["ppv"].items() if v >= 0.05)
    ch, oh, op = MANUAL[kod][:3] if kod in MANUAL else auto(kod, e)
    vaz = ", ".join(e["vazby"]) or "–"
    if kod in MANUAL: vaz = MANUAL[kod][3] + ("; v obvode: " + vaz if vaz != "–" else "")
    out += [f"SUB|Evidenčný list {kod} – {e['nazov']}", f"TAB|Evidenčný list prvku MÚSES {kod}", "|Položka|Údaj|",
            f"|Kód prvku|{kod}|", f"|Názov|{e['nazov']}|", f"|Kategória a význam|{kat}|", f"|Stav a funkčnosť|{e['stav']}|",
            "|Katastrálne územie|%s (%s), okres %s|" % (KU["nazov"], KU["kod"], KU["okres"]),
            f"|Poloha (bod v prvku, S-JTSK)|Y = {f(e['Y'], 0)} m, X = {f(e['X'], 0)} m|",
            f"|Rozmery|{rozm}|", f"|Zloženie podľa SKŠ (VM 1)|{vm}|",
            f"|BPEJ (skupina kvality)|{soil}|",
            f"|Typologicko-produkčné kategórie|{tpk}|", f"|Potenciálna prirodzená vegetácia|{ppv_s}|",
            f"|Charakteristika|{ch}|", "|Druhové zloženie, invázne druhy|terénny prieskum|",
            f"|Ohrozenia a stresové faktory|{oh}|", f"|Navrhované opatrenia|{op}|", f"|Väzby na iné prvky ÚSES|{vaz}|",
            "|Zdroj údajov|VM 1 a VM 3 (vlastné spracovanie), " + ("" if WITHOUT_VUPOP else "BPEJ (NPPC–VÚPOP), ") +
            "GM SR 1 : 50 000 (ŠGÚDŠ)%s, OSM / ZM SR (názvy)|" %
            (", " + cfg("ruses.nazov") if cfg("ruses.nazov") else ""),
            "|Dátum spracovania|%s, %s|" % (cfg("datum_text", ""), cfg("evidencne_listy.autor", cfg("autor", ""))), "SRC|Zdroj: vlastné spracovanie (%s)" % cfg("rok", "")]
with open(os.path.join(ROOT, "tabulky", "el.txt"), "w", encoding="utf-8") as file:
    file.write("\n".join(out) + "\n")
print(len(res), "listov;", len(out), "riadkov")
for k, e in res.items(): print(k, e["nazov"], round(e["area"], 2), e["vazby"], "navrhovaná cesta", e["r6_m"])
