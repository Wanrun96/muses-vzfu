# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Potential natural vegetation presets shared by GIS and saved record rendering."""

# Predvolené jednotky PPV pre karpatskú pahorkatinu; upravujú sa položkou ppv v sites/*.yaml.
PPV_DEFAULT = [
    {"kod": "Al", "nazov": "Jelšové lesy na nivách podhorských a horských vodných tokov", "farba": "#5b9bd5", "pravidlo": "niva",
     "ig_rajony": ["Fh", "P"], "dreviny": "jelša lepkavá a sivá, vŕba krehká, jaseň štíhly"},
    {"kod": "Fc", "nazov": "Bukové lesy na vápencových a dolomitových podložiach", "farba": "#c9a0dc", "pravidlo": "ig_rajony",
     "ig_rajony": ["Sw"], "dreviny": "buk lesný, javor horský, jaseň, mukyňa, drieň; na okrajoch dub zimný"},
    {"kod": "Fs", "nazov": "Podhorské bukové lesy", "farba": "#3f8f5a", "pravidlo": "nad", "vyska": 550,
     "dreviny": "buk lesný, dub zimný, hrab, javor horský"},
    {"kod": "C", "nazov": "Karpatské dubovo-hrabové lesy", "farba": "#b9c95a", "pravidlo": "ostatne",
     "dreviny": "dub zimný, hrab obyčajný, lipa malolistá, javor poľný, čerešňa vtáčia; kry lieska, svíb, hloh"},
]

# PPV presets for different terrain types (selected by elevation and slope if ppv not explicitly set)
PPV_LOWLAND = [
    {"kod": "Al", "nazov": "Jelšové lesy na nivách podhorských a horských vodných tokov", "farba": "#5b9bd5", "pravidlo": "niva",
     "ig_rajony": ["Fh", "P"], "dreviny": "jelša lepkavá a sivá, vŕba krehká, jaseň štíhly"},
    {"kod": "C", "nazov": "Dubovo-habríkové lesy nížin", "farba": "#c9d957", "pravidlo": "ostatne",
     "dreviny": "dub letný, dub zimný, habrik, lipa, hrab"},
]

PPV_HIGHLAND = [
    {"kod": "Al", "nazov": "Jelšové lesy na nivách podhorských a horských vodných tokov", "farba": "#5b9bd5", "pravidlo": "niva",
     "ig_rajony": ["Fh", "P"], "dreviny": "jelša lepkavá a sivá, vŕba krehká, jaseň štíhly"},
    {"kod": "Fs", "nazov": "Podhorské bukové lesy", "farba": "#3f8f5a", "pravidlo": "nad", "vyska": 500,
     "dreviny": "buk lesný, dub zimný, hrab, javor horský, smrek"},
    {"kod": "Fms", "nazov": "Horské ihličnaté lesy", "farba": "#1f5a3f", "pravidlo": "nad", "vyska": 800,
     "dreviny": "smrek obyčajný, pichľavá jedľa, borovica horská, javor horský, vrba alpínska"},
]

PPV_MOUNTAIN = [
    {"kod": "Al", "nazov": "Jelšové lesy na nivách podhorských a horských vodných tokov", "farba": "#5b9bd5", "pravidlo": "niva",
     "ig_rajony": ["Fh", "P"], "dreviny": "jelša lepkavá a sivá, vŕba krehká, jaseň štíhly"},
    {"kod": "Fms", "nazov": "Horské ihličnaté lesy", "farba": "#1f5a3f", "pravidlo": "nad", "vyska": 600,
     "dreviny": "smrek obyčajný, pichľavá jedľa, borovica horská, javor horský"},
    {"kod": "Fs", "nazov": "Horská trávna zväčša otvorená spoločenstva (trávna tundra, kroviny)", "farba": "#d4d490", "pravidlo": "nad", "vyska": 1400,
     "dreviny": "bez stromov alebo karpatský rododendrón, baza"},
]


def _upland(rules):
    upper = sorted(rules[1:], key=lambda rule: rule["vyska"], reverse=True)
    return [rules[0], *upper, PPV_DEFAULT[-1]]


def _height_preset(median_bpv):
    """The first matching rule wins. More specific altitude bands go first."""
    if median_bpv < 300:
        return PPV_LOWLAND
    if median_bpv > 1000:
        rules = PPV_MOUNTAIN
    elif median_bpv > 500:
        rules = PPV_HIGHLAND
    else:
        return PPV_DEFAULT
    return _upland(rules)


def saved_rules(classes, custom=None):
    """Use the saved PPV catalog, including names. Some codes vary by altitude."""
    presets = [custom] if custom else [
        PPV_LOWLAND, PPV_DEFAULT, _upland(PPV_HIGHLAND), _upland(PPV_MOUNTAIN),
    ]
    for rules in presets:
        if {r["kod"]: [r["nazov"], r["farba"]] for r in rules} == classes:
            return rules
    raise ValueError("Saved PPV classes do not match the site configuration or any PPV preset")
