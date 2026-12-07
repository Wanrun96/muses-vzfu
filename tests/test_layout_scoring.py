"""QGIS-independent tests of candidate scoring."""

import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from layout_engine.engine import create_candidates  # noqa: E402
from layout_engine.models import LayoutConfig  # noqa: E402
from layout_engine.scoring import (  # noqa: E402
    legend_readability,
    score_candidates,
    visual_balance,
)


class ScoringTests(unittest.TestCase):
    def test_balance_is_maximal_for_matching_aspect(self):
        self.assertEqual(visual_balance(2.0, 2.0), 1.0)
        self.assertLess(visual_balance(4.0, 1.0), visual_balance(2.0, 1.0))

    def test_more_legend_columns_reduce_readability(self):
        config = LayoutConfig()
        self.assertGreater(
            legend_readability(config, 1), legend_readability(config, 3)
        )

    def test_scores_are_bounded_by_weight_sum(self):
        config = LayoutConfig()
        candidates = create_candidates((0, 0, 8000, 6000), 4.0e7, 25000, config)
        self.assertTrue(candidates)
        for candidate in candidates:
            self.assertGreater(candidate.score, 0)
            self.assertLessEqual(candidate.score, 1.0 + 1e-9)

    def test_rescoring_is_idempotent(self):
        config = LayoutConfig()
        candidates = create_candidates((0, 0, 8000, 6000), 4.0e7, 25000, config)
        reset = [replace(item, score=0.0) for item in candidates]
        self.assertEqual(score_candidates(reset, 8000 / 6000, config), candidates)

    def test_empty_input(self):
        self.assertEqual(score_candidates([], 1.0, LayoutConfig()), [])


if __name__ == "__main__":
    unittest.main()
