# Derived layers and tables for VZFU (Všeobecné zásady funkčného usporiadania územia)
import csv, math, time
T0 = time.time()
def tick(m): print("[%5.0f s] %s" % (time.time() - T0, m), flush=True)
import numpy as np
from osgeo import gdal
from common import *

V = lambda k, d=None: cfg("vzfu." + k, d)
HON_MAX = V("hon_max_ha", 60) * 1e4      # largest hon; bigger ones are split by a new VPC
HON_MIN = V("hon_min_ha", 8) * 1e4       # remnants below are joined to a neighbour
TTP_SVAH = V("ttp_podiel_svahy_12", 0.5)  # arable hon -> TTP when this share lies on slopes > 12°
TTP_ZOSUV = V("ttp_podiel_zosuvy", 0.3)   # ... or this share on landslides (OP 4)
obv = next(gpkg_layer("obvod").getFeatures()).geometry()
ZB = ZBGIS_GPKG

def mem(geom, name, fields):
    return QgsVectorLayer("%s?crs=EPSG:5514&%s" % (geom, "&".join("field=%s:%s" % f for f in fields)), name, "memory")

def addf(l, g, attrs):
    if l.geometryType() == Qgis.GeometryType.Polygon and g.type() != Qgis.GeometryType.Polygon:
        ps = [p for p in g.asGeometryCollection() if p.type() == Qgis.GeometryType.Polygon]
        if not ps: return
        g = QgsGeometry.unaryUnion(ps)
    if l.geometryType() == Qgis.GeometryType.Line and g.type() != Qgis.GeometryType.Line:
        ps = [p for p in g.asGeometryCollection() if p.type() == Qgis.GeometryType.Line]
        if not ps: return
        g = QgsGeometry.unaryUnion(ps)
    if l.wkbType() == Qgis.WkbType.Polygon and g.isMultipart():
        for p in g.asGeometryCollection(): addf(l, p, attrs)
        return
    f = QgsFeature(l.fields()); f.setGeometry(g); f.setAttributes(attrs); l.dataProvider().addFeatures([f])

def U(geoms):
    geoms = [g for g in geoms if g is not None and not g.isEmpty()]
    return QgsGeometry.unaryUnion(geoms) if geoms else QgsGeometry()

def vm(*codes):
    return U([f.geometry() for f in gpkg_layer("vm1_raw").getFeatures() if f["kod"] in codes])

def zb(name):
    return U([f.geometry() for f in QgsVectorLayer(ZB + "|layername=" + name, name, "ogr").getFeatures()])

def parts(g):
    return [p for p in g.asGeometryCollection() if not p.isEmpty()] if not g.isEmpty() else []

def wcsv(name, header, rows):
    with open(os.path.join(TAB, name), "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";"); w.writerow(header); w.writerows(rows)

# ------------------------------------------------------------ rasters: DMR in Bpv (aspect classes: prep2.py)
BPV_OFFSET = bpv_offset()     # ETRS89 ellipsoidal -> Bpv (sites/*.yaml or step 'bpv')
dmr10 = os.path.join(RAST, "dmr_10m.tif")
bpv = os.path.join(RAST, "dmr_bpv_10m.tif")
asp_cls = os.path.join(RAST, "expozicia_10m.tif")
ds = gdal.Open(dmr10); a = ds.GetRasterBand(1).ReadAsArray().astype("float32"); nd = ds.GetRasterBand(1).GetNoDataValue()
out = np.where(a == nd, -9999, a - BPV_OFFSET).astype("float32")
drv = gdal.GetDriverByName("GTiff")
o = drv.Create(bpv, ds.RasterXSize, ds.RasterYSize, 1, gdal.GDT_Float32); o.SetGeoTransform(ds.GetGeoTransform()); o.SetProjection(ds.GetProjection())
o.GetRasterBand(1).SetNoDataValue(-9999); o.GetRasterBand(1).WriteArray(out); o = None
def rarr(p):
    d = gdal.Open(p); return d.GetRasterBand(1).ReadAsArray()
for p in (bpv, asp_cls):
    c = p.replace(".tif", "_clip.tif")
    if os.path.exists(c): os.remove(c)
    processing.run("gdal:cliprasterbymasklayer", {"INPUT": p, "MASK": gpkg_layer("obvod"), "NODATA": 255 if p == asp_cls else -9999,
                                                 "CROP_TO_CUTLINE": True, "KEEP_RESOLUTION": True, "OUTPUT": c})
v = rarr(bpv.replace(".tif", "_clip.tif")); v = v[v > -9000]
print("Bpv min/p2/median/p98/max", [round(float(x), 2) for x in (v.min(), np.percentile(v, 2), np.median(v), np.percentile(v, 98), v.max())])
c = rarr(asp_cls.replace(".tif", "_clip.tif")); c = c[c != 255]
print("aspect share rovina %", round(100 * (c == 0).mean(), 1))

# ------------------------------------------------------------ soils: TPK, protected soils
# zákon 220/2004 v znení 82/2025: chránená = BPEJ 1. – 4. skupiny kvality (atribút Skupina, VÚPOP – overiť v NV SR 58/2013)
bp = processing.run("native:clip", {"INPUT": gpkg_layer("bpej"), "OVERLAY": gpkg_layer("obvod"), "OUTPUT": "memory:"})["OUTPUT"]
bo = mem("MultiPolygon", "bpej_obvod", [("BPEJ", "string"), ("TPK", "string"), ("Skupina", "int"), ("chranena", "int"), ("vymera_ha", "double")])
for f in bp.getFeatures():
    addf(bo, f.geometry(), [f["BPEJ"], f["TPK"], f["Skupina"], int((f["Skupina"] or 99) <= 4), f.geometry().area() / 1e4])
save(bo, "bpej_obvod")
agri = U([f.geometry() for f in bo.getFeatures()])
nonagri = obv.difference(agri)
na = mem("MultiPolygon", "nepolnohosp", [("vymera_ha", "double")]); addf(na, nonagri, [nonagri.area() / 1e4]); save(na, "nepolnohosp")
tpk = {}
for f in bo.getFeatures(): tpk[f["TPK"]] = tpk.get(f["TPK"], 0) + f["vymera_ha"]
wcsv("A_UM5a_TPK_vymery.csv", ["TPK", "výmera (ha)", "podiel z obvodu (%)"],
     [[k, round(v, 2), round(100 * v / (obv.area() / 1e4), 1)] for k, v in sorted(tpk.items())] +
     [["nepoľnohospodárske plochy", round(nonagri.area() / 1e4, 2), round(100 * nonagri.area() / obv.area(), 1)]])
ch = sum(f["vymera_ha"] for f in bo.getFeatures() if f["chranena"])
print("TPK", {k: round(v, 1) for k, v in tpk.items()}, "nonagri", round(nonagri.area() / 1e4, 1), "chranena ha", round(ch, 1))

# ------------------------------------------------------------ water: streams, canals, riparian land
# vodohospodársky významné toky (vzfu.vvt_toky) and named small streams (vzfu.drobne_toky); default: rivers / other named streams (OSM)
_wl = [f for f in gpkg_layer("osm_water_l").getFeatures() if f.geometry().intersects(obv.buffer(20, 2))]
VVT = V("vvt_toky") or sorted(set(f["name"] for f in _wl if f["name"] and f["type"] == "river"))
DROB = V("drobne_toky") or sorted(set(f["name"] for f in _wl if f["name"] and f["name"] not in VVT and f["type"] in ("stream", "canal")))
VVT_N = ", ".join(VVT) or "vodohospodársky významný tok"
DROB_N = V("drobne_toky_nazov") or (" a ".join(DROB) if len(DROB) < 3 else ", ".join(DROB[:-1]) + " a " + DROB[-1])
scv = U([f.geometry() for f in gpkg_layer("osm_water_l").getFeatures() if f["name"] in VVT])
tep = U([f.geometry() for f in gpkg_layer("osm_water_l").getFeatures() if f["name"] in DROB])
wpoly = vm(9, 10)
kan = mem("MultiPolygon", "kanaly", [("nazov", "string"), ("typ", "string"), ("spravca", "string"), ("vymera_ha", "double")])
tok, ostatne = [], []
for p in parts(wpoly):
    if not scv.isEmpty() and p.distance(scv) < 15: tok.append(p)
    else: ostatne.append(p)
tok = U(tok); ostatne = U(ostatne)
tep_p = U([p for p in parts(ostatne) if not tep.isEmpty() and p.distance(tep) < 10])
kan_p = ostatne.difference(tep_p) if not tep_p.isEmpty() else ostatne
if not tok.isEmpty():
    addf(kan, tok.intersection(obv), [VVT_N, "vodohospodársky významný tok", V("vvt_spravca", "SVP, š. p. (overiť správcu)"), tok.intersection(obv).area() / 1e4])
if not tep_p.isEmpty():
    addf(kan, tep_p.intersection(obv), [DROB_N, "drobný vodný tok", V("drobne_spravca", "SVP, š. p. (overiť správcu)"), tep_p.intersection(obv).area() / 1e4])
addf(kan, kan_p.intersection(obv), ["", "ostatné drobné toky, rigoly a vodné plochy", "SVP, š. p. / vlastník", kan_p.intersection(obv).area() / 1e4])
save(kan, "kanaly")

# ------------------------------------------------------------ roads – present state
rd = [f for f in gpkg_layer("osm_roads").getFeatures() if f.geometry().intersects(obv)]
# road categories (OSM highway=*) -> names used in the maps and tables (vzfu.cesty in sites/*.yaml, e.g. primary: "cesta I/49")
KAT = V("cesty") or {"primary": "cesty I. triedy", "secondary": "cesty II. triedy", "tertiary": "cesty III. triedy",
                     "residential": "miestna komunikácia", "track": "poľná a lesná cesta", "service": "obslužná cesta"}
POV = {"primary": "spevnená (asfalt)", "secondary": "spevnená (asfalt)", "tertiary": "spevnená (asfalt)", "residential": "spevnená (asfalt)",
       "track": "nespevnená (zemná, štrková)", "service": "spevnená", "unclassified": "spevnená (asfalt)"}
cs = mem("MultiLineString", "cesty_sucasne", [("typ", "string"), ("kat", "string"), ("povrch", "string"), ("dlzka_m", "double")])
for t in KAT:
    g = U([f.geometry() for f in rd if f["type"] == t]).intersection(obv)
    if g.isEmpty(): continue
    g = g.mergeLines()
    for p in parts(g):
        if p.length() > 5: addf(cs, p, [t, KAT[t], POV[t], p.length()])
save(cs, "cesty_sucasne")
L = {}
for f in cs.getFeatures(): L[f["kat"]] = L.get(f["kat"], 0) + f["dlzka_m"]
wcsv("A_UM7_dlzky_ciest.csv", ["kategória", "povrch (odhad)", "dĺžka v obvode (km)"],
     [[k, POV.get(t, ""), round(L.get(k, 0) / 1000, 2)] for t, k in KAT.items()])
print("roads km", {k: round(v / 1000, 2) for k, v in L.items()})

# bridges / culverts = road x water crossings
water_any = wpoly.combine(U([f.geometry() for f in gpkg_layer("osm_water_l").getFeatures() if f.geometry().intersects(obv)]).buffer(2, 2))
allroads = U([f.geometry() for f in cs.getFeatures()])
mp = mem("Point", "mosty_priepusty", [("typ", "string")])
pts = []
for p in parts(allroads.intersection(water_any)):
    c = p.centroid()
    if any(c.distance(q) < 25 for q in pts): continue
    pts.append(c)
    addf(mp, c, ["most" if not scv.isEmpty() and c.distance(scv) < 20 else "priepust"])
save(mp, "mosty_priepusty")
print("crossings", mp.featureCount())

# ------------------------------------------------------------ technical protection zones
op = mem("MultiPolygon", "ochranne_pasma", [("kat", "string"), ("vymera_ha", "double")])
r561 = U([f.geometry() for f in cs.getFeatures() if f["typ"] == "primary"])
r2 = U([f.geometry() for f in cs.getFeatures() if f["typ"] == "secondary"])
r3 = U([f.geometry() for f in cs.getFeatures() if f["typ"] == "tertiary"])
el = zb("el_vedenie").intersection(obv.buffer(50, 2))
# VVN 110 kV lines: OSM power=line with voltage 110000, or the OSM ways listed in vzfu.vvn_osm_id (check in OSM)
_ids = [str(x) for x in (V("vvn_osm_id") or [])]
vvn = U([f.geometry() for f in gpkg_layer("osm_power").getFeatures()
         if (str(f["osm_id"]) in _ids if _ids else "110000" in (f["type"] or ""))]).intersection(obv.buffer(50, 2))
print("VVN 110 kV in obvod m", round(vvn.intersection(obv).length()) if not vvn.isEmpty() else 0)
E = QgsGeometry()
def minus(a, b):
    return a if b.isEmpty() or a.isEmpty() else a.difference(b)
K1 = KAT.get("primary", "cesty I. triedy")
K1 = K1.replace("cesta ", "cesty ", 1) if K1.startswith("cesta ") else K1          # "cesta I/49" -> "ochranné pásmo cesty I/49"
zones = [("ochranné pásmo %s mimo zastavaného územia (50 m od osi)" % K1, r561.buffer(50, 4) if not r561.isEmpty() else E),
         ("ochranné pásmo ciest II. triedy mimo zastavaného územia (25 m od osi)", r2.buffer(25, 4) if not r2.isEmpty() else E),
         ("ochranné pásmo ciest III. triedy mimo zastavaného územia (20 m od osi)", r3.buffer(20, 4) if not r3.isEmpty() else E),
         ("ochranné pásmo vonkajšieho vedenia VN (10 m od krajného vodiča)", minus(el.buffer(11, 2), vvn.buffer(40, 2) if not vvn.isEmpty() else E) if not el.isEmpty() else E),
         ("ochranné pásmo vedenia VVN 110 kV (15 m od krajného vodiča, cca 20 m od osi)", vvn.buffer(20, 2) if not vvn.isEmpty() else E),
         ("pobrežné pozemky vodohospodársky významného toku %s (10 m)" % VVT_N, tok.buffer(10, 4).difference(tok) if not tok.isEmpty() else E),
         ("pobrežné pozemky drobných vodných tokov (5 m)", minus(ostatne.buffer(5, 4).difference(ostatne), tok.buffer(10, 4) if not tok.isEmpty() else E) if not ostatne.isEmpty() else E)]
for kat, g in zones:
    if g.isEmpty(): continue
    g = g.intersection(obv)
    if not g.isEmpty(): addf(op, g, [kat, g.area() / 1e4])
save(op, "ochranne_pasma")
elv = mem("MultiPolygon", "el_vedenie_obvod", [("v", "int")]); addf(elv, el.buffer(1.5, 2), [1]); save(elv, "el_vedenie_obvod")
print("protection zones", [(f["kat"][:30], round(f["vymera_ha"], 1)) for f in op.getFeatures()])

# ------------------------------------------------------------ road network proposal (C_UM-1)
osi = list(gpkg_layer("ip_osi").getFeatures())
wb_axes = U([f.geometry() for f in osi if f["stav"] == "navrhovaný"])          # contour strips (IP)
blok_axes = [f.geometry() for f in osi if f["stav"] == "navrhovaný"]
cn = mem("MultiLineString", "cesty_navrh", [("kod", "string"), ("kat", "string"), ("stav", "string"), ("kategoria", "string"),
                                            ("sirka_m", "double"), ("sirka_poz_m", "double"), ("dlzka_m", "double")])
# width of the road land (pozemok cesty = koruna + krajnice, priekopy/zasakovacie pásy)
POZ = {"HPC": 8.0, "VPC": 7.0, "prístupová": 5.0}
kept = []
def addroad(g, kat, stav, kateg, w, wp=None):
    if wp is None: wp = POZ.get(kat, w)
    for p in parts(g.intersection(obv)):
        if p.length() < 20: continue
        addf(cn, p, ["", kat, stav, kateg, w, wp, p.length()]); kept.append((kat, stav, p))
def az_line(p):
    v = p.asPolyline() if not p.isMultipart() else p.asMultiPolyline()[0]
    return math.degrees(math.atan2(v[-1].x() - v[0].x(), v[-1].y() - v[0].y())) % 180
# RBk / MBk along streams + riparian land: field roads stay unpaved there (no reconstruction)
# hydric biocorridors along named streams (they have a width; the forest complex has none)
rbk18 = U([f.geometry() for f in gpkg_layer("biokoridory").getFeatures() if f["sirka_m"] and not f["nazov"].startswith("bezmenný")])
riparian = U([tok.buffer(25, 4), rbk18.buffer(3, 2)])
for f in cs.getFeatures():
    if f["typ"] in ("primary", "secondary", "tertiary", "residential", "service"):
        addroad(f.geometry(), "existujúca", "ponechaná bez zmeny",
                {"primary": "C 11,5/80", "secondary": "C 9,5/70", "tertiary": "C 7,5/60", "residential": "MO", "service": "-"}[f["typ"]],
                {"primary": 11.5, "secondary": 9.5, "tertiary": 7.5, "residential": 6.0, "service": 3.5}[f["typ"]])
# forest roads stay outside the PPÚ road network (lesné cesty); field roads in open land are designed
forest = vm(5, 6).simplify(3).buffer(0, 2)
tick("forest ready")
public = U([f.geometry() for f in cs.getFeatures() if f["typ"] in ("primary", "secondary", "tertiary", "residential")]).buffer(30, 2)
tracks_all = [f.geometry() for f in cs.getFeatures() if f["typ"] == "track"]
fb5 = forest.buffer(5, 2)
for g in tracks_all:
    if g.intersection(fb5).length() > 0.7 * g.length():
        addroad(g, "lesná", "existujúca lesná cesta – mimo návrhu PPÚ", "-", 3.0, 3.0)
tracks = [p for g in tracks_all if g.intersection(fb5).length() <= 0.7 * g.length() for p in parts(g.difference(fb5)) if p.length() > 20]
tracks = sorted(tracks, key=lambda g: -g.length())
tick("tracks classified")
# HPC: the longest field roads that start at a public road (main access to the fields)
hpc_l = [g for g in tracks if g.length() >= 400 and g.intersects(public)][:3]
for g in hpc_l: addroad(g, "HPC", "existujúca – rekonštrukcia", "P 4,5/30", 4.5)
tracks = [g for g in tracks if not any(g.equals(h) for h in hpc_l)]
main_net = U(hpc_l).buffer(1, 2) if hpc_l else QgsGeometry()
for g in tracks:
    near = U([p for k_, s_, p in kept if k_ in ("HPC", "VPC")]).buffer(150, 2) if kept else QgsGeometry()
    dup = (not near.isEmpty()) and g.intersection(near).length() > 0.7 * g.length() and g.length() < 600
    if g.length() >= 400 and not dup:
        inn = g.intersection(riparian)
        if not inn.isEmpty() and inn.length() > 50:
            addroad(inn, "VPC", "existujúca – ponechaná nespevnená (biokoridor, pobrežné pozemky)", "P 4/30 – bez spevnenia", 4.0, 4.0)
            g = g.difference(riparian)
        addroad(g, "VPC", "existujúca – rekonštrukcia", "P 4/30", 4.0)
    elif dup:
        addroad(g, "zrušená", "navrhnutá na zrušenie", "-", 0.0)
    else:
        addroad(g, "prístupová", "existujúca – ponechaná", "P 3,5/30", 3.5)
# new VPC along contour strips (on the lower side of the strip, 10 m from its axis): only where a strip >= 300 m has no
# road within 250 m along most of its length; pruned below (access from one side of a hon is enough)
existing = U([p for k_, s_, p in kept if k_ not in ("zrušená", "lesná")])
skipped = 0
for a in sorted(blok_axes, key=lambda g: -g.length()):
    if a.length() < 300: continue
    if a.intersection(existing.buffer(250, 2)).length() > 0.6 * a.length(): skipped += 1; continue
    off = a.offsetCurve(-10, 4, Qgis.JoinStyle.Miter, 2)
    if off.isEmpty(): off = a
    addroad(off, "VPC", "navrhovaná – nová (pri protieróznom páse)", "P 4/30", 4.0)
    existing = existing.combine(off)
print("contour strips with an existing road nearby (no new VPC):", skipped)
# ------------------------------------------------------------ new hony (blocks); blocks > 60 ha are split by new VPC
musel = U([f.geometry() for f in gpkg_layer("biocentra").getFeatures()] + [f.geometry() for f in gpkg_layer("biokoridory").getFeatures()] +
          [f.geometry() for f in gpkg_layer("interakcne").getFeatures()] +
          [f.geometry() for f in gpkg_layer("opatrenia").getFeatures() if f["kod"] in ("OP 1", "OP 2", "OP 3", "OP 6")])
def extend(g, d=150):
    out = []
    for p in parts(g):
        v = p.asPolyline()
        if len(v) < 2: continue
        a, b = v[0], v[-1]; L = math.hypot(b.x() - a.x(), b.y() - a.y()) or 1
        ux, uy = (b.x() - a.x()) / L, (b.y() - a.y()) / L
        out.append(QgsGeometry.fromPolylineXY([QgsPointXY(a.x() - ux * d, a.y() - uy * d)] + v[1:-1] + [QgsPointXY(b.x() + ux * d, b.y() + uy * d)]))
    return U(out)
# windbreak axes extended to the neighbouring road / block edge (they end at LPIS block borders)
wb_ext = U([extend(f.geometry(), 30) for f in osi if f["stav"] == "navrhovaný"]).intersection(obv)
BLOCK = vm(5, 6, 11, 12).simplify(3).buffer(0.5, 2)
musel = musel.simplify(2).buffer(0, 2)
fixed_barrier = U([wb_ext.buffer(6, 2), musel, wpoly.simplify(2).buffer(0.5, 2), BLOCK]).intersection(obv.buffer(10, 2))
tick("fixed barrier ready")

def azimut(g):
    pts = [v for v in g.vertices()]
    xs = [p.x() for p in pts]; ys = [p.y() for p in pts]
    mx = sum(xs) / len(xs); my = sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs); syy = sum((y - my) ** 2 for y in ys); sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return (90 - math.degrees(0.5 * math.atan2(2 * sxy, sxx - syy))) % 180

removed, wb_only = set(), []   # pruned new roads; windbreaks that stay as hon boundary without a road
def make_hony(rm=None, wbo=None):
    rm = removed if rm is None else rm; wbo = wb_only if wbo is None else wbo
    barrier = U([f.geometry().buffer(max(f["sirka_poz_m"], 3) / 2, 2) for f in cn.getFeatures() if f["kat"] not in ("zrušená", "lesná") and f.id() not in rm] +
                [fixed_barrier] + [g.buffer(6, 2) for g in wbo])
    rest = obv.difference(barrier)
    return sorted([p for p in parts(rest) if p.area() > 5000], key=lambda p: (-round(p.centroid().asPoint().y() / 500), p.centroid().asPoint().x()))

tick("for it in range(10):")
for it in range(10):
    ps = make_hony()
    big = [p for p in ps if p.area() > HON_MAX]
    print("iteration", it, "hony", len(ps), "> 60 ha", [round(p.area() / 1e4) for p in big])
    if not big: break
    for p in big:
        # cut perpendicular to the long axis
        cut = (azimut(p) + 90) % 180
        c = p.pointOnSurface().asPoint(); d = 4000; r = math.radians(cut)
        n_parts = 2
        # parallel cuts dividing the hon into n_parts strips of similar area
        ox, oy = math.sin(r + math.pi / 2), math.cos(r + math.pi / 2)
        bb = p.boundingBox(); span = math.hypot(bb.width(), bb.height())
        best = []
        for k in range(1, n_parts):
            # bisection for offset giving k/n of the area on one side
            lo, hi = -span, span
            for _ in range(30):
                mid = (lo + hi) / 2
                cx, cy = c.x() + ox * mid, c.y() + oy * mid
                half = QgsGeometry.fromPolygonXY([[QgsPointXY(cx - d * math.sin(r), cy - d * math.cos(r)),
                                                   QgsPointXY(cx + d * math.sin(r), cy + d * math.cos(r)),
                                                   QgsPointXY(cx + d * math.sin(r) - ox * 2 * span, cy + d * math.cos(r) - oy * 2 * span),
                                                   QgsPointXY(cx - d * math.sin(r) - ox * 2 * span, cy - d * math.cos(r) - oy * 2 * span)]])
                frac = p.intersection(half).area() / p.area()
                if frac < k / n_parts: lo = mid
                else: hi = mid
            cx, cy = c.x() + ox * mid, c.y() + oy * mid
            line = QgsGeometry.fromPolylineXY([QgsPointXY(cx - d * math.sin(r), cy - d * math.cos(r)),
                                               QgsPointXY(cx + d * math.sin(r), cy + d * math.cos(r))]).intersection(p.buffer(3, 2))
            addroad(line, "VPC", "navrhovaná – nová (delenie honu)", "P 4/30", 4.0)

# pruning: a hon needs access from one side only -> a new VPC along a windbreak is dropped (the windbreak stays as the hon
# boundary) when every hon keeps >= 150 m of its boundary along a road and all hony stay <= 60 ha.
# Roads on protected soils (A_UM-5b) are tested first.
ch_g = U([f.geometry() for f in gpkg_layer("bpej_obvod").getFeatures() if f["chranena"] == 1])
def no_access(hs, rm):
    """area (ha) of hony >= 8 ha with < 150 m of boundary along a road"""
    rl = U([f.geometry() for f in cn.getFeatures() if f["kat"] not in ("zrušená", "lesná") and f.id() not in rm] + [public]).buffer(12, 2)
    return sum(p.area() for p in hs if p.area() >= HON_MIN and QgsGeometry(p.constGet().boundary()).intersection(rl).length() < 150) / 1e4
arable = vm(1).intersection(obv)
def far_ha(rm):
    net_ = U([f.geometry() for f in cn.getFeatures() if f["kat"] not in ("zrušená", "lesná") and f.id() not in rm])
    return arable.difference(net_.buffer(600, 4)).area() / 1e4
tick("base_far = far_ha(set())")
base_far = far_ha(set())
base_na = no_access(make_hony(), set())
print("hony without road access before pruning (ha):", round(base_na, 1))
cand = [f for f in cn.getFeatures() if f["stav"] == "navrhovaná – nová (pri protieróznom páse)"]
cand.sort(key=lambda f: (-f.geometry().buffer(3.5, 2).intersection(ch_g).area() / max(f.geometry().buffer(3.5, 2).area(), 1), -f["dlzka_m"]))
tick("pruning %d candidates" % len(cand))
for f in cand:
    tick("  candidate %d" % f.id())
    rm = removed | {f.id()}; wbo = wb_only
    if far_ha(rm) > base_far + 2.0: continue   # no field may end up > 600 m from a road
    hs = make_hony(rm, wbo)
    if max(p.area() for p in hs) <= HON_MAX and no_access(hs, rm) <= base_na + 0.5:
        removed.add(f.id()); wb_only[:] = wbo
print("pruned new VPC:", len(removed), "km", round(sum(f["dlzka_m"] for f in cn.getFeatures() if f.id() in removed) / 1000, 2),
      "of which windbreak kept without road:", len(wb_only))
tick("cn.dataProvider().deleteF")
cn.dataProvider().deleteFeatures(list(removed)); removed.clear()
# codes
n = {"HPC": 0, "VPC": 0, "prístupová": 0}
cn.startEditing()
for f in cn.getFeatures():
    if f["kat"] in n:
        n[f["kat"]] += 1; f["kod"] = "%s %d" % ({"HPC": "HPC", "VPC": "VPC", "prístupová": "PC"}[f["kat"]], n[f["kat"]]); cn.updateFeature(f)
cn.commitChanges()
save(cn, "cesty_navrh")
# passing places every 300 m on single-lane HPC/VPC
vy = mem("Point", "vyhybne", [("kod", "string")])
for f in cn.getFeatures():
    if f["kat"] not in ("HPC", "VPC") or f["dlzka_m"] < 450: continue
    d = 300.0
    while d < f["dlzka_m"] - 100:
        addf(vy, f.geometry().interpolate(d), [f["kod"]]); d += 300
save(vy, "vyhybne")
# access check: arable land farther than 600 m from any kept road
net = U([f.geometry() for f in cn.getFeatures() if f["kat"] not in ("zrušená", "lesná")])
far = vm(1).intersection(obv).difference(net.buffer(600, 4))
far_ha = far.area() / 1e4 if not far.isEmpty() else 0
rows = []
for kat in ("HPC", "VPC", "prístupová", "existujúca", "lesná", "zrušená"):
    for st, kg in sorted(set((f["stav"], f["kategoria"]) for f in cn.getFeatures() if f["kat"] == kat)):
        fs = [f for f in cn.getFeatures() if f["kat"] == kat and f["stav"] == st and f["kategoria"] == kg]
        Lm = sum(f["dlzka_m"] for f in fs); w = fs[0]["sirka_m"]; wp = fs[0]["sirka_poz_m"]; pc = kat in ("HPC", "VPC", "prístupová")
        rows.append([kat, st, fs[0]["kategoria"], round(Lm / 1000, 2), w, wp, round(Lm * w / 1e4, 2) if pc else "", round(Lm * wp / 1e4, 2) if pc else ""])
wcsv("C_UM1_cesty_navrh.csv", ["kategória", "stav", "kategória cesty (STN 73 6109)", "dĺžka (km)", "šírka koruny (m)", "šírka pozemku cesty (m)",
                               "výmera koruny (ha)", "výmera pozemku cesty (ha)"], rows)
ch_g = U([f.geometry() for f in gpkg_layer("bpej_obvod").getFeatures() if f["chranena"] == 1])
new_land = U([f.geometry().buffer(f["sirka_poz_m"] / 2, 2) for f in cn.getFeatures() if (f["stav"] or "").startswith("navrhovaná")])
print("new road land on protected soils (ha):", round(new_land.intersection(ch_g).area() / 1e4, 2), "of", round(new_land.area() / 1e4, 2))
print("road proposal", rows, "arable >600 m from road (ha):", round(far_ha, 2))

bo_l = gpkg_layer("bpej_obvod"); ve = gpkg_layer("veterna_erozia"); vm1l = gpkg_layer("vm1_raw")
WE = lambda b: 4 if b[2:4] == "00" else {"0": 0, "1": 0, "2": 1, "3": 1, "4": 2, "5": 2, "6": 3, "7": 3}.get(b[4], 4)
idx_b = QgsSpatialIndex(bo_l.getFeatures()); fb = {f.id(): f for f in bo_l.getFeatures()}
idx_v = QgsSpatialIndex(ve.getFeatures()); fv = {f.id(): f for f in ve.getFeatures()}
idx_m = QgsSpatialIndex(vm1l.getFeatures()); fm = {f.id(): f for f in vm1l.getFeatures()}
def dominant(g, idx, feats, field):
    acc = {}
    for i in idx.intersects(g.boundingBox()):
        x = feats[i]; a = x.geometry().intersection(g).area()
        if a > 0: acc[x[field]] = acc.get(x[field], 0) + a
    return max(acc, key=acc.get) if acc else None
FUN = {1: "orná pôda", 2: "TTP", 3: "sady a záhrady", 18: "ostatné"}
# remnants < 8 ha left by the cuts are joined to the neighbouring hon with the longest contact (sum <= 60 ha);
# the joint is bridged across windbreak extensions / gaps, never across a road, a MÚSES element or water
road_land = U([f.geometry().buffer(max(f["sirka_poz_m"], 3) / 2, 2) for f in cn.getFeatures() if f["kat"] not in ("zrušená", "lesná")])
nobridge = U([road_land, musel, wpoly.buffer(0.5, 2), BLOCK, U([f.geometry() for f in gpkg_layer("interakcne").getFeatures()]),
              U([g.buffer(6, 2) for g in wb_only])])
tick("hs = make_hony(); merged_")
hs = make_hony(); merged_n = 0; isolated = []
while True:
    small = sorted([p for p in hs if p.area() < HON_MIN], key=lambda p: p.area())
    if not small: break
    p = small[0]; hs.remove(p)
    cand = []
    for q in hs:
        if q.area() + p.area() > HON_MAX: continue
        contact = p.buffer(30, 2).intersection(q.buffer(30, 2))
        if not contact.isEmpty(): cand.append((contact.area(), q, contact))
    if not cand:   # isolated remnant (e.g. between canal and road): kept aside as a small plot
        isolated.append(p); continue
    # prefer a neighbour reachable without crossing a road / MÚSES element; otherwise the remnant joins across a field road
    scored = []
    for a_, q, contact in cand:
        bridge = contact.intersection(obv).difference(nobridge)
        whole = U([p, q, bridge]) if not bridge.isEmpty() else U([p, q])
        scored.append((not whole.isMultipart(), a_, q, whole))
    _, _, q, m = max(scored, key=lambda t: (t[0], t[1]))
    hs.remove(q); hs.append(m); merged_n += 1
print("remnant hony joined:", merged_n, "isolated small plots:", [round(p.area() / 1e4, 1) for p in isolated])
hs = sorted(hs + isolated, key=lambda p: (-round(p.centroid().asPoint().y() / 500), p.centroid().asPoint().x()))
# function rule: current TTP / sady keep their function; an arable hon -> TTP when >= 50 % of it lies on slopes
# > 12° (5. číslica BPEJ 6 – 9, HPJ 00) or >= 30 % on landslides (OP 4); TPK O1 always stays arable
zos = U([f.geometry() for f in gpkg_layer("opatrenia").getFeatures() if f["kod"] == "OP 4"])
st12 = U([f.geometry() for f in bo_l.getFeatures() if WE(f["BPEJ"]) >= 3])
hist_luky = U([f.geometry() for f in gpkg_layer("hist_vyuzitie").getFeatures() if f["kat"] == "lúky a pasienky"])
def we_dom(g):
    acc = {}
    for i in idx_b.intersects(g.boundingBox()):
        x = fb[i]; a_ = x.geometry().intersection(g).area()
        if a_ > 0: acc[WE(x["BPEJ"])] = acc.get(WE(x["BPEJ"]), 0) + a_
    return max(acc, key=acc.get) if acc else None
hon = mem("MultiPolygon", "hony", [("kod", "string"), ("vymera_ha", "double"), ("tpk", "string"), ("vod_eroz", "int"), ("funkcia", "string"),
                                   ("dovod", "string")])
nh = nz = 0
for p in hs:
    t = dominant(p, idx_b, fb, "TPK"); fun = FUN.get(dominant(p, idx_m, fm, "kod"), "ostatné"); why = "súčasné využitie"
    lu = p.intersection(hist_luky).area() / p.area()
    if any(p is x for x in isolated):   # remnant enclosed by MÚSES elements / water / roads -> grassed, not a hon
        nz += 1; kod = "Z %d" % nz; fun, why = "TTP", "izolovaný zvyšok < 8 ha medzi prvkami MÚSES a cestami – zatrávnenie"
    else:
        nh += 1; kod = "Hon %d" % nh
    if kod.startswith("Z"): pass
    elif fun == "orná pôda":
        s12 = p.intersection(st12).area() / p.area(); zz = p.intersection(zos).area() / p.area() if not zos.isEmpty() else 0
        if t == "O1":
            why = "orná pôda – TPK O1 (najprodukčnejšia) sa ponecháva"
        elif t and t.startswith("T"):
            fun = "TTP"
            why = ("zatrávnenie: prevládajúca TPK %s – pôdy určené pre trvalé trávne porasty (zásada VZFU); %d %% honu na svahoch > 12°, "
                   "%d %% na zosuvoch, B_UM-7: %d %% historických lúk") % (t, round(100 * s12), round(100 * zz), round(100 * lu))
        elif s12 >= TTP_SVAH or zz >= TTP_ZOSUV:
            fun = "TTP"
            why = ("zatrávnenie: %d %% honu na svahoch > 12°, %d %% na zosuvoch; TPK %s, B_UM-7: %d %% historických lúk – trvalý porast "
                   "chráni pôdu pred eróziou") % (round(100 * s12), round(100 * zz), t, round(100 * lu))
        else:
            why = "orná pôda s protieróznou organizáciou (OP 5): vrstevnicové obrábanie, pásové striedanie plodín; TPK %s, %d %% na svahoch > 12°" % (t, round(100 * s12))
    elif fun == "TTP":
        why = "existujúci TTP sa zachováva (TPK %s)" % t
    elif fun == "sady a záhrady":
        why = ("existujúce extenzívne sady sa zachovávajú – trvalý porast, protierózne účinný%s; TPK %s" %
               (" a zodpovedá TPK T (pôdy pre trvalé porasty)" if t and t.startswith("T") else "", t))
    f = QgsFeature(hon.fields()); f.setGeometry(p if p.isMultipart() else QgsGeometry.collectGeometry([p]))
    f.setAttributes([kod, p.area() / 1e4, t, we_dom(p), fun, why]); hon.dataProvider().addFeatures([f])
tick("save(hon, hony)")
save(hon, "hony")
big = [(f["kod"], round(f["vymera_ha"], 1)) for f in hon.getFeatures() if f["vymera_ha"] > 60]
wcsv("VZFU_hony.csv", ["hon", "výmera (ha)", "prevládajúca TPK", "ohrozenosť vodnou eróziou (0–4, podľa BPEJ)", "funkcia", "dôvod funkcie"],
     [[f["kod"], round(f["vymera_ha"], 2), f["tpk"], f["vod_eroz"], f["funkcia"], f["dovod"]] for f in hon.getFeatures()])
print("TTP hony:", [(f["kod"], round(f["vymera_ha"], 1)) for f in hon.getFeatures() if f["funkcia"] == "TTP"])
print("hony", hon.featureCount(), "sum ha", round(sum(f["vymera_ha"] for f in hon.getFeatures()), 1), "> 60 ha:", big,
      "max", round(max(f["vymera_ha"] for f in hon.getFeatures()), 1))

# ------------------------------------------------------------ common / public facilities with codes (balance 6.2)
szo = mem("MultiPolygon", "szo", [("kod", "string"), ("skupina", "string"), ("nazov", "string"), ("dlzka_m", "double"), ("vymera_ha", "double"),
                                   ("vymera_bil_ha", "double")])
cnt = {}
def sz(grp, pref, name, g, length=None):
    if g.isEmpty(): return
    cnt[pref] = cnt.get(pref, 0) + 1
    addf(szo, g, ["%s-%d" % (pref, cnt[pref]), grp, name, length, g.area() / 1e4, None])
for f in cn.getFeatures():
    if f["kat"] in ("HPC", "VPC", "prístupová"):
        sz("spoločné – komunikačné", "SZO-DOP", "%s %s (%s, %s, pozemok š. %g m)" % (f["kod"], f["kat"], f["kategoria"], f["stav"], f["sirka_poz_m"]),
           f.geometry().buffer(f["sirka_poz_m"] / 2, 2).intersection(obv), f["dlzka_m"])
vd = mem("MultiPolygon", "vetrolamy_delenie", [("nazov", "string"), ("dlzka_m", "double")])
save(vd, "vetrolamy_delenie")      # windbreaks are not designed (empty layer kept for the map scripts)
for f in gpkg_layer("opatrenia").getFeatures():
    if f["kod"] == "OP 1": sz("spoločné – vodohospodárske", "SZO-VOD", "OP 1 – ochranný trávnatý pás pozdĺž tokov a kanálov", f.geometry())
# MÚSES elements: lesné pozemky inside them stay forest land (LHP) and are not part of SZO; only non-forest land counts
LES = vm(5).simplify(2).buffer(0, 2)
def noles(g):
    d = g.difference(LES); return d if not d.isEmpty() else QgsGeometry()
for f in gpkg_layer("biocentra").getFeatures():
    sz("spoločné – ekologické", "SZO-EKOL", "%s %s (bez lesných pozemkov)" % (f["kod"], f["nazov"]), noles(f.geometry()))
for f in gpkg_layer("biokoridory").getFeatures():
    sz("spoločné – ekologické", "SZO-EKOL", "%s %s (bez lesných pozemkov)" % (f["kod"], f["nazov"][:60]), noles(f.geometry()), f["dlzka_m"])
for f in gpkg_layer("interakcne").getFeatures():
    if f["stav"] in ("existujúci", "navrhovaná aleja"):
        sz("spoločné – ekologické", "SZO-EKOL", "%s %s" % (f["kod"], f["typ"]), f.geometry(), f["dlzka_m"])
    else:
        sz("spoločné – protierózne", "SZO-PEO", "%s %s" % (f["kod"], f["typ"]), f.geometry(), f["dlzka_m"])
for f in gpkg_layer("opatrenia").getFeatures():
    if f["kod"] in ("OP 2", "OP 3"): sz("spoločné – krajinotvorné", "SZO-KRAJ", "%s %s" % (f["kod"], f["typ"]), f.geometry().intersection(obv))
    if f["kod"] == "OP 6": sz("spoločné – protierózne", "SZO-PEO", "%s %s" % (f["kod"], f["typ"]), f.geometry().intersection(obv))
VUC = V("spravca_vuc", "VÚC")
for g_, nm_, w_ in ((r561, "%s (existujúca, správca SSC)" % KAT.get("primary", "cesty I. triedy"), 5.75),
                    (r2, "%s (existujúce, správca %s)" % (KAT.get("secondary", "cesty II. triedy"), VUC), 4.75),
                    (r3, "%s (existujúce, správca %s)" % (V("cesty_iii_szo", KAT.get("tertiary", "cesty III. triedy")), VUC), 3.75)):
    if not g_.isEmpty(): sz("verejné", "VZ", nm_, g_.buffer(w_, 2).intersection(obv), g_.intersection(obv).length())
if not tok.isEmpty(): sz("verejné", "VZ", "vodný tok %s (SVP, š. p.)" % VVT_N, tok.intersection(obv))
# balance 6.2 without double counting: each m² is counted once, in the group of the highest priority
# (alleys lie on road land, OP 1 partly inside RBk 18, MÚSES elements overlap road land at crossings ...)
PRIO = ["verejné", "spoločné – komunikačné", "spoločné – vodohospodárske", "spoločné – ekologické", "spoločné – protierózne", "spoločné – krajinotvorné"]
taken = QgsGeometry(); bil = {}
szo.startEditing()
for gname in PRIO:
    for f in sorted([f for f in szo.getFeatures() if f["skupina"] == gname], key=lambda f: f["kod"]):
        g = f.geometry().makeValid()
        ex = g if taken.isEmpty() else g.difference(taken)
        a_ = ex.area() / 1e4 if not ex.isEmpty() else 0.0
        f["vymera_bil_ha"] = a_; szo.updateFeature(f); bil[f.id()] = a_
        taken = g if taken.isEmpty() else taken.combine(g)
szo.commitChanges()
tick("save(szo, szo)")
save(szo, "szo")
grp = {}; grp_raw = {}
for f in szo.getFeatures():
    grp[f["skupina"]] = grp.get(f["skupina"], 0) + f["vymera_bil_ha"]; grp_raw[f["skupina"]] = grp_raw.get(f["skupina"], 0) + f["vymera_ha"]
tot_u = taken.area() / 1e4; obv_ha = obv.area() / 1e4
wcsv("VZFU_bilancia_SZO.csv", ["kód", "skupina", "názov", "dĺžka (m)", "výmera prvku (ha)", "výmera do bilancie bez prekrytí (ha)"],
     [[f["kod"], f["skupina"], f["nazov"], round(f["dlzka_m"]) if f["dlzka_m"] else "", round(f["vymera_ha"], 3), round(f["vymera_bil_ha"], 3)]
      for f in szo.getFeatures()] +
     [["", "SPOLU – " + k, "súčet prvkov %.2f ha, prekrytia s vyššou prioritou odpočítané" % grp_raw.get(k, 0), "", round(grp_raw.get(k, 0), 2), round(grp.get(k, 0), 2)]
      for k in PRIO] +
     [["", "SPOLU – verejné a spoločné zariadenia (zjednotenie)", "%.1f %% výmery obvodu %.1f ha" % (100 * tot_u / obv_ha, obv_ha), "",
       round(sum(grp_raw.values()), 2), round(tot_u, 2)]])
print("SZO raw", {k: round(v, 2) for k, v in grp_raw.items()}, "sum", round(sum(grp_raw.values()), 2))
print("SZO balance", {k: round(v, 2) for k, v in grp.items()}, "union", round(tot_u, 2), "% obvodu", round(100 * tot_u / obv_ha, 1),
      "check", round(sum(grp.values()), 2))

# ------------------------------------------------------------ balance 6.1 by land type (changes only on current arable land)
# priority: new road land > MÚSES / NDV (biocentres, corridors, new IP, OP 2, OP 3) > TTP (hony with function TTP, OP 1, OP 4, OP 6)
arable = vm(1).intersection(obv)
newroad = U([f.geometry().buffer(f["sirka_poz_m"] / 2, 2) for f in cn.getFeatures() if (f["stav"] or "").startswith("navrhovaná")]).intersection(arable)
ndv = U([f.geometry() for f in gpkg_layer("biocentra").getFeatures()] + [f.geometry() for f in gpkg_layer("biokoridory").getFeatures()] +
        [f.geometry() for f in gpkg_layer("interakcne").getFeatures() if f["stav"] != "existujúci"] +
        [f.geometry() for f in gpkg_layer("opatrenia").getFeatures() if f["kod"] in ("OP 2", "OP 3")]).intersection(arable)
ndv = ndv.difference(newroad) if not newroad.isEmpty() else ndv
ttp = U([f.geometry() for f in hon.getFeatures() if f["funkcia"] == "TTP"] +
        [f.geometry() for f in gpkg_layer("opatrenia").getFeatures() if f["kod"] in ("OP 1", "OP 4", "OP 6")]).intersection(arable)
ttp = ttp.difference(U([newroad, ndv]))
d_r, d_n, d_t = (g.area() / 1e4 if not g.isEmpty() else 0 for g in (newroad, ndv, ttp))
A = {}
for f in gpkg_layer("vm1").getFeatures(): A[f["kod"]] = A.get(f["kod"], 0) + f.geometry().area() / 1e4
grp6 = [("orná pôda", [1], -(d_r + d_n + d_t)), ("TTP", [2], d_t), ("sady a záhrady, sídelná zeleň", [3, 4], 0), ("lesy a NDV", [5, 6, 7], d_n),
        ("vodné toky a plochy, mokrade", [8, 9, 10], 0), ("zastavané plochy a nádvoria", [11, 12, 13, 14], 0),
        ("cesty (vrátane poľných)", [15, 16, 17], d_r), ("ostatné plochy", [18], 0)]
rows6 = []
for nm, ks, dz in grp6:
    a0 = sum(A.get(k, 0) for k in ks); rows6.append([nm, round(a0, 2), round(dz, 2), round(a0 + dz, 2)])
rows6.append(["Spolu", round(sum(r[1] for r in rows6), 2), round(sum(r[2] for r in rows6), 2), round(sum(r[3] for r in rows6), 2)])
wcsv("VZFU_bilancia_druhov.csv", ["druh pozemku (podľa VM 1)", "súčasný stav (ha)", "zmena (ha)", "navrhovaný stav (ha)"], rows6)
print("balance 6.1", rows6)
