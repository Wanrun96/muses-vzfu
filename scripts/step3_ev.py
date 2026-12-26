# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Evidenčné listy prvkov MÚSES z prekrytia VM 1, BPEJ, TPK, PPV a geológie: tabulky/ev.json, el.txt.
import csv, json, collections
from common import *
from muses_records import render_records

obv = next(gpkg_layer("obvod").getFeatures()).geometry()
with open(os.path.join(ROOT, "data", "vm1_classes.csv"), encoding="utf8") as file:
    NAMES = {int(r[0]): r[1] for r in csv.reader(file)}
NAMES.update({4: "Sídelná a úžitková zeleň", 13: "Skládka, devastovaná plocha", 14: "Cintorín"})
with open(os.path.join(ROOT, "data", "ppv_classes.json"), encoding="utf8") as file:
    PPVN = {k: v[0] for k, v in json.load(file).items()}
vm1 = [(f["kod"], f.geometry()) for f in gpkg_layer("vm1").getFeatures()]
bp = [] if WITHOUT_VUPOP else [(f["BPEJ"], f["TPK"], str(f["Skupina"]), f.geometry())
                              for f in gpkg_layer("bpej").getFeatures() if f.geometry().intersects(obv)]
ppv = [(f["kod"], f.geometry()) for f in gpkg_layer("ppv").getFeatures()]
geo = [(f["in_tl"], f["popis"], f.geometry()) for f in gpkg_layer("geologia50").getFeatures() if f.geometry().intersects(obv)]
_r6 = list(gpkg_layer("r6_navrh").getFeatures())
r6 = _r6[0].geometry() if _r6 else None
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
out = render_records(res, SITE, PPVN, ppv_rules(), NAMES, WITHOUT_VUPOP)
with open(os.path.join(ROOT, "tabulky", "el.txt"), "w", encoding="utf-8") as file:
    file.write("\n".join(out) + "\n")
print(len(res), "listov;", len(out), "riadkov")
for k, e in res.items(): print(k, e["nazov"], round(e["area"], 2), e["vazby"], "navrhovaná cesta", e["r6_m"])
