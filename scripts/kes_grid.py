# SPDX-License-Identifier: GPL-3.0-only
"""Ecological-stability raster bookkeeping. Keep names outside pixel arrays."""
import numpy as np


def scores(land_use, scale):
    if land_use.size == 0 or land_use.min() < 0:
        raise ValueError("Invalid land-use raster")
    values = np.array([scale.get(k, 1) for k in range(int(land_use.max()) + 1)])
    if not np.all(np.isin(values, range(6))):
        raise ValueError("Ecological stability scores must be integers in [0,5]")
    return values.astype(np.int8)[land_use]


def changes(tags, identifiers, land_use, inside, current, proposed, cell_ha):
    """Count only cells of the effective proposal after applying overlay priority."""
    result = {}
    delta = proposed - current
    arable = land_use == 1
    for name in sorted(identifiers):
        mask = (tags == identifiers[name]) & inside
        if mask.any():
            result[name] = dict(arable_ha=float(np.count_nonzero(mask & arable) * cell_ha),
                                dS=float(np.sum(delta, where=mask, dtype=np.int64) * cell_ha))
    return result
