# SPDX-License-Identifier: GPL-3.0-only
"""Wind statistics, archive handling and print outputs, offline."""
import csv
from datetime import datetime, timedelta
from io import BytesIO
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import wind_chart as chart
import wind_rose as wr
import windbreaks as wb


class AnalysisTests(unittest.TestCase):
    def test_north_wrap_and_opposite_winds(self):
        rose = wr.analyse([(6, a) for a in (359, 1, 360, 180)])
        self.assertAlmostEqual(rose.direction, 0)
        self.assertAlmostEqual(rose.belt, 90)
        self.assertEqual(rose.strong_counts[0], 3)
        self.assertEqual(rose.strong_counts[8], 1)
        self.assertGreater(rose.concentration, 0.99)
        south = wr.analyse([(6, a) for a in (179, 181, 180, 0)])
        self.assertAlmostEqual(south.direction, 180)
        self.assertAlmostEqual(south.belt, rose.belt)
        self.assertAlmostEqual(wr.analyse([(7, 45), (7, 225)]).belt, 135)

    def test_p90_ties_exclude_calms_and_ignore_lighter_winds(self):
        data = [(1, 0)] * 89 + [(5, 270)] * 10 + [(6, 90)]
        rose = wr.analyse(data + [(0, None)] * 5 + [(None, 345), (1, math.nan)])
        self.assertEqual((rose.valid, rose.calm, rose.p90), (105, 5, 5))
        self.assertEqual(sum(rose.all_counts), 100)
        self.assertEqual(sum(rose.strong_counts), 11)
        self.assertAlmostEqual(rose.direction, 270)
        self.assertAlmostEqual(rose.belt, 0)

    def test_ambiguous_or_missing_data_do_not_produce_a_bearing(self):
        for data in ([], [(0, 0)], [(6, 0), (6, 90)], [(1, 30), (5, 361)],
                     [(None, None)], [(math.inf, 5)], [(2, 45), (-1, 45)]):
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, "smer_vetra_deg"):
                wr.analyse(data)

    def test_report_contains_both_bearings_and_all_sectors(self):
        rose = wr.analyse([(7, 315)] * 10, grid=(48.5, 22.0))
        with tempfile.TemporaryDirectory() as tab:
            chart.write_report(rose, tab, "Test <A> & B")
            svg = ElementTree.parse(Path(tab) / "veterna_ruzica.svg")
            text = "".join(svg.getroot().itertext())
            for value in ("Test <A> & B", "315,0° / 135,0°", "45,0° / 225,0°", "Open-Meteo"):
                self.assertIn(value, text)
            with (Path(tab) / "veterna_ruzica.csv").open(encoding="utf-8-sig") as f:
                rows = list(csv.reader(f, delimiter=";"))
            self.assertEqual([r[0] for r in rows[1:17]], wr.SECTORS)
            self.assertEqual(rows[15][4], "10")


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.cache = Path(root.name)
        start = datetime(2024, 2, 29)
        self.enterContext(patch.object(wr, "START", start))
        self.enterContext(patch.object(wr, "END", start + timedelta(days=2)))
        self.fetch = self.enterContext(patch.object(wr, "urlopen"))
        self.response = {
            "latitude": 48.5, "longitude": 22.0, "utc_offset_seconds": 0,
            "hourly_units": {wr.SPEED: "m/s", wr.DIRECTION: "°"},
            "hourly": {"time": [(start + timedelta(hours=i)).isoformat() for i in range(48)],
                       wr.SPEED: [6] * 48, wr.DIRECTION: [0] * 24 + [90] * 24}}

    def test_filtered_months_reuse_the_full_archive(self):
        self.fetch.return_value = BytesIO(json.dumps(self.response).encode())
        first = wr.estimate(self.cache, 48.48, 22.03, [2])
        second = wr.estimate(self.cache, 48.48, 22.03, [3, 3])
        self.assertEqual((first.valid, first.direction, second.direction), (24, 0, 90))
        self.assertEqual(second.months, (3,))
        self.assertEqual(second.grid, (48.5, 22.0))
        self.fetch.assert_called_once()
        url = self.fetch.call_args.args[0].full_url
        self.assertIn("models=era5", url)
        self.assertIn("wind_speed_unit=ms", url)
        self.fetch.side_effect = OSError("offline")
        with self.assertRaisesRegex(RuntimeError, "smer_vetra_deg"):
            wr.estimate(self.cache, 48.18, 22.03, [3])

    def test_invalid_archive_never_cached(self):
        for bad in ({"utc_offset_seconds": 3600}, {"longitude": 25},
                    {"hourly_units": {wr.SPEED: "km/h", wr.DIRECTION: "°"}},
                    {"hourly": {**self.response["hourly"], wr.SPEED: []}},
                    {"hourly": {**self.response["hourly"], "time": ["2024-02-29T00:00"] * 48}}):
            self.fetch.return_value = BytesIO(json.dumps({**self.response, **bad}).encode())
            with self.assertRaises(RuntimeError):
                wr.estimate(self.cache, 48.48, 22.03)
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_offline_manual_or_disabled_and_invalid_months(self):
        for value in (False, None):
            self.assertEqual(wb.resolve(value, None, None, self.cache), (None, None))
        manual = {"smer_vetra_deg": 315, "mesiace_vetra": [3], "sirka_m": 16}
        self.assertEqual(wb.resolve(manual, None, None, self.cache), (wb.Settings(315, 16), None))
        for months in ([], [13], [0], [False], "3,4"):
            with self.assertRaises(ValueError):
                wr.estimate(self.cache, 48.48, 22.03, months)
        self.fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
