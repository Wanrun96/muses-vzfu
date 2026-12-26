"""Compare the tables of all terrain-test sites (work/_tests/<site>/tabulky) and flag outliers.

Writes work/_tests/compare.csv (one row per site) and prints the flagged checks.
Usage: python -X utf8 tools/terrain_compare.py
"""
import csv, glob, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from hon_summary import summarize_hony  # noqa: E402
from history_map import unknown_class  # noqa: E402

T = os.path.join(ROOT, "work", "_tests")


def rows(site, name):
    p = os.path.join(T, site, "tabulky", name)
    if not os.path.exists(p):
        return None
    return list(csv.reader(open(p, encoding="utf-8-sig"), delimiter=";"))


def num(x):
    try:
        return float(str(x).replace(",", ".").replace(" ", ""))
    except ValueError:
        return None


def col_sum(r, col, skip=("Spolu", "spolu")):
    return sum(num(x[col]) or 0 for x in r[1:] if len(x) > col and not any(s in " ".join(x) for s in skip))


out = []
for sj in sorted(glob.glob(os.path.join(T, "t_*", "stats.json"))):
    site = os.path.basename(os.path.dirname(sj))
    st = json.load(open(sj, encoding="utf8"))
    m = st.get("meta", st)
    d = dict(site=site, celok=m.get("celok", ""), exit=st["exit"], n_pdf=st["n_pdf"], min=st.get("duration_min"),
             hon_limit_ha=m.get("limit", 60))
    ob = rows(site, "obvod_vymery.csv")
    if not ob:
        out.append(d); continue
    obd = {r[0]: r[1] for r in ob[1:] if len(r) > 1}
    P = num(obd.get("výmera obvodu netto (ha)"))
    d["obvod_ha"] = P
    d["enklavy"] = num(obd.get("počet vylúčených plôch (enklávy)"))
    vm = rows(site, "VM1_bilancia_sucasne_vyuzitie.csv")
    if vm:
        v = {r[0]: num(r[2]) for r in vm[1:] if r and r[0]}
        tot = sum(x or 0 for x in v.values())
        d["vm1_sum_dev_%"] = round(100 * (tot - P) / P, 2)
        for k, name in (("1", "orna"), ("2", "ttp"), ("5", "les"), ("6", "ndv"), ("9", "vodne_pl"), ("11", "zastav"), ("18", "ostatne")):
            d[name + "_%"] = round(100 * (v.get(k) or 0) / P, 1)
    kes = os.path.join(T, site, "tabulky", "kes.json")
    if os.path.exists(kes):
        k = json.load(open(kes, encoding="utf8"))
        d["kes_cur"] = round(k.get("kc", 0), 2); d["kes_new"] = round(k.get("kn", 0), 2)
    mu = rows(site, "bilancia_prvkov_MUSES.csv")
    if mu:
        codes = [r[0] for r in mu[1:] if r and r[0]]
        for t in ("NRBc", "RBc", "MBc", "RBk", "MBk", "IP"):
            d["n_" + t] = sum(1 for c in codes if re.match(t + r"\b", c))
        d["muses_ha"] = round(sum(num(r[4]) or 0 for r in mu[1:] if r and re.match(r"(N?R|M)B[ck]", r[0] or "")), 1)
    h = rows(site, "B_UM7_historicke_vs_sucasne.csv")
    if h:
        hs = {r[0]: r for r in h[1:]}
        if "Spolu" in hs:
            d["hist_cover_%"] = round(100 * (num(hs["Spolu"][1]) or 0) / P, 1)
        d["hist_orna_ha"] = num(hs["orná pôda"][1]) if "orná pôda" in hs else None
        d["hist_les_ha"] = num(hs["les, NDV"][1]) if "les, NDV" in hs else None
        # Spolu also includes unresolved land. Use the percentage column
        # directly so rounded hectare totals cannot hide tiny unknown areas.
        unknown = [num(row[2]) for name, row in hs.items() if unknown_class(name)]
        if unknown and all(value is not None for value in unknown):
            d["hist_nerozp_%"] = round(sum(unknown), 1)
            d["hist_interpreted_%"] = round(100 - sum(unknown), 1)
    tpk = rows(site, "A_UM5a_TPK_vymery.csv")
    if tpk:
        d["tpk_cover_%"] = round(100 * col_sum(tpk, 1) / P, 1)
    bp = rows(site, "BPEJ_vymery.csv")
    if bp:
        d["bpej_ha"] = round(col_sum(bp, 5), 1)
    hony = rows(site, "VZFU_hony.csv")
    if hony:
        summary = summarize_hony((r[0], float(r[1].replace(",", "."))) for r in hony[1:])
        d["n_hony"] = summary.count
        d["hony_ha"] = round(summary.area, 1)
        d["hony_max_ha"] = summary.maximum
        d["n_remnants"] = summary.remnant_count
        d["remnants_ha"] = round(summary.remnant_area, 1)
    dr = rows(site, "VZFU_bilancia_druhov.csv")
    if dr:
        cur = col_sum(dr, 1); new = col_sum(dr, 3)
        d["druhy_cur_new_diff"] = round(new - cur, 2)
        d["druhy_cur_vs_obvod_%"] = round(100 * (cur - P) / P, 2)
    cu = rows(site, "C_UM1_cesty_navrh.csv")
    if cu:
        d["cesty_navrh_km"] = round(sum(num(r[3]) or 0 for r in cu[1:] if r and not r[1].startswith("ponechan")), 2)
    a7 = rows(site, "A_UM7_dlzky_ciest.csv")
    if a7:
        d["cesty_km"] = round(col_sum(a7, 2), 1)
    for t in st.get("data_txt", {}):
        if t == "bpv_offset.txt":
            d["bpv_offset"] = num(st["data_txt"][t].split()[0])
    out.append(d)

keys = []
for d in out:
    for k in d:
        if k not in keys:
            keys.append(k)
with open(os.path.join(T, "compare.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, keys, delimiter=";"); w.writeheader(); w.writerows(out)

# ---- checks
def flag(name, cond):
    hit = [d["site"] for d in out if cond(d)]
    if hit:
        print("%-48s %2d  %s" % (name, len(hit), " ".join(s[2:] for s in hit)))

g = lambda d, k: d.get(k) if d.get(k) is not None else 0
print("sites", len(out))
flag("no tables", lambda d: "obvod_ha" not in d)
flag("VM1 sum != obvod (>1 %)", lambda d: abs(g(d, "vm1_sum_dev_%")) > 1)
flag("VZFU druhy current != obvod (>1 %)", lambda d: "druhy_cur_vs_obvod_%" in d and abs(d["druhy_cur_vs_obvod_%"]) > 1)
flag("VZFU druhy current != proposed (>0.5 ha)", lambda d: abs(g(d, "druhy_cur_new_diff")) > 0.5)
flag("VM1 'ostatné plochy' > 15 %", lambda d: g(d, "ostatne_%") > 15)
flag("TPK cover < 90 % of obvod", lambda d: "tpk_cover_%" in d and d["tpk_cover_%"] < 90)
flag("TPK cover > 101 %", lambda d: g(d, "tpk_cover_%") > 101)
flag("hony and remnants > obvod", lambda d: g(d, "hony_ha") + g(d, "remnants_ha") > 1.01 * g(d, "obvod_ha"))
flag("historical map covers < 60 % of obvod", lambda d: d.get("hist_interpreted_%", d.get("hist_cover_%", 100)) < 60)
flag("historical arable = 0", lambda d: d.get("hist_orna_ha") == 0)
flag("KES proposed < current", lambda d: "kes_new" in d and d["kes_new"] < d["kes_cur"])
flag("no biocentre (MBc/RBc/NRBc)", lambda d: "n_MBc" in d and g(d, "n_MBc") + g(d, "n_RBc") + g(d, "n_NRBc") == 0)
flag("forest > 60 % but no RBc/NRBc/RBk", lambda d: g(d, "les_%") > 60 and g(d, "n_RBc") + g(d, "n_NRBc") + g(d, "n_RBk") == 0)
flag("hon above configured limit", lambda d: g(d, "hony_max_ha") > d["hon_limit_ha"])
flag("Bpv offset outside 37–45 m", lambda d: "bpv_offset" in d and not 37 <= d["bpv_offset"] <= 45)
