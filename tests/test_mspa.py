"""MSPA (scripts/mspa.py) on small synthetic patterns; no QGIS needed."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from mspa import (  # noqa: E402
    BACKGROUND, BRANCH, BRIDGE, CORE, EDGE, ISLET, LOOP, MISSING, PERFORATION, class_areas, mspa,
)


def canvas(height=60, width=80):
    return np.zeros((height, width), bool)


def present(classes):
    return set(np.unique(classes).tolist())


class MspaTest(unittest.TestCase):
    def test_square_is_core_with_edge(self):
        image = canvas()
        image[10:40, 10:40] = True
        out = mspa(image, edge_width=2)
        self.assertEqual(present(out), {BACKGROUND, EDGE, CORE})
        self.assertEqual(out[25, 25], CORE)
        self.assertEqual(out[10, 25], EDGE)
        self.assertEqual(out[11, 25], EDGE)
        self.assertEqual(out[13, 25], CORE)
        self.assertTrue((out[~image] == BACKGROUND).all())
        self.assertTrue((out[image] != BACKGROUND).all())

    def test_small_blob_is_islet(self):
        image = canvas()
        image[5:8, 5:8] = True
        out = mspa(image, edge_width=2)
        self.assertTrue((out[image] == ISLET).all())

    def test_hole_gives_perforation(self):
        image = canvas()
        image[5:55, 5:55] = True
        image[25:30, 25:30] = False
        out = mspa(image, edge_width=2)
        self.assertEqual(out[24, 27], PERFORATION)
        self.assertEqual(out[5, 27], EDGE)

    def test_core_island_inside_a_hole_has_edge(self):
        image = canvas(80, 80)
        image[2:78, 2:78] = True
        image[15:65, 15:65] = False       # large hole
        image[30:50, 30:50] = True        # island with its own core
        out = mspa(image, edge_width=2)
        self.assertEqual(out[14, 40], PERFORATION)
        self.assertEqual(out[30, 40], EDGE)
        self.assertEqual(out[40, 40], CORE)

    def test_strip_between_two_cores_is_bridge(self):
        image = canvas()
        image[10:40, 2:22] = True
        image[10:40, 58:78] = True
        image[24:26, 22:58] = True
        out = mspa(image, edge_width=2)
        self.assertEqual(out[25, 40], BRIDGE)
        self.assertIn(BRIDGE | 2, present(out))      # transition through the edge

    def test_dead_end_is_branch(self):
        image = canvas()
        image[10:40, 2:22] = True
        image[24:26, 22:50] = True
        out = mspa(image, edge_width=2)
        self.assertEqual(out[25, 40], BRANCH)

    def test_strip_back_to_the_same_core_is_loop(self):
        image = canvas(60, 80)
        image[5:55, 2:30] = True
        image[8:10, 30:60] = True
        image[50:52, 30:60] = True
        image[8:52, 58:60] = True
        out = mspa(image, edge_width=2)
        self.assertEqual(out[30, 59], LOOP)

    def test_border_does_not_create_edge(self):
        image = np.ones((40, 40), bool)
        out = mspa(image, edge_width=3)
        self.assertTrue((out == CORE).all())

    def test_missing_data(self):
        image = canvas(40, 40)
        image[:, :20] = True
        valid = np.ones_like(image)
        valid[:, 20:] = False
        out = mspa(image, edge_width=3, valid=valid)
        self.assertTrue((out[:, 20:] == MISSING).all())
        self.assertEqual(out[20, 19], CORE)          # next to missing data, not an edge

    def test_class_areas(self):
        image = canvas()
        image[10:40, 10:40] = True
        areas = class_areas(mspa(image, edge_width=2), pixel_area=25.0)
        self.assertAlmostEqual(areas["core"] + areas["edge"], 900 * 25.0)

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            mspa(canvas(), edge_width=0)
        with self.assertRaises(ValueError):
            mspa(canvas(), connectivity=6)


if __name__ == "__main__":
    unittest.main()
