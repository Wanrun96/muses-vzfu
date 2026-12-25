# SPDX-License-Identifier: GPL-3.0-only
"""Verify that a VÚPOP supplement keeps the original working sheets intact."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import completion_report as completion
import run_checks as qa
from partial_catalog import SKIPPED, SUPPORTED


class CompletionTests(unittest.TestCase):
    def test_require_unchanged_originals_on_completion_and_republication(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            hashes = {}
            for sheet in SUPPORTED:
                for path in qa.output_paths(root / "mapy", sheet):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(sheet.encode())
                    hashes[path.relative_to(root).as_posix()] = qa.digest(path)
            report = root / "tabulky/project_qa.json"
            report.parent.mkdir()
            for mode in ("without-vupop", "completed-vupop"):
                qa.write_json(report, {"mode": mode, "outputs": hashes})
                completion.verify_originals(root)
            for path in qa.output_paths(root / "mapy", SUPPORTED[-1]):
                path.write_bytes(b"modified")
                with self.assertRaisesRegex(ValueError, "zmenil"):
                    completion.verify_originals(root)
                path.write_bytes(SUPPORTED[-1].encode())
            qa.write_json(report, {"mode": "full", "outputs": hashes})
            with self.assertRaises(ValueError):
                completion.verify_originals(root)

    def test_report_lists_exactly_the_new_sheets_and_names_unchanged_data(self):
        text = "\n".join(completion.scope_lines())
        self.assertEqual(text.count("](mapy/"), 10)
        for sheet in SKIPPED:
            self.assertIn(f"](mapy/{sheet}.pdf)", text)
        for phrase in ("29", "VM 1", "bez LPIS", "KES", "SZO", "OP 6", "prekrývať", "vetrolamov", "bez nového výpočtu"):
            self.assertIn(phrase, text)
