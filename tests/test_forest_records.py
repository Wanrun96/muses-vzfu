# SPDX-License-Identifier: GPL-3.0-only
"""MÚSES evidence records, including previously generated ev.json structures."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from muses_records import centre_code, render_records  # noqa: E402
from ppv_presets import _height_preset, saved_rules  # noqa: E402


class ForestRecords(unittest.TestCase):
    def setUp(self):
        self.site = {"ku": {"nazov": "Ždiar", "kod": "874132", "okres": "Poprad"}}
        self.record = {
            "nazov": "lesný komplex", "stav": "orientačný prvok RÚSES", "popis": "",
            "dlzka": 9812, "sirka": None, "Y": 335662, "X": 1174743, "area": 100,
            "vm": {"Lesy": 85, "Kroviny": 12, "Iné": 3},
            "ppv": {"Fms": 78, "Fs": 22}, "geo": {}, "vazby": ["MBc 1"],
            "arable_edge_ha": 0.0, "zosuv_ha": 0.0, "r6_m": 99999,
            "bpej": None, "tpk": None,
        }

    def sheet(self, code, *, partial=True):
        rules = _height_preset(1110)
        names = {r["kod"]: r["nazov"] for r in rules}
        return "\n".join(render_records(
            {code: self.record}, self.site, names, rules, {5: "Lesy", 6: "Kroviny"}, partial
        ))

    def test_default_forest_axis_is_not_a_stream(self):
        sheet = self.sheet("RBk L")
        self.assertIn("regionálny biokoridor (RBk), terestrický", sheet)
        self.assertIn("dlhšia os približne 9,8 km", sheet)
        self.assertIn("približne 97 % plochy", sheet)
        self.assertIn("Horské ihličnaté lesy", sheet)
        self.assertIn("nehodnotené, bez údajov VÚPOP", sheet)
        self.assertNotRegex(sheet, "potok|brehov|hydrick|priepust|koryto|zosuv|orná pôda")

    def test_configured_regional_biocentre_has_area_only(self):
        self.site["muses"] = {"lesny_komplex": {"kod": "RBc MK"}}
        self.record.update(nazov="Malé Karpaty", bpej={"2345678|4": 0.7}, tpk={"T1": 0.7})
        self.assertTrue(centre_code("RBc MK"))
        self.assertFalse(centre_code("RBk L"))
        sheet = self.sheet("RBc MK", partial=False)
        self.assertIn("|Kategória a význam|regionálne biocentrum (RBc)|", sheet)
        self.assertIn("|Rozmery|100,00 ha|", sheet)
        self.assertIn("2345678 (sk. 4) 0,70 ha", sheet)
        self.assertNotRegex(sheet, "biokoridor|dlhšia os|potok|brehov|koryto")

    def test_custom_terrestrial_code_and_measured_risks(self):
        self.site["muses"] = {"lesny_komplex": {"kod": "RBk 8"}}
        self.record.update(nazov="Hrebeň", arable_edge_ha=0.4, zosuv_ha=2.37)
        sheet = self.sheet("RBk 8")
        self.assertIn("terestrický", sheet)
        self.assertIn("orná pôda", sheet)
        self.assertIn("2,37 ha", sheet)
        self.assertNotIn("potok", sheet)

    def test_wooded_watercourse_still_hydric(self):
        self.site["muses"] = {"lesny_komplex": {"kod": "RBk 8"}}
        self.record.update(nazov="Biela", sirka=30, stav="existujúci")
        for code in ("RBk 5", "MBk 1"):
            with self.subTest(code=code):
                sheet = self.sheet(code)
                self.assertIn("hydrický", sheet)
                self.assertIn("šírka 30 m", sheet)
                self.assertIn("brehových porastov", sheet)
                self.assertNotIn("terestrický", sheet)

    def test_manual_text_category_and_links_take_priority(self):
        self.site["evidencne_listy"] = {
            "kategorie": {"RBk": "Spoločná", "RBk L": "Vlastná kategória"},
            "texty": {"RBk L": ["Opis", "Ohrozenia", "Opatrenia", "Regionálne väzby"]},
        }
        sheet = self.sheet("RBk L")
        self.assertIn("|Kategória a význam|Vlastná kategória|", sheet)
        self.assertIn("|Charakteristika|Opis|", sheet)
        self.assertIn("|Ohrozenia a stresové faktory|Ohrozenia|", sheet)
        self.assertIn("|Navrhované opatrenia|Opatrenia|", sheet)
        self.assertIn("|Väzby na iné prvky ÚSES|Regionálne väzby; v obvode: MBc 1|", sheet)

    def test_missing_data_does_not_invent_cover_or_stream_type(self):
        self.record.update(vm={}, ppv={}, dlzka=None)
        forest = self.sheet("RBk L")
        self.assertNotRegex(forest, "približne|prevláda|potok")
        self.record.update(nazov="neoverený prvok")
        unknown = self.sheet("RBk 9")
        self.assertIn("typ overiť", unknown)
        self.assertNotRegex(unknown, "potok|brehov|koryto|terestrický")

    def test_presets_round_trip_using_catalog_without_elevation_grid(self):
        for height in (250, 300, 500, 501, 1000, 1001):
            with self.subTest(height=height):
                rules = _height_preset(height)
                catalog = {r["kod"]: [r["nazov"], r["farba"]] for r in rules}
                self.assertEqual(saved_rules(catalog), rules)
        with self.assertRaises(ValueError):
            saved_rules({"unknown": ["unknown", "#ffffff"]})


if __name__ == "__main__":
    unittest.main()
