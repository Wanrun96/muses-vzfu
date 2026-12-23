# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
# Download WMS preview images of the obvod for interpretation
import sys, os, urllib.parse
import io
from PIL import Image
sys.path.insert(0, os.path.dirname(__file__))
from fetch import get, RAW
from site_cfg import BBOX
D = os.path.join(RAW, "img"); os.makedirs(D, exist_ok=True)
X0, Y0, X1, Y1 = BBOX
SV = {"hm3": ("https://zbgisws.skgeodesy.sk/hm_III_vm/service.svc/get", "1"),
      "zmsr": ("https://zbgisws.skgeodesy.sk/zmsr_wms/service.svc/get", None),
      "orto": ("https://zbgisws.skgeodesy.sk/zbgis_ortofoto_wms/service.svc/get", "1")}
def caps(u):
    import re
    x = get(u + "?service=WMS&request=GetCapabilities").decode("utf8", "ignore")
    return re.findall(r"<Name>(?:<!\[CDATA\[)?([^<\]]*)", x)
for k in (sys.argv[1:] or ["hm3", "zmsr", "orto"]):
    target = os.path.join(D, k + ".jpg")
    w, h = int(round((X1 - X0) / 2)), int(round((Y1 - Y0) / 2))
    if os.path.exists(target):
        try:
            with Image.open(target) as cached:
                cached.load()
                if cached.size == (w, h):
                    print("skip", k)
                    continue
        except OSError:
            pass
    u, l = SV[k]
    if l is None:
        n = caps(u); print(k, n); l = n[1]
    # WMS mozaika z dlaždíc s rozmerom najviac 2000 px.
    T = 2000; mos = Image.new("RGB", (w, h), "white"); sx = (X1 - X0) / w; sy = (Y1 - Y0) / h
    for ty in range(0, h, T):
        for tx in range(0, w, T):
            tw, th = min(T, w - tx), min(T, h - ty)
            bx0 = X0 + tx * sx; by1 = Y1 - ty * sy
            q = {"SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap", "LAYERS": l, "STYLES": "", "SRS": "EPSG:5514",
                 "BBOX": "%f,%f,%f,%f" % (bx0, by1 - th * sy, bx0 + tw * sx, by1), "WIDTH": tw, "HEIGHT": th, "FORMAT": "image/jpeg"}
            data = get(u + "?" + urllib.parse.urlencode(q), timeout=300)
            try:
                tile = Image.open(io.BytesIO(data))
                if tile.size != (tw, th):
                    raise ValueError(f"WMS {k}: invalid tile dimensions {tile.size}")
                mos.paste(tile.convert("RGB"), (tx, ty))
            except OSError:
                raise SystemExit("WMS %s vrátil chybu: %s" % (k, data[:300]))
    mos.save(target + ".part", format="JPEG", quality=92)
    os.replace(target + ".part", target)
    print(k, w, h)
