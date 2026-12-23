# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Import the current cadastral and OSM responses independently of ArcGIS."""
import json
from pathlib import Path
from common import *
from qgis.PyQt.QtCore import QVariant
from build_helpers import add_feature, layer_geometry
from source_catalog import read_collection


def import_protected():
    obv = next(gpkg_layer("obvod").getFeatures()).geometry()
    source = Path(RAW) / "wms-ps_ProtectedSite.geojson"
    features = read_collection(source)
    ps = QgsVectorLayer(str(source), "ps", "ogr")
    if features and (not ps.isValid() or ps.featureCount() != len(features)):
        raise RuntimeError("Cannot read protected sites")
    psl = QgsVectorLayer("MultiPolygon?crs=EPSG:5514&field=nazov:string&field=kategoria:string&field=v_obvode:int&field=vymera_ha:double&field=vzdialenost_m:double", "chranene", "memory")
    for f in ps.getFeatures():
        g = f.geometry().makeValid()
        add_feature(psl, g, [f["SITENAME"], f["kategoria"], int(g.intersects(obv)), g.area() / 1e4, g.distance(obv)])
    if psl.featureCount() != len(features):
        raise RuntimeError("Protected site geometry lost")
    save(psl, "chranene")
    for f in sorted(psl.getFeatures(), key=lambda f: f["vzdialenost_m"]):
        print("%-40s %-30s in=%d dist=%.0f m" % (f["nazov"], f["kategoria"], f["v_obvode"], f["vzdialenost_m"]))



def import_base():
    # katastre: simplify attributes
    kd = json.loads((Path(RAW) / "katastre.geojson").read_text(encoding="utf-8"))
    for f in kd["features"]:
        p = f["properties"]
        f["properties"] = {"nazov": p.get("label"), "kod": p.get("nationalCadastalZoningReference")}
    p = os.path.join(RAW, "katastre_s.geojson")
    with open(p, "w", encoding="utf8") as file:
        json.dump(kd, file)
    l = QgsVectorLayer(p, "k", "ogr"); l.setCrs(CRS); save(l, "katastre")

    # 3. OSM
    with open(os.path.join(RAW, "osm.json"), encoding="utf8") as file:
        osm = json.load(file)["elements"]
    tr = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), CRS, QgsProject.instance())
    F = ["osm_id", "kind", "type", "name", "ref"]

    def mk(geomtype, name):
        if geomtype == "Polygon":
            geomtype = "MultiPolygon"
        l = QgsVectorLayer(geomtype + "?crs=EPSG:5514", name, "memory")
        l.dataProvider().addAttributes([QgsField(x, QVariant.String) for x in F]); l.updateFields(); return l

    lyr = {k: mk(g, k) for k, g in [("osm_roads", "LineString"), ("osm_water_l", "LineString"), ("osm_water_a", "Polygon"),
                                     ("osm_landuse", "Polygon"), ("osm_buildings", "Polygon"), ("osm_rail", "LineString"),
                                     ("osm_power", "LineString"), ("osm_pipeline", "LineString"), ("osm_trees", "Point"),
                                     ("osm_places", "Point"), ("osm_treerow", "LineString")]}
    feats = {k: [] for k in lyr}

    def pts(geom):
        return [tr.transform(QgsPointXY(p["lon"], p["lat"])) for p in geom if p]

    def add(k, g, t, kind, typ):
        g = layer_geometry(g, lyr[k].geometryType())
        if g.isEmpty():
            return
        if lyr[k].geometryType() == Qgis.GeometryType.Polygon and not g.isMultipart():
            g = QgsGeometry(g)
            if not g.convertToMultiType():
                raise ValueError(f"Cannot convert {k} to MultiPolygon")
        f = QgsFeature(lyr[k].fields()); f.setGeometry(g)
        f.setAttributes([str(t.get("_id", "")), kind, typ, t.get("name", ""), t.get("ref", "")]); feats[k].append(f)

    def polys_from_rel(e):
        outers = [pts(m["geometry"]) for m in e.get("members", []) if m.get("role") in ("outer", "") and m.get("geometry")]
        lines = [QgsGeometry.fromPolylineXY(o) for o in outers if len(o) > 1]
        if not lines: return None
        g = QgsGeometry.unaryUnion(lines)
        pg = QgsGeometry.polygonize([g])
        return pg if not pg.isEmpty() else None

    for e in osm:
        t = dict(e.get("tags", {})); t["_id"] = e["id"]
        if e["type"] == "node":
            p = QgsGeometry.fromPointXY(tr.transform(QgsPointXY(e["lon"], e["lat"])))
            if t.get("natural") == "tree": add("osm_trees", p, t, "tree", "tree")
            elif "place" in t: add("osm_places", p, t, "place", t["place"])
            continue
        if e["type"] == "way":
            P = pts(e.get("geometry", []))
            if len(P) < 2: continue
            closed = P[0] == P[-1] and len(P) > 3
            line = QgsGeometry.fromPolylineXY(P)
            poly = QgsGeometry.fromPolygonXY([P]) if closed else None
        else:
            poly = polys_from_rel(e); line = None
            if poly is None: continue
        if "highway" in t and line: add("osm_roads", line, t, "highway", t["highway"])
        elif "railway" in t and line: add("osm_rail", line, t, "railway", t["railway"])
        elif t.get("power") == "line" and line: add("osm_power", line, t, "power", t.get("voltage", ""))     # type = voltage (V)
        elif t.get("man_made") == "pipeline" and line: add("osm_pipeline", line, t, "pipeline", t.get("substance", ""))
        elif t.get("natural") == "tree_row" and line: add("osm_treerow", line, t, "natural", "tree_row")
        elif "waterway" in t and line is not None and not poly: add("osm_water_l", line, t, "waterway", t["waterway"])
        elif "building" in t and poly: add("osm_buildings", poly, t, "building", t["building"])
        elif poly is not None:
            if t.get("natural") == "water" or t.get("waterway") == "riverbank" or t.get("landuse") in ("reservoir", "basin"):
                add("osm_water_a", poly, t, "water", t.get("water", "water"))
            elif "landuse" in t: add("osm_landuse", poly, t, "landuse", t["landuse"])
            elif "natural" in t: add("osm_landuse", poly, t, "natural", t["natural"])
            elif "leisure" in t: add("osm_landuse", poly, t, "leisure", t["leisure"])
            elif t.get("amenity") == "grave_yard": add("osm_landuse", poly, t, "landuse", "cemetery")
        elif "waterway" in t and line: add("osm_water_l", line, t, "waterway", t["waterway"])

    del osm
    for k, l in lyr.items():
        if feats[k]:
            ok, added = l.dataProvider().addFeatures(feats[k])
            if not ok or len(added) != len(feats[k]):
                raise RuntimeError(f"Failed writing {k}: {l.dataProvider().errors()}")
        l.updateExtents()
        fx = processing.run("native:fixgeometries", {"INPUT": l, "OUTPUT": "memory:"})["OUTPUT"] if l.geometryType() == 2 else l
        save(fx, k)
        feats[k].clear()


if __name__ == "__main__":
    import_base()
    import_protected()
    from build_vzfu import prepare_bpv_rasters
    prepare_bpv_rasters()
