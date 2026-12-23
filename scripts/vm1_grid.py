# SPDX-License-Identifier: GPL-3.0-only
"""Counts on the one-metre current land use grid, including large project areas."""
from collections import defaultdict
import math

import numpy as np
from scipy import ndimage as ndi


def counts(values, length, chunk_rows=256):
    """Bound the temporary intp conversion used by bincount on large images."""
    result = np.zeros(length, dtype=np.int64)
    for row in range(0, values.shape[0], chunk_rows):
        block = values[row:row + chunk_rows]
        if block.size and (block.min() < 0 or block.max() >= length):
            raise ValueError("Unexpected class index")
        result += np.bincount(block.ravel(), minlength=length)
    return result


def clean(mask, minpix):
    labels, size = ndi.label(mask)
    if not size:
        return mask
    keep = counts(labels, size + 1) >= minpix
    keep[0] = False
    return keep[labels]


def check_areas(cell_counts, features):
    """A dissolved polygon layer must preserve each class, even if its total area balances."""
    stored = defaultdict(float)
    for key, area in features:
        if key <= 0 or key >= len(cell_counts) or area <= 0 or not math.isfinite(area):
            raise ValueError(f"VM1: invalid class or area ({key}, {area})")
        stored[key] += area
    if not stored:
        raise ValueError("Empty VM1 layer")
    for key, expected in enumerate(cell_counts[1:], 1):
        if abs(stored[key] - expected) > 0.01:
            raise ValueError(f"VM1 class {key}: {stored[key]} m² saved versus {expected} cells")
    return dict(stored)
