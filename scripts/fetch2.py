# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# DMR (WCS), cadastral zoning (WFS), OSM vectors, protected areas and peaks (Overpass)
import os, sys, json, urllib.request, urllib.parse, time
sys.path.insert(0, os.path.dirname(__file__))
from fetch import get, overpass_query, RAW, X0, Y0, X1, Y1
from site_cfg import DMR_EXT, cfg, qgis_paths
from osgeo import gdal
from qgis.core import QgsCoordinateTransform, QgsCoordinateReferenceSystem as CRS, QgsProject, QgsRectangle, QgsApplication

QgsApplication.setPrefixPath(qgis_paths()[0], True)
app = QgsApplication([], False); app.initQgis()
import atexit; atexit.register(app.exitQgis)   # bez exitQgis() QGIS na Linuxe pri skončení padá
def tr(rect, dst):
    t = QgsCoordinateTransform(CRS("EPSG:5514"), CRS(dst), QgsProject.instance())
    return t.transformBoundingBox(rect)

what = sys.argv[1:] or ["dmr", "kn", "osm", "prot", "ele"]

if "dmr" in what:
    out = os.path.join(RAW, "dmr.tif")
    if not os.path.exists(out):
        r = tr(QgsRectangle(DMR_EXT[0] - 200, DMR_EXT[1] - 200, DMR_EXT[2] + 200, DMR_EXT[3] + 200), "EPSG:3046")
        # Názvy osí WCS pre EPSG:3046.
        dc = get("https://inspirews.skgeodesy.sk/geoserver/el/ows?service=WCS&version=2.0.1&request=DescribeCoverage&coverageId=el__EL.GridCoverage").decode()
        import re
        labels = re.search(r'axisLabels="([^"]+)"', dc).group(1).split()
        print("axes", labels)
        # Súradnice QgsRectangle: x = východná, y = severná súradnica.
        ranges = {labels[0]: None, labels[1]: None}
        q = [("service", "WCS"), ("version", "2.0.1"), ("request", "GetCoverage"),
             ("coverageId", "el__EL.GridCoverage"), ("format", "image/tiff"),
             ("subset", "E(%f,%f)" % (r.xMinimum(), r.xMaximum())),
             ("subset", "N(%f,%f)" % (r.yMinimum(), r.yMaximum())), ("SCALEFACTOR", "0.5")]
        url = "https://inspirews.skgeodesy.sk/geoserver/el/ows?" + urllib.parse.urlencode(q)
        data = get(url, timeout=600)
        with open(out + ".part", "wb") as file:
            file.write(data)
        check = gdal.Open(out + ".part")
        if not check or not check.RasterCount:
            raise RuntimeError("WCS supplied no DMR raster")
        check = None
        os.replace(out + ".part", out)
        print("dmr bytes", len(data), data[:200] if len(data) < 2000 else "")

if "kn" in what:
    out = os.path.join(RAW, "katastre.geojson")
    cached_features = []
    if os.path.exists(out):
        with open(out, encoding="utf8") as f:
            cached_features = json.load(f).get("features", [])
    if not cached_features:
        r = tr(QgsRectangle(X0 - 9000, Y0 - 9000, X1 + 9000, Y1 + 9000), "EPSG:4326")
        q = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": "cp:CP.CadastralZoning",
             "outputFormat": "application/json", "srsName": "EPSG:5514",
             "bbox": "%f,%f,%f,%f,EPSG:4326" % (r.xMinimum(), r.yMinimum(), r.xMaximum(), r.yMaximum())}
        data = get("https://inspirews.skgeodesy.sk/geoserver/cp/ows?" + urllib.parse.urlencode(q), timeout=600)
        if not json.loads(data).get("features"):
            raise RuntimeError("Cadastral-zone WFS returned no features for the requested extent")
        open(out, "wb").write(data); print("kn bytes", len(data), data[:300])

if "osm" in what:
    out = os.path.join(RAW, "osm.json")
    if not os.path.exists(out):
        r = tr(QgsRectangle(X0 - 9000, Y0 - 9000, X1 + 9000, Y1 + 9000), "EPSG:4326")
        bb = "%f,%f,%f,%f" % (r.yMinimum(), r.xMinimum(), r.yMaximum(), r.xMaximum())
        ql = f"""[out:json][timeout:300];
(
 way["highway"]({bb});
 way["waterway"]({bb}); relation["waterway"]({bb});
 way["natural"~"water|wood|scrub|tree_row|wetland|grassland"]({bb});
 relation["natural"~"water|wood|wetland"]({bb});
 way["landuse"]({bb}); relation["landuse"]({bb});
 way["building"]({bb});
 way["railway"]({bb});
 way["power"="line"]({bb});
 way["man_made"="pipeline"]({bb});
 node["natural"="tree"]({bb});
 node["place"]({bb});
 way["leisure"]({bb});
 way["amenity"="grave_yard"]({bb});
);
out geom;"""
        data = overpass_query(ql)
        open(out, "wb").write(data); print("osm bytes", len(data))

def overpass(name, body, buf=9000):
    out = os.path.join(RAW, name + ".json")
    if os.path.exists(out): return
    r = tr(QgsRectangle(X0 - buf, Y0 - buf, X1 + buf, Y1 + buf), "EPSG:4326")
    bb = "%f,%f,%f,%f" % (r.yMinimum(), r.xMinimum(), r.yMaximum(), r.xMaximum())
    ql = "[out:json][timeout:300];\n(\n%s\n);\nout geom;" % body.replace("{bb}", bb)
    if name == "osm_ele":
        # Optional cross-check only. Bpv uses the official DVRM05 grid.
        data = overpass_query(ql, timeout=60, rounds=1)
    else:
        data = overpass_query(ql)
    open(out, "wb").write(data); print(name, "bytes", len(data))

if "prot" in what:   # chránené územia a Natura 2000 podľa OSM
    overpass("osm_protected", ' way["boundary"="protected_area"]({bb}); relation["boundary"="protected_area"]({bb});\n'
                              ' way["leisure"="nature_reserve"]({bb}); relation["leisure"="nature_reserve"]({bb});', 6000)
if "ele" in what:    # peaks with elevation – used to estimate the ellipsoidal -> Bpv offset of the DMR (step bpv)
    try:   # only a cross-check of the DVRM05 offset: not worth failing the run for
        overpass("osm_ele", ' node["natural"="peak"]["ele"]({bb});', 3000)
    except RuntimeError as e:
        print("WARNING: osm_ele skipped (%s); the Bpv offset comes from DVRM05 only" % e)
