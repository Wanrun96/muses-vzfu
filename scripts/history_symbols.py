# SPDX-License-Identifier: GPL-3.0-only
"""Evidence from the monochrome III. VM mosaic at 2 m/px, independent of present land use."""
import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree


def ink_mask(gray):
    """Estimate the paper tone on a coarse grid. Interpolate across scan seams."""
    h, w = gray.shape
    tile = 256
    paper = np.empty(((h + tile - 1) // tile, (w + tile - 1) // tile), np.float32)
    for (i, j) in np.ndindex(paper.shape):
        patch = gray[i*tile:(i+1)*tile:4, j*tile:(j+1)*tile:4]
        paper[i, j] = np.percentile(patch, 97)
    thresholds = np.clip(paper * (160 / 255), 65, 160)
    if thresholds.min() == thresholds.max():
        mask = gray < thresholds[0, 0]
    else:
        # Only one row of tile centres at full resolution, even for large sites.
        x = (np.arange(w) + .5) / tile - .5
        rows = np.array([np.interp(x, np.arange(len(row)), row) for row in thresholds], np.float32)
        mask = np.empty_like(gray, dtype=bool)
        for y in range(h):
            t = np.clip((y + .5) / tile - .5, 0, len(rows) - 1)
            lo = int(t)
            mask[y] = gray[y] < rows[lo] + (t-lo) * (rows[min(lo+1, len(rows)-1)] - rows[lo])
    return mask, float(np.median(paper))


def components(mask, white=False, opening=False):
    """Bound label memory. Each small object belongs to the strip containing its centre."""
    for start in range(0, len(mask), 768):
        offset = max(0, start - 56)
        part = mask[offset:start + 768 + 56]
        if opening:
            part = ndi.binary_opening(part, np.ones((3, 3), bool))
        labels, _ = ndi.label(~part if white else part, None if white else np.ones((3, 3)))
        for number, slices in enumerate(ndi.find_objects(labels), 1):
            if slices is None:
                continue
            y, x = slices
            h, w = y.stop - y.start, x.stop - x.start
            if min(h, w) < 4 or max(h, w) > 46:
                continue
            cy = offset + (y.start + y.stop - 1) / 2
            if start <= cy < start + 768:
                yield cy, (x.start + x.stop - 1) / 2, h, w, labels[slices], number


def rings(mask):
    """Find the light centre even when a ring touches a contour, label or hatch."""
    points = []
    for y, x, h, w, _, _ in components(mask, white=True):
        if max(h, w) > 15 or min(h, w) < .65 * max(h, w):
            continue
        if min(y, x, mask.shape[0]-y, mask.shape[1]-x) >= 21:
            points.append((y, x, (w+h)/4))
    if not points:
        return np.empty((0, 2))
    t = np.arange(24) * (2*np.pi / 24)
    p = np.asarray(points)

    def ink(radius):
        yy = np.rint(p[:, 0, None] + radius[:, None]*np.sin(t)).astype(np.intp)
        xx = np.rint(p[:, 1, None] + radius[:, None]*np.cos(t)).astype(np.intp)
        return mask[yy, xx].mean(axis=1)

    r = p[:, 2]
    # Two dark annuli and a mostly light exterior reject letter counters and hatch gaps.
    keep = ((ink(.55*r) < .15) & (ink(r+1.5) > .84) & (ink(r+3.5) > .70)
            & (ink(r+8) + ink(r+11) < .70))
    return p[keep, :2]


def scattered(points, radius, spacing, reject_chain=False):
    """Require a group of similar signs spanning two directions, not a row of dots."""
    pts = np.asarray(points, dtype=float).reshape(-1, 2)
    if len(pts) < 3:
        return []
    tree = cKDTree(pts)
    keep = np.zeros(len(pts), bool)
    for i, ids in enumerate(tree.query_ball_tree(tree, radius)):
        if len(ids) < 3:
            continue
        v = pts[ids] - pts[i]
        dist = np.linalg.norm(v, axis=1)
        if reject_chain and np.count_nonzero((dist > 0) & (dist < spacing)) >= 2:
            continue
        v = v[dist >= spacing]
        if len(v) < 2:
            continue
        a = np.arctan2(v[:, 0], v[:, 1])
        keep[i] = np.max(np.abs(np.sin(a[:, None] - a))) > .55
    # Scraps of lettering can otherwise leave one isolated pair after filtering.
    chosen = pts[keep]
    if len(chosen) < 3:
        return []
    counts = cKDTree(chosen).query_ball_point(chosen, radius, return_length=True)
    return chosen[counts >= 3].tolist()


def other_marks(mask):
    dots, houses, grass = [], [], []
    for y, x, h, w, patch, number in components(mask):
        if min(h, w) < 8 or max(h, w) > 46:
            continue
        pixels = np.count_nonzero(patch == number)
        fill = pixels / (h*w)
        if 8 <= max(h, w) <= 24 and max(h, w) <= 1.5*min(h, w) and fill > .60 and pixels <= 180:
            obj = patch == number
            if ndi.binary_fill_holes(obj).sum() - pixels < 3:
                dots.append((y, x))
        elif max(h, w) >= 12 and min(h, w) >= 9 and fill > .70 and pixels >= 90:
            obj = patch == number
            if ndi.binary_fill_holes(obj).sum() - pixels < 3:
                houses.append((y, x))
    for y, x, h, w, patch, number in components(mask, opening=True):
        if not (11 <= h <= 27 and 18 <= w <= 42 and 1.2 <= w/h <= 2.6):
            continue
        obj = patch == number
        pixels = np.count_nonzero(obj)
        if 140 <= pixels <= 560 and pixels/(h*w) >= .42 and pixels >= .85*ndi.binary_fill_holes(obj).sum():
            grass.append((y, x))
    return scattered(dots, 95, 21, True), scattered(grass, 170, 23), houses


def density(points, shape, radius, cell=5):
    """Exact counts in a disk on the 10 m grid, including its edge."""
    from scipy.signal import fftconvolve
    grid = np.zeros(shape, np.float32)
    if not len(points):
        return grid
    y, x = np.asarray(points).T
    np.add.at(grid, ((y//cell).astype(int), (x//cell).astype(int)), 1)
    r = int(radius)
    yy, xx = np.ogrid[-r:r+1, -r:r+1]
    disk = (xx*xx + yy*yy <= radius*radius).astype(np.float32)
    return np.rint(fftconvolve(grid, disk, mode="same"))


def distinct_grass(grass, circles):
    """Opening can split a tree ring from a line and count it again as meadow."""
    if not len(grass) or not len(circles):
        return grass
    keep = cKDTree(circles).query(grass)[0] > 10
    if keep.all():
        return grass
    # A rejected duplicate must not supply a neighbour for a surviving sign.
    return scattered(np.asarray(grass)[keep], 170, 23)


def clean(mask, close_r, open_r, minimum):
    m = ndi.binary_closing(mask, iterations=close_r)
    m = ndi.binary_opening(m, iterations=open_r)
    labels, _ = ndi.label(m)
    sizes = np.bincount(labels.ravel())
    sizes[0] = 0
    return sizes[labels] >= minimum


def classify(gray, threshold=.30, opening_m=80):
    if not 0 < threshold < 1 or not 0 <= opening_m < 10000:
        raise ValueError("Invalid history hatching settings")
    dark, tone = ink_mask(gray)
    cell = 5
    shape = tuple((n + cell - 1)//cell for n in gray.shape)
    # Average the proportion of ink over 100 m, sampled at the centre of each grid cell.
    padded = np.pad(dark, [(0, -n % cell) for n in gray.shape], mode="edge")
    cover = padded.reshape(shape[0], cell, shape[1], cell).mean((1, 3), dtype=np.float32)
    del padded
    dense = ndi.uniform_filter(cover, 10) > threshold
    hatch = ndi.binary_opening(dense, iterations=max(1, round(opening_m/10)))
    # Featureless paper and missing tiles provide no historical evidence.
    empty = ndi.maximum_filter(cover, 41) == 0
    if dark.all():
        # A uniformly black tile has no paper contrast. Morphological opening
        # alone would leave unmarked corners on an otherwise opaque sheet.
        empty[:] = True
    candidates = rings(dark)
    circles = scattered(candidates, 130, 21)
    dots, grass, houses = other_marks(dark)
    grass = distinct_grass(grass, circles)
    forest = clean((density(circles, shape, 15) >= 2) |
                   ((density(dots, shape, 10) >= 3) & ~hatch), 8, 4, 120)
    pasture = clean((density(grass, shape, 20) >= 2) & ~forest & ~hatch, 6, 3, 120)
    buildings = clean((density(houses, shape, 8) >= 3) & ~forest & ~hatch, 2, 1, 8)
    classes = np.zeros(shape, np.uint8)
    classes[hatch | empty] = 4
    classes[pasture & ~hatch] = 2
    classes[buildings & ~hatch] = 3
    classes[forest] = 1
    classes[empty] = 4
    return classes, dict(circles=circles, coniferous=dots, signs=grass, houses=houses), {
        "paper_p97_median": tone, "ink_fraction": float(dark.mean()),
        "hatched_fraction": float(hatch.mean()), "blank_fraction": float(empty.mean()),
        "ring_candidates": len(candidates), "accepted_rings": len(circles),
        "cell_m": 10, "source_pixel_m": 2,
    }
