# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Download WMS preview images of the obvod for interpretation
import io
import re
import sys
import urllib.parse
from functools import partial
from pathlib import Path

from fetch import RAW, cached_tile, clear_tiles, get, save_bytes
from PIL import Image
from site_cfg import BBOX
from source_catalog import WMS_UNAVAILABLE, ServiceUnavailable, stop_for_service

D = Path(RAW) / "img"
D.mkdir(exist_ok=True)
X0, Y0, X1, Y1 = BBOX
SV = {"hm3": ("https://zbgisws.skgeodesy.sk/hm_III_vm/service.svc/get", "1"),
      "zmsr": ("https://zbgisws.skgeodesy.sk/zmsr_wms/service.svc/get", None),
      "orto": ("https://zbgisws.skgeodesy.sk/zbgis_ortofoto_wms/service.svc/get", "1")}


def caps(url):
    path = D / "zmsr.capabilities.xml"
    data = path.read_bytes() if path.is_file() else get(url + "?service=WMS&request=GetCapabilities")
    names = re.findall(r"<Name>(?:<!\[CDATA\[)?([^<\]]*)", data.decode("utf8"))
    if len(names) < 2 or not names[1]:
        raise ValueError("ZBGIS: neplatná odpoveď GetCapabilities.")
    if not path.is_file():
        save_bytes(path, data)
    return names[1]


def tile_image(data, tw, th):
    with Image.open(io.BytesIO(data)) as tile:
        if tile.size != (tw, th):
            raise ValueError(f"WMS: invalid tile dimensions {tile.size}")
        return tile.convert("RGB")


def preview(k):
    target = D / (k + ".jpg")
    tiles = D / (k + ".tiles")
    w, h = round((X1 - X0) / 2), round((Y1 - Y0) / 2)
    if target.is_file():
        with Image.open(target) as cached:
            cached.load()
            if cached.size == (w, h):
                print("skip", k)
                return
    url, layer = SV[k]
    if layer is None:
        layer = caps(url)
    size = 2000
    mos = Image.new("RGB", (w, h), "white")
    sx, sy = (X1 - X0) / w, (Y1 - Y0) / h
    for ty in range(0, h, size):
        for tx in range(0, w, size):
            tw, th = min(size, w - tx), min(size, h - ty)
            bx0, by1 = X0 + tx * sx, Y1 - ty * sy
            q = {"SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap", "LAYERS": layer, "STYLES": "",
                 "SRS": "EPSG:5514", "BBOX": f"{bx0:f},{by1 - th * sy:f},{bx0 + tw * sx:f},{by1:f}",
                 "WIDTH": tw, "HEIGHT": th, "FORMAT": "image/jpeg"}
            query = url + "?" + urllib.parse.urlencode(q)
            tile = cached_tile(tiles, query, get, partial(tile_image, tw=tw, th=th))
            mos.paste(tile, (tx, ty))
    temp = target.with_suffix(".jpg.part")
    mos.save(temp, format="JPEG", quality=92)
    temp.replace(target)
    clear_tiles(tiles)
    print(k, w, h)


def main(names):
    for name in names:
        try:
            preview(name)
        except ServiceUnavailable as exc:
            stop_for_service(WMS_UNAVAILABLE, f"Obrazové podklady ZBGIS (WMS) sú nedostupné: {name}.", exc)


if __name__ == "__main__":
    main(sys.argv[1:] or ["hm3", "zmsr", "orto"])
