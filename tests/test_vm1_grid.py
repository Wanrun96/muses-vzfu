# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
import sys
import unittest

import numpy as np
from scipy import ndimage as ndi

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from vm1_grid import check_areas, clean, counts  # noqa: E402


class LandUseTests(unittest.TestCase):
    def test_components_across_blocks_match_direct_filter(self):
        mask = np.random.default_rng(42).random((519, 372)) > 0.6
        mask[220:270, 7:12] = True
        labels, n = ndi.label(mask)
        expected = np.zeros(n + 1, dtype=bool)
        expected[1:] = ndi.sum(mask, labels, range(1, n + 1)) >= 60
        self.assertTrue(np.array_equal(clean(mask, 60), expected[labels]))
        self.assertFalse(clean(np.zeros_like(mask), 10).any())

    def test_missing_or_shifted_class_fails_even_at_equal_total(self):
        cells = counts(np.array([[0, 1, 1], [1, 2, 0]], dtype=np.uint8), 4, chunk_rows=1)
        self.assertEqual(list(cells), [2, 3, 1, 0])
        areas = check_areas(cells, [(1, 1), (2, 1), (1, 2)])
        self.assertEqual(areas, {1: 3, 2: 1, 3: 0})
        for records in ([(1, 4)], [(1, 1), (2, 3)], [(1, 3), (2, float("nan"))], []):
            with self.assertRaises(ValueError):
                check_areas(cells, records)
        with self.assertRaises(ValueError):
            counts(np.array([[1, 4]], dtype=np.uint8), 4)
