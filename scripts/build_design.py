# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# MÚSES: derived layers – el. lines, proposed road (e.g. R6), PPV, VM 3 MÚSES proposal
# Contour strips for water erosion and optional windbreaks for exposed arable land.
import csv, math, json
import numpy as np
from osgeo import gdal, ogr
from common import *
import windbreaks

obv = next(gpkg_layer("obvod").getFeatures()).geometry()
wind, rose = windbreaks.resolve(cfg("muses.vetrolamy"), obv, CRS, RAW)
erosion = gpkg_layer("veterna_erozia") if wind else None
if rose:
    print("ERA5 wind axis %.2f° / %.2f°, P90 %.2f m/s, R2 %.3f, belt %.2f°" % (
        rose.direction, (rose.direction + 180) % 360, rose.p90, rose.concentration, rose.belt))
ZB = ZBGIS_GPKG
BPV = bpv_offset()
RUSES = cfg("ruses.skratka", "RÚSES")


def U(gs):
    gs = [g for g in gs if g and not g.isEmpty()]
    return QgsGeometry.unaryUnion(gs) if gs else QgsGeometry()


def parts(g):
    return [p for p in g.asGeometryCollection() if not p.isEmpty()] if not g.isEmpty() else []


def mem(geom, name, fields):
    return QgsVectorLayer("%s?crs=EPSG:5514&%s" % (geom, "&".join("field=%s:%s" % f for f in fields)), name, "memory")


def addf(l, g, attrs):
    f = QgsFeature(l.fields()); f.setGeometry(g); f.setAttributes(attrs); l.dataProvider().addFeatures([f])


def cls(*codes):
    lyr = QgsVectorLayer(GPKG + "|layername=vm1_raw", "x", "ogr"); lyr.setSubsetString("kod IN (%s)" % ",".join(map(str, codes)))
    return U([f.geometry() for f in lyr.getFeatures()])


def longside(g):
    bb = g.orientedMinimumBoundingBox(); return max(bb[3], bb[4])


ds = gdal.Open(os.path.join(RAST, "dmr_10m.tif")); gt = ds.GetGeoTransform()
arr = ds.ReadAsArray().astype(float)
nod = arr < -9000
arr = np.where(nod, -9999, arr - BPV)
mdrv = gdal.GetDriverByName("MEM"); odrv = ogr.GetDriverByName("Memory").CreateDataSource("m")


def mask_poly(mask, name):
    m = mdrv.Create("", ds.RasterXSize, ds.RasterYSize, 1, gdal.GDT_Byte)
    m.SetGeoTransform(gt); m.SetProjection(ds.GetProjection()); m.GetRasterBand(1).WriteArray(mask.astype(np.uint8))
    ml = odrv.CreateLayer(name, m.GetSpatialRef(), ogr.wkbPolygon); ml.CreateField(ogr.FieldDefn("v", ogr.OFTInteger))
    gdal.Polygonize(m.GetRasterBand(1), None, ml, 0)
    return U([QgsGeometry.fromWkt(f.GetGeometryRef().ExportToWkt()) for f in ml if f.GetField("v") == 1]).buffer(0, 2)


# ---- el. lines (ZBGIS), proposed road (OSM highway=proposed with the ref from sites/*.yaml, e.g. R6)
el = U([f.geometry() for f in QgsVectorLayer(ZB + "|layername=el_vedenie", "e", "ogr").getFeatures()]).intersection(obv.buffer(300, 2))
ell = mem("MultiPolygon", "el_vedenie", [("popis", "string")]); addf(ell, el, ["elektrické vedenie (ZBGIS)"]); save(ell, "el_vedenie")
NREF = cfg("navrhovana_cesta.ref")
r6 = U([f.geometry() for f in gpkg_layer("osm_roads").getFeatures() if NREF and f["type"] == "proposed" and (f["ref"] or "").startswith(NREF)])
r6l = mem("MultiLineString", "r6_navrh", [("nazov", "string"), ("dlzka_v_obvode_m", "double")])
if not r6.isEmpty():
    addf(r6l, r6, ["%s (navrhovaná, trasa podľa OSM)" % cfg("navrhovana_cesta.nazov", NREF), r6.intersection(obv).length()])
save(r6l, "r6_navrh")
print("proposed road in obvod m", round(r6.intersection(obv).length()) if not r6.isEmpty() else 0, "el ha", round(el.intersection(obv).area() / 1e4, 2))

# ---- PPV: units from sites/*.yaml (ppv: list of rules, applied in order, each takes what the previous ones left):
#      niva = IG rajóny of floodplains + 15 m along streams, ig_rajony = listed IG rajóny, nad / pod = above / below a height (m Bpv),
#      ostatne = the rest of the obvod
ig = gpkg_layer("igr50") if QgsVectorLayer(GPKG + "|layername=igr50", "x", "ogr").isValid() else None
wl = U([f.geometry() for f in gpkg_layer("osm_water_l").getFeatures() if f.geometry().intersects(obv.buffer(50, 2))])
def igr(symbols):
    return U([f.geometry() for f in ig.getFeatures() if f["rajon_symb"] in symbols]) if ig else QgsGeometry()
PPV, done_ppv, lime = {}, QgsGeometry(), QgsGeometry()
ppv = mem("MultiPolygon", "ppv", [("kod", "string"), ("jednotka", "string"), ("vymera_ha", "double")])
RULES = ppv_rules()
for r in RULES:
    PPV[r["kod"]] = (r["nazov"], r["farba"])
    p = r["pravidlo"]
    if p == "niva": g = U([igr(r.get("ig_rajony", ["Fh", "P"])), wl.buffer(15, 4)])
    elif p == "ig_rajony": g = igr(r["ig_rajony"])
    elif p == "nad": g = mask_poly(arr > r["vyska"], "hi")
    elif p == "pod": g = mask_poly((arr > -9000) & (arr < r["vyska"]), "lo")
    else: g = obv
    g = g.intersection(obv) if not g.isEmpty() else g
    if not done_ppv.isEmpty() and not g.isEmpty(): g = g.difference(done_ppv)
    if r.get("vapence") or p == "ig_rajony": lime = U([lime, g])
    r["_g"] = g
    if not g.isEmpty(): done_ppv = U([done_ppv, g])
for r in RULES:
    if not r["_g"].isEmpty(): addf(ppv, r["_g"], [r["kod"], r["nazov"], r["_g"].area() / 1e4])
save(ppv, "ppv")
json.dump(PPV, open(os.path.join(ROOT, "data", "ppv_classes.json"), "w", encoding="utf8"), ensure_ascii=False)
print("PPV", {f["kod"]: round(f["vymera_ha"], 1) for f in ppv.getFeatures()})

# ---- miestne názvy z bodov OSM, overenie podľa ZM SR
TOPO = [(f["name"], f.geometry().asPoint().x(), f.geometry().asPoint().y()) for f in gpkg_layer("osm_places").getFeatures()
        if f["type"] in ("locality", "hamlet") and f.geometry().distance(obv) < 300]
used_names = {}


def toponym(g):
    c = g.pointOnSurface().asPoint()
    nm = min(TOPO, key=lambda t: (t[1] - c.x()) ** 2 + (t[2] - c.y()) ** 2)[0]
    used_names[nm] = used_names.get(nm, 0) + 1
    return nm if used_names[nm] == 1 else "%s %s" % (nm, "I" * used_names[nm])


# names of MBc: OSM locality points by default; names checked on ZM SR 1 : 10 000 go to sites/*.yaml (muses.mbc_nazvy)
NAME_ZMSR = cfg("muses.mbc_nazvy") or {}
bc = mem("MultiPolygon", "biocentra", [("kod", "string"), ("nazov", "string"), ("stav", "string"), ("vymera_ha", "double"), ("popis", "string")])
bk = mem("MultiPolygon", "biokoridory", [("kod", "string"), ("nazov", "string"), ("stav", "string"), ("dlzka_m", "double"), ("sirka_m", "double"), ("vymera_ha", "double")])
ip = mem("MultiPolygon", "interakcne", [("kod", "string"), ("typ", "string"), ("stav", "string"), ("vymera_ha", "double"), ("dlzka_m", "double")])
op = mem("MultiPolygon", "opatrenia", [("kod", "string"), ("typ", "string"), ("vymera_ha", "double"), ("vymera_bloku_ha", "double")])

# ---- forests / NDV: the largest massif may be a RÚSES element (muses.lesny_komplex: kod, nazov, stav); other patches = MBc
nat = cls(5, 6).buffer(12, 4).buffer(-12, 4).intersection(obv)
cl = sorted([p for p in parts(nat) if p.area() > 1.0e4], key=lambda p: -p.area())
LK = cfg("muses.lesny_komplex")
# Predbežné regionálne označenie veľkého lesného komplexu; kód a vymedzenie vyžadujú overenie v RÚSES.
if not LK and cl and cl[0].area() > cfg("muses.lesny_komplex_od_ha", 100) * 1e4:
    LK = {"kod": "RBk L", "nazov": "lesný komplex (prvok RÚSES – kód a vymedzenie overiť)",
          "stav": "regionálny prvok ÚSES (%s) – existujúci, funkčný; vymedzený orientačne celým lesným komplexom v obvode" % RUSES}
if LK and cl:
    big = cl[0]; cl = cl[1:]
    addf(bk, big, [LK["kod"], LK["nazov"], LK.get("stav", "regionálny biokoridor terestrický (%s) – existujúci, funkčný; trasa v obvode orientačná" % RUSES),
                   longside(big), None, big.area() / 1e4])
grow_on = cls(1, 2, 3, 18).intersection(obv)
for i, p in enumerate(cl, 1):
    lime_share = p.intersection(lime).area() / p.area()
    g = p
    if p.area() < 3e4:      # minimum size 3 ha: widen on adjacent open land (arable, TTP, gardens, other)
        r = 5
        while g.area() < 3e4 and r <= 80:
            g = p.combine(p.buffer(r, 4).intersection(grow_on)); r += 5
        st = "existujúce – čiastočne funkčné, navrhované rozšírenie na 3 ha"
    else:
        st = "existujúce – funkčné"
    nm0 = toponym(p) if TOPO else "lokalita %d" % i
    addf(bc, g, ["MBc %d" % i, NAME_ZMSR.get("MBc %d" % i, nm0), st, g.area() / 1e4,
                 "lesík a NDV na vápencovom bradle" if lime_share > 0.4 else "lesík a NDV (dub, hrab, buk), lesné lemy"])
print("biocentres", [(f["kod"], f["nazov"], round(f["vymera_ha"], 1)) for f in bc.getFeatures()])

# ---- streams: hydric biocorridors from sites/*.yaml (muses.toky: nazov, kod, stav, pol_sirka); by default every named stream
#      with >= 500 m in the obvod becomes a MBk; unnamed streams >= 800 m are proposed MBk
osm_w = gpkg_layer("osm_water_l")
if cfg("muses.toky") is not None:
    corr = [(t["nazov"], t["kod"], t.get("stav", "miestny biokoridor hydrický – existujúci, čiastočne funkčný"), t.get("pol_sirka", 15))
            for t in cfg("muses.toky")]
else:
    Ln = {}
    for f in osm_w.getFeatures():
        if f["name"] and f["type"] in ("river", "stream", "canal") and f.geometry().intersects(obv):
            Ln[f["name"]] = Ln.get(f["name"], 0) + f.geometry().intersection(obv).length()
    corr = [(nm, "MBk %d" % i, "miestny biokoridor hydrický – existujúci, čiastočne funkčný", 15)
            for i, nm in enumerate([k for k, v in sorted(Ln.items(), key=lambda x: -x[1]) if v >= 500], 1)]
for nm, kod, stav, half in corr:
    L = U([f.geometry() for f in osm_w.getFeatures() if f["name"] == nm]).intersection(obv.buffer(20, 4))
    if L.isEmpty(): continue
    poly = L.buffer(half, 4).intersection(obv)
    addf(bk, poly, [kod, nm, stav, L.intersection(obv).length(), 2 * half, poly.area() / 1e4])
used = U([f.geometry() for f in bk.getFeatures()])
un = U([f.geometry() for f in osm_w.getFeatures() if not f["name"] and f["type"] in ("stream", "ditch", "drain")]).intersection(obv).mergeLines()
n = 1 + sum(1 for c in corr if c[1].startswith("MBk"))
for p in sorted(parts(un), key=lambda p: -p.length()):
    if p.length() < 800: continue
    poly = p.buffer(10, 4).intersection(obv).difference(used)
    if poly.area() < 0.5 * p.buffer(10, 4).area(): continue
    addf(bk, poly, ["MBk %d" % n, "bezmenný prítok – " + (toponym(p) if TOPO else "MBk %d" % n), "miestny biokoridor hydrický – navrhovaný (doplnenie brehových porastov)",
                    p.length(), 20, poly.area() / 1e4]); n += 1
print("biocorridors", [(f["kod"], round(f["dlzka_m"] or 0), round(f["vymera_ha"], 1)) for f in bk.getFeatures()])
save(bc, "biocentra"); save(bk, "biokoridory")

# ---- interaction elements
nodes = U([f.geometry() for f in bc.getFeatures()] + [f.geometry() for f in bk.getFeatures()])
ex = cls(7).buffer(25, 2).buffer(-25, 2).intersection(obv)
k = 1
for p in sorted(parts(ex), key=lambda p: -p.area()):
    ln = longside(p)
    if ln < 100: continue
    addf(ip, p, ["IP %d" % k, "líniová NDV (stromoradie, medza s drevinami)", "existujúci", p.area() / 1e4, ln]); k += 1
n_ex = k - 1
# contour strips on arable land on slopes > 7° (trávnaté pásy s drevinami, š. 10 m), every 15 m of height
arable = cls(1).intersection(obv)
sarr = gdal.Open(os.path.join(RAST, "sklon_deg.tif")).ReadAsArray()
steep = mask_poly(sarr > 7, "st").buffer(10, 2).buffer(-10, 2)
ar_st = U([p for p in parts(arable.intersection(steep)) if p.area() > 2e4])
print("arable on slopes > 7 deg (ha)", round(ar_st.area() / 1e4, 1), "of", round(arable.area() / 1e4, 1))
bpv_t = os.path.join(RAST, "dmr_bpv_10m_design.tif")
o = gdal.GetDriverByName("GTiff").Create(bpv_t, ds.RasterXSize, ds.RasterYSize, 1, gdal.GDT_Float32)
o.SetGeoTransform(gt); o.SetProjection(ds.GetProjection()); o.GetRasterBand(1).WriteArray(arr); o.GetRasterBand(1).SetNoDataValue(-9999); o = None
cont = QgsVectorLayer(processing.run("gdal:contour", {"INPUT": bpv_t, "BAND": 1, "INTERVAL": 15, "FIELD_NAME": "ELEV",
                                                      "OUTPUT": "TEMPORARY_OUTPUT"})["OUTPUT"], "c", "ogr")
osi = mem("MultiLineString", "ip_osi", [("kod", "string"), ("stav", "string"), ("dlzka_m", "double")])
inner = ar_st.buffer(-5, 2); n_c = 0
for f in cont.getFeatures():
    L = f.geometry().simplify(5).intersection(inner).difference(nodes.buffer(5, 2))
    for p in parts(L):
        if p.type() != QgsWkbTypes.LineGeometry or p.length() < 150: continue
        poly = p.buffer(5, 2).intersection(obv)
        addf(ip, poly, ["IP %d" % k, "líniový – navrhovaný protierózny pás po vrstevnici (trávnatý pás s drevinami, š. 10 m)",
                        "navrhovaný", poly.area() / 1e4, p.length()])
        addf(osi, p, ["IP %d" % k, "navrhovaný", p.length()]); k += 1; n_c += 1
# alleys along field roads in open land (š. 6 m)
tr = U([f.geometry() for f in gpkg_layer("osm_roads").getFeatures() if f["type"] in ("track", "unclassified")]).intersection(obv).mergeLines()
open_land = cls(1, 2, 3).intersection(obv).buffer(5, 2)
n_al = 0
for p in parts(tr):
    if p.length() < 300 or p.intersection(open_land).length() < 0.7 * p.length(): continue
    poly = p.buffer(3, 2).intersection(obv).difference(nodes)
    if poly.area() < 1000: continue
    addf(ip, poly, ["IP %d" % k, "líniový – navrhovaná aleja pozdĺž poľnej cesty (ovocné a pôvodné dreviny, š. 6 m)", "navrhovaná aleja",
                    poly.area() / 1e4, p.length()])
    addf(osi, p, ["IP %d" % k, "navrhovaná aleja", p.length()]); k += 1; n_al += 1
print("IP existing", n_ex, "contour strips", n_c, "km", round(sum(f["dlzka_m"] for f in osi.getFeatures() if f["stav"] == "navrhovaný") / 1000, 2),
      "alleys", n_al, "km", round(sum(f["dlzka_m"] for f in osi.getFeatures() if f["stav"] == "navrhovaná aleja") / 1000, 2))

# ---- measures
wlo = wl.intersection(obv)
strip = U([p for p in parts(wlo.buffer(13, 4).difference(wlo.buffer(3, 4)).intersection(arable).difference(nodes)) if p.area() > 300])
if not strip.isEmpty():
    addf(op, strip, ["OP 1", "ochranný trávnatý pás pozdĺž vodných tokov na ornej pôde (š. 10 m)", strip.area() / 1e4, None])
dv = U([cls(12)] + [f.geometry() for f in gpkg_layer("osm_landuse").getFeatures() if f["type"] in ("industrial", "farmyard") and f.geometry().distance(obv) < 5])
if not dv.isEmpty():
    iz = dv.buffer(15, 4).difference(dv.buffer(1, 2)).intersection(obv).difference(nodes)
    if not iz.isEmpty(): addf(op, iz, ["OP 2", "izolačná zeleň okolo hospodárskeho dvora / areálu", iz.area() / 1e4, None])
r6z = r6.buffer(40, 4).difference(r6.buffer(20, 4)).intersection(obv).difference(nodes).difference(cls(11, 15, 16)) if not r6.isEmpty() else QgsGeometry()
if not r6z.isEmpty():
    addf(op, r6z, ["OP 3", "izolačná a sprievodná zeleň pozdĺž navrhovanej %s (pás š. 20 m za cestným telesom)" % NREF, r6z.area() / 1e4, None])
zos = U([f.geometry() for f in gpkg_layer("geologia50").getFeatures() if f["in_tl"] == "z"]).intersection(obv)
if not zos.isEmpty():
    addf(op, zos, ["OP 4", "zosuvné územia – ponechať TTP a les, nerozorávať, zachytiť povrchový odtok", zos.area() / 1e4, None])
if not ar_st.isEmpty():
    ipw = U([f.geometry() for f in ip.getFeatures() if f["stav"] == "navrhovaný"])
    addf(op, ar_st, ["OP 5", "protierózna organizácia ornej pôdy na svahoch > 7° (pásové striedanie plodín, vrstevnicové obrábanie)",
                     ar_st.intersection(ipw).area() / 1e4, ar_st.area() / 1e4])
st12 = U([p for p in parts(U([f.geometry() for f in gpkg_layer("bpej").getFeatures() if f["BPEJ"][4] in "6789"]).intersection(arable)) if p.area() > 1000])
if not st12.isEmpty():
    addf(op, st12, ["OP 6", "zatrávnenie ornej pôdy na svahoch > 12° (5. číslica BPEJ 6 – 9)", st12.area() / 1e4, None])

# Windbreaks are separate IPs. Existing and proposed elements take precedence.
if wind:
    exposed = windbreaks.exposed_land(arable, erosion, wind)
    if not exposed.isEmpty():
        elements = [nodes] + [f.geometry() for layer in (ip, op) for f in layer.getFeatures()]
        excluded = windbreaks.obstacles(exposed, gpkg_layer, elements, el, r6)
        north = QgsBearingUtils.bearingTrueNorth(CRS, QgsProject.instance().transformContext(), obv.boundingBox().center())
        direction = ("os vetra ERA5 %s°/%s°" % (fnum(rose.direction), fnum((rose.direction + 180) % 360))
                     if rose else "vietor z %g°" % wind.smer_vetra_deg)
        typ = "vetrolam s krovinným podrastom (šírka %g m, %s, rozstup %g m)" % (
            wind.sirka_m, direction, wind.rozstup_m)
        for axis, belt in windbreaks.strips(exposed, excluded, wind, north):
            code = "IP %d" % k
            addf(ip, belt, [code, typ, windbreaks.STATUS, belt.area() / 1e4, axis.length()])
            addf(osi, axis, [code, windbreaks.STATUS, axis.length()])
            k += 1
    belts = [f for f in ip.getFeatures() if f["stav"] == windbreaks.STATUS]
    print("exposed arable %.2f ha, windbreaks %d, %.2f km, %.3f ha" % (
        0 if exposed.isEmpty() else exposed.area() / 1e4, len(belts),
        sum(f["dlzka_m"] for f in belts) / 1000, sum(f["vymera_ha"] for f in belts)))
save(osi, "ip_osi"); save(ip, "interakcne")
save(op, "opatrenia")
if rose:
    from wind_chart import write_report
    write_report(rose, TAB, KU["nazov"])
print("OP", [(f["kod"], round(f["vymera_ha"], 2)) for f in op.getFeatures()])

with open(os.path.join(TAB, "bilancia_prvkov_MUSES.csv"), "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.writer(fh, delimiter=";")
    w.writerow(["kód", "prvok / typ", "stav", "dĺžka (m)", "výmera prvku / opatrenia (ha)", "výmera bloku (ha)"])
    for f in bc.getFeatures(): w.writerow([f["kod"], "biocentrum – " + f["nazov"], f["stav"], "", round(f["vymera_ha"], 2), ""])
    for f in bk.getFeatures(): w.writerow([f["kod"], "biokoridor – " + f["nazov"], f["stav"], round(f["dlzka_m"] or 0), round(f["vymera_ha"], 2), ""])
    for f in ip.getFeatures(): w.writerow([f["kod"], f["typ"], f["stav"], round(f["dlzka_m"]), round(f["vymera_ha"], 3), ""])
    for f in op.getFeatures(): w.writerow([f["kod"], f["typ"], "navrhované", "", round(f["vymera_ha"], 2),
                                           round(f["vymera_bloku_ha"], 2) if f["vymera_bloku_ha"] else ""])
print("table written")
