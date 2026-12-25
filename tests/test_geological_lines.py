# SPDX-License-Identifier: GPL-3.0-only
"""Regression for repeated ArcGIS line records with independent coincident features."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from run_checks import output_paths, portable_exports, stamp
from source_catalog import distinct_lines


class GeologicalLines(unittest.TestCase):
    def test_only_exact_duplicates_are_skipped(self):
        line = {"id": 42, "geometry": {"type": "LineString", "coordinates": [[1, 0], [1, 2]]},
                "properties": {"a": 1, "b": "žula"}}
        duplicate = dict(line, properties={"b": "žula", "a": 1})
        inputs = [line, duplicate, dict(line, id=43), dict(line, properties={"a": 2}),
                  dict(line, geometry={"type": "LineString", "coordinates": [[1, 0], [3, 5]]})]
        raw = json.dumps(inputs)
        self.assertEqual(distinct_lines(inputs), [line, *inputs[2:]])
        self.assertEqual(json.dumps(inputs), raw)
        self.assertEqual(distinct_lines([]), [])


class ProjectFiles(unittest.TestCase):
    def test_relative_exports_keep_validation_and_do_not_rewrite_unmodified_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            name = "VZFU/A_UM_1_sirsie_vztahy"
            _, _, report = output_paths(root / "mapy", name)
            report.parent.mkdir(parents=True)
            report.write_text(json.dumps({"export": {"pdf_path": "D:/test/out.pdf", "dpi": 300},
                                          "validation": "passed"}), encoding="utf-8")
            portable_exports(root, [name])
            self.assertEqual(json.loads(report.read_bytes()), {
                "export": {"pdf_path": "mapy/" + name + ".pdf", "dpi": 300,
                           "png_path": "mapy/nahlad/" + name + ".png"}, "validation": "passed"})
            old = stamp(report)
            portable_exports(root, [name])
            self.assertEqual(stamp(report), old)
