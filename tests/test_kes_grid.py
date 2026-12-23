# SPDX-License-Identifier: GPL-3.0-only
"""Check KES area and score accounting against direct per-cell calculations."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from kes_grid import changes, scores  # noqa: E402


class StabilityTests(unittest.TestCase):
    def test_long_codes_and_multiple_polygons_retain_their_identity(self):
        land = np.array([[1, 1, 5], [2, 1, 1]], dtype=np.int16)
        inside = np.array([[True, True, True], [True, True, False]])
        current = scores(land, {1: 1, 2: 3, 5: 4})
        proposed = np.maximum(current, 3)
        labels = {"biokoridor A": 1, "biokoridor B": 2, "outside": 3}
        tags = np.array([[1, 2, 2], [2, 1, 3]], dtype=np.uint32)
        result = changes(tags, labels, land, inside, current, proposed, 0.0004)
        self.assertEqual(len(result), 2)
        self.assertAlmostEqual(result["biokoridor A"]["arable_ha"], 0.0008)
        self.assertAlmostEqual(result["biokoridor B"]["arable_ha"], 0.0004)
        self.assertAlmostEqual(sum(x["dS"] for x in result.values()), 0.0024)

    def test_scores_match_lookup_without_object_arrays(self):
        grid = np.arange(19, dtype=np.int16).reshape(1, 19)
        scale = {1: 1, 2: 3, 5: 4, 8: 5, 11: 0}
        result = scores(grid, scale)
        self.assertTrue(np.array_equal(result, [[scale.get(k, 1) for k in range(19)]]))
        self.assertEqual(result.nbytes, grid.size)
        with self.assertRaises(ValueError):
            scores(grid, {2: 6})
