# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""III. VM (B_UM-7). Class 0 is unsigned, class 4 has insufficient evidence."""
import json
from pathlib import Path

import numpy as np
from osgeo import osr
from PIL import Image

from history_symbols import classify
from raster_io import save_classes


def detect(source, bbox, raster, preview, threshold=.30, opening_m=80):
    x0, y0, x1, y1 = bbox
    with Image.open(source) as scan:
        if scan.size != (round((x1-x0)/2), round((y1-y0)/2)):
            raise ValueError(f"{source}: expected the III. VM mosaic at 2 m/pixel for this boundary")
        gray = np.asarray(scan.convert("L"), dtype=np.uint8)
    classes, marks, qa = classify(gray, threshold, opening_m)
    print("III. VM", qa, {k: len(v) for k, v in marks.items()})
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(5514)
    save_classes(raster / "hist_trieda.tif", classes, (x0, 10, 0, y1, 0, -10), srs.ExportToWkt())
    for name, data in [("hist_znacky", marks), ("hist_scan_qa", qa)]:
        (raster / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
    # Keep manual pixel traces aligned with the original 1600 px preview.
    h, w = gray.shape
    size = (1600, max(1, int(1600*h/w)))
    base = np.asarray(Image.fromarray(gray).resize(size), dtype=np.float32)
    codes = np.asarray(Image.fromarray(classes).resize(size, Image.Resampling.NEAREST))
    rgb = np.repeat(base[:, :, None], 3, axis=2)
    for code, color in enumerate(((40, 140, 40), (200, 200, 60), (200, 60, 60), (200, 80, 200)), 1):
        alpha = .15 if code == 4 else .45
        selected = codes == code
        rgb[selected] = (1-alpha)*rgb[selected] + alpha*np.array(color)
    Image.fromarray(rgb.astype(np.uint8)).save(preview)


if __name__ == "__main__":
    from site_cfg import BBOX, RAST, RAW, cfg
    folder = Path(RAW) / "img"
    detect(folder / "hm3.jpg", BBOX, Path(RAST), folder / "hist_kontrola.png",
           float(cfg("historia.necitatelne_prah", .30)), float(cfg("historia.necitatelne_otvorenie_m", 80)))
