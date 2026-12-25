# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# DMR (WCS), cadastral zoning (WFS), OSM vectors, protected areas and peaks (Overpass)
import re
import sys
import urllib.parse
from pathlib import Path

from cadastral import read_zones
from fetch import RAW, X0, X1, Y0, Y1, get, osm_elements
from osgeo import gdal
from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsProject,
    QgsRectangle,
)
from site_cfg import DMR_EXT, qgis_paths
from source_catalog import DMR_UNAVAILABLE, ServiceUnavailable, stop_for_service

WCS = "https://inspirews.skgeodesy.sk/geoserver/el/ows?"


def tr(rect, dst):
    t = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:5514"), QgsCoordinateReferenceSystem(dst),
                               QgsProject.instance())
    return t.transformBoundingBox(rect)


def check_dmr(path):
    # A truncated TIFF can still have a valid header. Decode it in bounded strips.
    raster = gdal.Open(str(path))
    if (raster is None or raster.GetDriver().ShortName != "GTiff" or not raster.RasterCount
            or not raster.GetProjection() or raster.GetGeoTransform(can_return_null=True) is None):
        raise ValueError(f"WCS: neplatný výškový raster DMR: {path.name}")
    band = raster.GetRasterBand(1)
    for row in range(0, raster.RasterYSize, 256):
        if not band.ReadRaster(0, row, raster.RasterXSize, min(256, raster.RasterYSize - row)):
            raise ValueError(f"WCS: neúplný výškový raster DMR: {path.name}")


def download_dmr():
    out = Path(RAW) / "dmr.tif"
    if out.is_file():
        check_dmr(out)
        return
    r = tr(QgsRectangle(DMR_EXT[0] - 200, DMR_EXT[1] - 200, DMR_EXT[2] + 200, DMR_EXT[3] + 200), "EPSG:3046")
    try:
        # Keep the cheap availability check before requesting a large raster.
        descriptor = get(WCS + "service=WCS&version=2.0.1&request=DescribeCoverage&coverageId=el__EL.GridCoverage",
                         tries=2, timeout=30).decode()
        labels = re.search(r'axisLabels="([^"]+)"', descriptor)
        if labels is None or len(labels.group(1).split()) < 2:
            raise ValueError("WCS: neplatná odpoveď DescribeCoverage.")
        query = [("service", "WCS"), ("version", "2.0.1"), ("request", "GetCoverage"),
                 ("coverageId", "el__EL.GridCoverage"), ("format", "image/tiff"),
                 ("subset", f"E({r.xMinimum():f},{r.xMaximum():f})"),
                 ("subset", f"N({r.yMinimum():f},{r.yMaximum():f})"), ("SCALEFACTOR", "0.5")]
        data = get(WCS + urllib.parse.urlencode(query), timeout=600, tries=2)
    except ServiceUnavailable as exc:
        stop_for_service(DMR_UNAVAILABLE, "Služba výškového modelu ÚGKK (WCS) neodpovedá. Chýba DMR.", exc)
    temp = out.with_suffix(".tif.part")
    temp.write_bytes(data)
    check_dmr(temp)
    temp.replace(out)
    print("dmr bytes", len(data))


def overpass(name, body, buf=9000):
    r = tr(QgsRectangle(X0 - buf, Y0 - buf, X1 + buf, Y1 + buf), "EPSG:4326")
    bb = f"{r.yMinimum():f},{r.xMinimum():f},{r.yMaximum():f},{r.xMaximum():f}"
    ql = "[out:json][timeout:300];\n(\n{}\n);\nout geom;".format(body.replace("{bb}", bb))
    optional = name == "osm_ele"
    osm_elements(Path(RAW) / (name + ".json"), ql, timeout=60 if optional else 600,
                 optional=optional, read_back=False)


def main(what):
    if "dmr" in what:
        download_dmr()
    if "kn" in what:
        r = tr(QgsRectangle(X0 - 9000, Y0 - 9000, X1 + 9000, Y1 + 9000), "EPSG:4326")
        read_zones(RAW, get, bbox=(r.xMinimum(), r.yMinimum(), r.xMaximum(), r.yMaximum()))
    if "osm" in what:
        overpass("osm", """ way["highway"]({bb});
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
 way["amenity"="grave_yard"]({bb});""")
    if "prot" in what:
        overpass("osm_protected", ' way["boundary"="protected_area"]({bb}); relation["boundary"="protected_area"]({bb});\n'
                                  ' way["leisure"="nature_reserve"]({bb}); relation["leisure"="nature_reserve"]({bb});', 6000)
    if "ele" in what:
        # Optional cross-check only. Bpv uses the official DVRM05 grid.
        try:
            overpass("osm_ele", ' node["natural"="peak"]["ele"]({bb});', 3000)
        except RuntimeError as exc:
            print(f"WARNING: osm_ele skipped ({exc}); the Bpv offset comes from DVRM05 only")


if __name__ == "__main__":
    QgsApplication.setPrefixPath(qgis_paths()[0], True)
    app = QgsApplication([], False)
    app.initQgis()
    try:
        gdal.UseExceptions()
        main(sys.argv[1:] or ["dmr", "kn", "osm", "prot", "ele"])
    finally:
        app.exitQgis()
