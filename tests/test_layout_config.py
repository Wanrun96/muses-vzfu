"""QGIS-independent tests of configuration, site metadata and sheet identity."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from layout_engine.config import parse_layout_config  # noqa: E402
from layout_engine.exceptions import LayoutConfigurationError  # noqa: E402
from layout_engine.models import (  # noqa: E402
    LayoutConfig,
    SiteMetadata,
    Template,
    TypographyConfig,
)
from layout_engine.sheet import (  # noqa: E402
    MUSES_HEAD,
    PART_A,
    VZFU_HEAD,
    clear_sheet_overrides,
    queue_sheet_overrides,
    resolve_sheet_config,
    take_sheet_overrides,
)


class LayoutConfigTests(unittest.TestCase):
    def test_defaults_match_dataclass_defaults(self):
        self.assertEqual(parse_layout_config(), LayoutConfig())
        self.assertEqual(parse_layout_config(None), parse_layout_config({}))

    def test_weights_are_normalized(self):
        config = parse_layout_config({"scoring": {"territory_size": 2.0}})
        total = (
            config.territory_weight
            + config.space_weight
            + config.readability_weight
            + config.map_area_weight
            + config.series_weight
            + config.balance_weight
        )
        self.assertAlmostEqual(total, 1.0)

    def test_effective_legend_font_never_below_minimum(self):
        config = LayoutConfig(legend_font_size=6.0, min_legend_font_size=7.0)
        self.assertEqual(config.effective_legend_font_size, 7.0)
        self.assertEqual(parse_layout_config().effective_legend_font_size, 8.0)

    def test_legacy_only_as_fallback(self):
        with self.assertRaises(LayoutConfigurationError):
            parse_layout_config({"templates": {"allowed": ["legacy"]}})
        config = parse_layout_config({"templates": {"fallback": "legacy"}})
        self.assertEqual(config.fallback_template, Template.LEGACY)

    def test_sections_must_be_mappings(self):
        for value in ([], {"page": []}, {"export": "x"}):
            with self.subTest(value=value), self.assertRaises(LayoutConfigurationError):
                parse_layout_config(value)

    def test_existing_site_files_parse(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML is not installed")
        sites = sorted(Path(__file__).resolve().parents[1].glob("sites/*.yaml"))
        self.assertTrue(sites)
        for path in sites:
            with self.subTest(site=path.name):
                data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                parse_layout_config(data.get("layout"))

    def test_typography_defaults_preserve_template(self):
        typography = TypographyConfig()
        self.assertEqual(typography.font_family, "Arial")
        self.assertEqual(
            (typography.legend_symbol_width, typography.legend_symbol_height),
            (7.0, 3.6),
        )


class SiteMetadataTests(unittest.TestCase):
    def test_from_site_section(self):
        ku = {
            "nazov": "Šamorín",
            "kod": 860387,
            "obec": "Šamorín",
            "okres": "Dunajská Streda",
            "kraj": "Trnavský",
        }
        site = SiteMetadata.from_site(ku, "12/2026", None)
        self.assertEqual(site.cadastral_code, "860387")
        self.assertIsNone(site.municipality_code)
        self.assertEqual((site.date, site.author), ("12/2026", ""))


class SheetIdentityTests(unittest.TestCase):
    def tearDown(self):
        clear_sheet_overrides()

    def test_without_overrides_sheet_is_muses(self):
        identity = resolve_sheet_config("B_UM-1", "T", "Účelová mapa", {})
        self.assertEqual((identity.head, identity.part), (MUSES_HEAD, None))
        self.assertIsNone(identity.output_filename)

    def test_overrides_switch_to_vzfu(self):
        identity = resolve_sheet_config(
            "B_UM-1",
            "T",
            "Účelová mapa",
            {"code": "A_UM-1", "fname": "VZFU/A_UM_1", "kind": "Doplnková mapa"},
        )
        self.assertEqual(identity.code, "A_UM-1")
        self.assertEqual(identity.title, "T")
        self.assertEqual(identity.kind, "Doplnková mapa")
        self.assertEqual((identity.head, identity.part), (VZFU_HEAD, PART_A))
        self.assertEqual(identity.output_filename, "VZFU/A_UM_1")

    def test_queued_overrides_are_consumed_once(self):
        queue_sheet_overrides({"code": "X"})
        self.assertEqual(take_sheet_overrides(), {"code": "X"})
        self.assertEqual(take_sheet_overrides(), {})


if __name__ == "__main__":
    unittest.main()
