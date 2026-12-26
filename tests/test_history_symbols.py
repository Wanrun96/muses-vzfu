# SPDX-License-Identifier: GPL-3.0-only
"""Regression tests for the 2 m III. VM detector, without QGIS or network services."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "scripts"), *sys.path]):
    from history_symbols import classify, density, distinct_grass, ink_mask, rings, scattered


def inked_sheet(tone=255):
    gray = np.full((400, 400), tone, np.uint8)
    y, x = np.indices(gray.shape)
    for cy in (120, 194, 268):
        for cx in (120, 194, 268):
            distance = (y-cy)**2 + (x-cx)**2
            gray[(distance >= 5**2) & (distance <= 10**2)] = 0
            gray[cy-10, :] = 0  # line connects the rings into a single component
    return gray


class SymbolTests(unittest.TestCase):
    def test_trees_touching_contours_are_detectable_on_gray_paper(self):
        for tone in (255, 158):
            with self.subTest(tone=tone):
                sheet = inked_sheet(tone)
                ink, paper = ink_mask(sheet)
                self.assertEqual(paper, tone)
                self.assertEqual(len(rings(ink)), 9)
                result, signs, qa = classify(sheet)
                self.assertEqual(result[39, 39], 1)
                self.assertEqual(qa["accepted_rings"], 9)
                self.assertEqual(len(signs["circles"]), 9)
                self.assertLess(qa["hatched_fraction"], .05)

    def test_linear_dots_and_single_symbols_are_insufficient(self):
        self.assertEqual(scattered([[90, k] for k in range(10, 290, 12)], 95, 21, True), [])
        self.assertEqual(scattered([[50, 20], [90, 90]], 130, 21), [])

    def test_no_second_class_for_an_already_detected_ring(self):
        marks = [[100, 100], [150, 100], [130, 140]]
        self.assertEqual(distinct_grass(marks, [[105, 100]]), [])
        self.assertEqual(distinct_grass(marks, [[90, 20]]), marks)

    def test_blank_scan_is_unknown_even_on_gray_paper(self):
        for tone in (255, 145, 0):
            with self.subTest(tone=tone):
                result, _, _ = classify(np.full((300, 410), tone, np.uint8))
                self.assertTrue(np.all(result == 4))

    def test_hachures_do_not_create_forest(self):
        sheet = np.full((450, 450), 255, np.uint8)
        sheet.reshape(450, 45, 10)[:, :, :6] = 0
        result, signs, _ = classify(sheet)
        self.assertFalse(signs["circles"])
        self.assertEqual(result[45, 45], 4)
        self.assertFalse(np.any(result == 1))

    def test_grid_size_and_strip_seam(self):
        sheet = np.full((1025, 425), 255, np.uint8)
        sheet[574:974, :400] = inked_sheet()
        result, _, qa = classify(sheet)
        self.assertEqual(result.shape, (205, 85))
        self.assertEqual(qa["accepted_rings"], 9)

    def test_disk_includes_edge_but_does_not_wrap(self):
        count = density([[0, 0], [1, 1], [0, 15]], (8, 8), 3)
        self.assertEqual(count[0, 0], 3)
        self.assertEqual(count[0, 4], 1)
        self.assertEqual(count[-1, -1], 0)
