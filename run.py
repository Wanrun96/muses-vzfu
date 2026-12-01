"""Spustenie celého spracovania MÚSES + VZFU pre jedno katastrálne územie.

    python-qgis run.py --site modra                 # všetky kroky
    python-qgis run.py --site modra --steps mapy    # len vybrané kroky
    python-qgis run.py --site modra --from muses    # od kroku ďalej
    python-qgis run.py --list                       # zoznam krokov

Skripty zo scripts/ sa spúšťajú v samostatných procesoch s vlastnou inicializáciou QGIS.
Chyba v príprave obvodu alebo vstupných vrstiev zastaví nadväzujúce spracovanie.
Výstup: <pracovny_priecinok>/mapy, tabulky, data; log v <pracovny_priecinok>/log/.
"""
import argparse, os, subprocess, sys, time

REPO = os.path.dirname(os.path.abspath(__file__))
SCR = os.path.join(REPO, "scripts")

# (krok, popis, [skripty]) – poradie je dôležité
STEPS = [
    ("obvod_ku", "obvod z hranice k. ú. (len ak chýba obvod_shp)", ["ku_obvod.py"]),
    ("obvod", "obvod PPÚ, vylúčené plochy, tab. 1", ["step0_obvod.py"]),
    ("stiahnut", "sťahovanie údajov (VÚPOP, ŠGÚDŠ, ÚGKK, OSM, WMS)", ["fetch.py", "fetch2.py", "fetch_wms.py", "getimg.py", "osm_protected.py"]),
    ("priprava", "import vrstiev, DMR, sklon, expozícia", ["prep1.py", "prep2.py"]),
    ("bpv", "posun výšok DMR do Bpv (ak nie je v nastaveniach)", ["bpv_offset.py"]),
    ("ls", "LS faktor – GRASS r.watershed", ["@grass ls_grass.py"]),
    ("vm1", "VM 1 – súčasná krajinná štruktúra, chránené územia", ["build_vm1.py", "step1_layers.py"]),
    ("historia", "B_UM-7 – historické využitie z III. VM", ["hist_detect.py", "build_hist.py"]),
    ("muses", "návrh MÚSES (VM 3), KES, evidenčné listy", ["build_design.py", "step5_ihlic.py", "step3_kes.py", "step3_ev.py"]),
    ("vzfu", "VZFU – cesty, hony, SZO, bilancie", ["build_vzfu.py"]),
    ("mapy", "mapové listy A3 (PDF + PNG náhľady)", ["maps_all.py", "maps_vzfu.py"]),
]
NAMES = [s[0] for s in STEPS]


def qgis_root():
    return os.environ.get("QGIS_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(sys.executable)))


def run_script(script, env, log):
    if script.startswith("@grass "):
        grass = os.path.join(qgis_root(), "bin", "grass85.bat")
        if not os.path.exists(grass):
            import glob
            g = sorted(glob.glob(os.path.join(qgis_root(), "bin", "grass*.bat")))
            grass = g[0] if g else None
        if not grass:
            print("  !! GRASS nenájdený – LS faktor vypočítaj ručne (scripts/ls_grass.py)"); return 1
        cmd = [grass, "--tmp-project", "EPSG:5514", "--exec", "python", os.path.join(SCR, script.split()[1])]
    else:
        cmd = [sys.executable, os.path.join(SCR, script)]
    t0 = time.time()
    with open(log, "a", encoding="utf8") as lf:
        lf.write("\n===== %s  %s\n" % (time.strftime("%H:%M:%S"), " ".join(cmd)))
        lf.flush()
        p = subprocess.run(cmd, cwd=SCR, env=env, stdout=lf, stderr=subprocess.STDOUT, shell=script.startswith("@grass"))
    print("  %-18s %s  (%.0f s)" % (script.replace("@grass ", ""), "OK" if p.returncode == 0 else "CHYBA %d" % p.returncode, time.time() - t0))
    return p.returncode


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", help="názov súboru v sites/ (bez .yaml) alebo cesta k nemu")
    ap.add_argument("--steps", nargs="+", choices=NAMES, help="len tieto kroky")
    ap.add_argument("--from", dest="start", choices=NAMES, help="od tohto kroku po koniec")
    ap.add_argument("--list", action="store_true", help="vypíše kroky")
    a = ap.parse_args()
    if a.list or not a.site:
        for n, d, s in STEPS: print("%-10s %s  [%s]" % (n, d, ", ".join(x.replace("@grass ", "") for x in s)))
        return
    env = dict(os.environ, KP_SITE=a.site, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", QGIS_ROOT=qgis_root())
    sys.path.insert(0, SCR); os.environ["KP_SITE"] = a.site
    import site_cfg
    steps = a.steps or (NAMES[NAMES.index(a.start):] if a.start else NAMES)
    if site_cfg.cfg("obvod_shp") and "obvod_ku" in steps and not a.steps: steps.remove("obvod_ku")
    logd = os.path.join(site_cfg.ROOT, "log"); os.makedirs(logd, exist_ok=True)
    log = os.path.join(logd, time.strftime("run_%Y%m%d_%H%M%S.log"))
    print("Územie: %s (%s), pracovný priečinok: %s\nLog: %s" % (site_cfg.KU["nazov"], site_cfg.KU["kod"], site_cfg.ROOT, log))
    failed = []
    for n, d, scripts in STEPS:
        if n not in steps: continue
        print("[%s] %s" % (n, d))
        for s in scripts:
            if run_script(s, env, log) != 0:
                failed.append(s)
                if n in ("obvod_ku", "obvod", "priprava"): print("Krok je nutný pre ďalšie – končím. Pozri log."); sys.exit(1)
    print("Hotovo." if not failed else "Hotovo s chybami: %s – pozri log." % ", ".join(failed))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
