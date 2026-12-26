# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Render MÚSES evidence sheets from the numerical overlay records in ev.json."""

CENTRES = {
    "MBc": "miestne biocentrum (MBc)",
    "RBc": "regionálne biocentrum (RBc)",
    "NRBc": "nadregionálne biocentrum (NRBc)",
}
CORRIDORS = {
    "MBk": "miestny biokoridor (MBk)",
    "RBk": "regionálny biokoridor (RBk)",
    "NRBk": "nadregionálny biokoridor (NRBk)",
}


def f(x, n=2):
    return f"{x:,.{n}f}".replace(",", " ").replace(".", ",")


def centre_code(code):
    return code.split()[0] in CENTRES


def element_kind(code, record, forest_code=None):
    """A forest's long axis is stored in the corridor layer, even for an RBc.

    The stage-3 forest has no buffer width. Stage-4 watercourses have a positive
    buffer width, including where the dominant cover happens to be woodland.
    Never infer a stream from a regional code or from a place name alone.
    """
    prefix = code.split()[0]
    if prefix in CENTRES:
        return "forest_centre" if prefix != "MBc" or code == forest_code else "local_centre"
    if code == forest_code or (code == "RBk L" and not record["sirka"]):
        return "forest_corridor"
    if record["sirka"] and record["sirka"] > 0:
        return "water"
    # Also recognise saved custom forest codes if the old YAML is unavailable.
    if "terestrick" in record["stav"].casefold() or "lesný komplex" in record["nazov"].casefold():
        return "forest_corridor"
    return "unclassified"


def category(code, kind, overrides):
    prefix = code.split()[0]
    if code in overrides or prefix in overrides:
        return overrides.get(code, overrides.get(prefix))
    if prefix in CENTRES:
        return CENTRES[prefix]
    label = CORRIDORS.get(prefix, "biokoridor")
    if kind == "forest_corridor":
        return label + ", terestrický"
    if kind == "water":
        return label + ", hydrický"
    return label + " – typ overiť"


def dimensions(kind, e):
    area = f(e["area"]) + " ha"
    if kind in ("local_centre", "forest_centre"):
        return area
    if kind == "forest_corridor":
        text = f"výmera v obvode {area} (lesný komplex)"
        if e["dlzka"] is not None:
            text += f", dlhšia os približne {f(e['dlzka'] / 1000, 1)} km"
        return text
    values = []
    if e["dlzka"] is not None:
        values.append(f"dĺžka v obvode {f(e['dlzka'] / 1000, 2)} km")
    if e["sirka"]:
        values.append(f"šírka {f(e['sirka'], 0)} m")
    return ", ".join([*values, "výmera " + area])


def forest_text(kind, e, ppv_names, vm_names):
    """Use measured cover and modelled PPV. Flag risks for field review."""
    label = "Lesné biocentrum" if kind == "forest_centre" else "Terestrický biokoridor v lesnom komplexe"
    summary = [f"{label} s výmerou {f(e['area'])} ha v obvode"]
    total = sum(e["vm"].values())
    if total:
        wooded = sum(e["vm"].get(vm_names[k], 0) for k in (5, 6) if k in vm_names)
        summary.append(f"Lesné pozemky a plošná NDV tvoria podľa VM 1 približne {f(100 * wooded / total, 0)} % plochy")
    if sum(e["ppv"].values()) > 0:
        code = max(e["ppv"], key=e["ppv"].get)
        summary.append("V PPV prevláda jednotka " + ppv_names.get(code, code))
    risks = ["V teréne overiť prípadnú fragmentáciu porastov a výskyt inváznych druhov na okraji lesa."]
    if e["arable_edge_ha"] > 0.05:
        risks.append("V pásme do 15 m od okraja sa nachádza orná pôda.")
    if e["zosuv_ha"] > 0.1:
        risks.append(f"Prienik so zosuvným územím je {f(e['zosuv_ha'])} ha.")
    measures = ("Zachovať súvislosť lesných porastov a chrániť lesné lemy. "
                "Vymedzenie a funkciu prvku overiť podľa RÚSES a v teréne.")
    return ". ".join(summary) + ".", " ".join(risks), measures


def render_records(res, site, ppv_names, rules, vm_names, without_vupop):
    """Return el.txt lines, keeping the manual category, narrative and links when provided."""
    KU = site["ku"]
    config = site.get("evidencne_listy") or {}
    forest_code = ((site.get("muses") or {}).get("lesny_komplex") or {}).get("kod")
    categories = config.get("kategorie") or {}
    manual = config.get("texty") or {}
    NREF = (site.get("navrhovana_cesta") or {}).get("ref", "")
    PPVN = ppv_names
    DREV = {r["kod"]: r.get("dreviny", "pôvodné dreviny podľa PPV") for r in rules}
    PPV_NIVA = next((r["kod"] for r in rules if r["pravidlo"] == "niva"), rules[0]["kod"])
    PPV_ZVYSOK = next((r["kod"] for r in rules if r["pravidlo"] == "ostatne"), rules[-1]["kod"])

    def auto(kind, e):
        if kind in ("forest_centre", "forest_corridor"):
            return forest_text(kind, e, ppv_names, vm_names)
        if kind == "unclassified":
            return ("Typ prvku overiť podľa podkladov ÚSES.", "terénny prieskum", "určiť po overení typu prvku")
        v = e["vm"]; tot = sum(v.values())
        les = sum(v.get(vm_names[k], 0) for k in (5, 6) if k in vm_names)
        ppv0 = max(e["ppv"], key=e["ppv"].get) if e["ppv"] else PPV_ZVYSOK
        g0 = max(e["geo"], key=e["geo"].get).split("|")[1] if e["geo"] else ""
        if kind == "local_centre":
            ch = "%s v lokalite %s (les a NDV %s %% plochy); podložie: %s; PPV: %s" % (
                ("lesný porast" if e["area"] > 20 else "lesík") + (" na vápencovom bradle" if "bradle" in e["popis"] else " a NDV"), e["nazov"], f(100 * les / tot, 0) if tot else "–", g0, PPVN.get(ppv0, ppv0))
            oh = []
            if e["area"] < 3.05 and "rozšírenie" in e["stav"]: oh.append("malá výmera pôvodného porastu (pod 3 ha)")
            if e["arable_edge_ha"] > 0.05: oh.append("orná pôda priamo na okraji porastu bez ochranného lemu")
            if e["r6_m"] == 0: oh.append("prvok pretína navrhovaná %s – záber a fragmentácia, potrebný ekodukt alebo priepust pre živočíchy" % NREF)
            elif e["r6_m"] < 300: oh.append("navrhovaná %s vo vzdialenosti %d m" % (NREF, e["r6_m"]))
            if e["zosuv_ha"] > 0.1: oh.append("zosuvné územie (%s ha)" % f(e["zosuv_ha"], 1))
            oh.append("invázne druhy a sukcesia na lemoch – overiť terénnym prieskumom")
            op = []
            if "rozšírenie" in e["stav"]: op.append("rozšírenie na min. 3 ha výsadbou na priľahlej TTP alebo ornej pôde")
            op.append("dosadba drevín podľa PPV (%s)" % DREV.get(ppv0, DREV[PPV_ZVYSOK]))
            if e["arable_edge_ha"] > 0.05: op.append("trávnatý lem š. 10 m na styku s ornou pôdou")
            op.append("ponechať odumreté drevo, odstraňovať invázne druhy")
            return ch, "; ".join(oh), "; ".join(op)
        # Named and unnamed watercourse buffers only.
        return ("%s – potok s brehovými porastmi v doline (%s), dĺžka v obvode %s km" % (e["nazov"], "; ".join(list(v)[:3]), f((e["dlzka"] or 0) / 1000, 2)),
                "chýbajúce brehové porasty na úsekoch, splachy z ornej pôdy a TTP, priepusty pod cestami",
                "doplnenie brehových porastov (%s), ochranný pás bez orby š. 10 m, zachovať prirodzené koryto" % DREV[PPV_NIVA])

    out = ["# !Príloha č. 1: Evidenčné listy prvkov MÚSES",
           "Evidenčné listy sú vyplnené z údajov projektu (GIS). Výmery a zloženie sú vypočítané v S-JTSK prekrytím prvku s vrstvami VM 1, BPEJ, PPV "
           "a geologickej mapy; malé rozdiely oproti tabuľke bilancie sú dôsledkom orezania na obvod. Položky, ktoré vyžadujú terénny prieskum, sú označené „terénny prieskum“."]
    if without_vupop:
        out[1] = ("Pracovná verzia bez VÚPOP. Výmery v S-JTSK vychádzajú zo ZBGIS, OSM, PPV a geologickej mapy. "
                  "Kategórie pôdy a ochrana pôdy sa neposudzovali.")
    for kod, e in res.items():
        kind = element_kind(kod, e, forest_code)
        kat = category(kod, kind, categories)
        rozm = dimensions(kind, e)
        tot = sum(e["vm"].values())
        pc = lambda x: "< 1" if x < 0.5 else f(x, 0)
        vm = "; ".join(f"{n} {f(v)} ha ({pc(100 * v / tot)} %)" for n, v in e["vm"].items() if v >= 0.05)
        if without_vupop:
            soil = tpk = "nehodnotené, bez údajov VÚPOP"
        else:
            bps = [(k.split("|"), v) for k, v in e["bpej"].items() if v >= 0.05]
            nob = e["area"] - sum(e["bpej"].values())
            bt = "; ".join([f"bez BPEJ (nepoľnohospodárska pôda) {f(nob)} ha"] * (nob >= 0.05) + [f"{c} (sk. {s}) {f(v)} ha" for (c, s), v in bps])
            prot = sum(v for k, v in e["bpej"].items() if k.split("|")[1] in "1234")
            soil = f"{bt}; z toho chránená pôda sk. 1 – 4: {f(prot)} ha"
            tpk = "; ".join(f"{t} {f(v)} ha" for t, v in e["tpk"].items() if v >= 0.05) or "–"
        pt = sum(e["ppv"].values())
        ppv_s = "; ".join(f"{p} – {PPVN.get(p, p)} ({pc(100 * v / pt)} %)" for p, v in e["ppv"].items() if v >= 0.05)
        ch, oh, op = manual[kod][:3] if kod in manual else auto(kind, e)
        vaz = ", ".join(e["vazby"]) or "–"
        if kod in manual: vaz = manual[kod][3] + ("; v obvode: " + vaz if vaz != "–" else "")
        out += [f"SUB|Evidenčný list {kod} – {e['nazov']}", f"TAB|Evidenčný list prvku MÚSES {kod}", "|Položka|Údaj|",
                f"|Kód prvku|{kod}|", f"|Názov|{e['nazov']}|", f"|Kategória a význam|{kat}|", f"|Stav a funkčnosť|{e['stav']}|",
                "|Katastrálne územie|%s (%s), okres %s|" % (KU["nazov"], KU["kod"], KU["okres"]),
                f"|Poloha (bod v prvku, S-JTSK)|Y = {f(e['Y'], 0)} m, X = {f(e['X'], 0)} m|",
                f"|Rozmery|{rozm}|", f"|Zloženie podľa SKŠ (VM 1)|{vm}|",
                f"|BPEJ (skupina kvality)|{soil}|",
                f"|Typologicko-produkčné kategórie|{tpk}|", f"|Potenciálna prirodzená vegetácia|{ppv_s}|",
                f"|Charakteristika|{ch}|", "|Druhové zloženie, invázne druhy|terénny prieskum|",
                f"|Ohrozenia a stresové faktory|{oh}|", f"|Navrhované opatrenia|{op}|", f"|Väzby na iné prvky ÚSES|{vaz}|",
                "|Zdroj údajov|VM 1 a VM 3 (vlastné spracovanie), " + ("" if without_vupop else "BPEJ (NPPC–VÚPOP), ") +
                "GM SR 1 : 50 000 (ŠGÚDŠ)%s, OSM / ZM SR (názvy)|" %
                (", " + (site.get("ruses") or {}).get("nazov") if (site.get("ruses") or {}).get("nazov") else ""),
                "|Dátum spracovania|%s, %s|" % (site.get("datum_text", ""), config.get("autor", site.get("autor", ""))), "SRC|Zdroj: vlastné spracovanie (%s)" % site.get("rok", "")]
    return out
