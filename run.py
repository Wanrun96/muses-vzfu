# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Spustenie celého spracovania MÚSES + VZFU pre jedno katastrálne územie.

    python-qgis run.py --site modra                 # všetky kroky
    python-qgis run.py --site modra --steps mapy    # len vybrané kroky
    python-qgis run.py --site modra --from muses    # od kroku ďalej
    python-qgis run.py --list                       # zoznam krokov

Skripty zo scripts/ sa spúšťajú v samostatných procesoch s vlastnou inicializáciou QGIS.
Chyba v príprave obvodu alebo vstupných vrstiev zastaví nadväzujúce spracovanie.
Výstup: <pracovny_priecinok>/mapy, tabulky, data; log v <pracovny_priecinok>/log/.
"""
import argparse, glob, os, shutil, subprocess, sys, time
from pathlib import Path
from datetime import datetime

REPO = os.path.dirname(os.path.abspath(__file__))
SCR = os.path.join(REPO, "scripts")
sys.path.insert(0, SCR)
import run_checks
import sqlite3
from cli_i18n import LANGUAGES, EN_DESCRIPTION, EN_STEPS, cli_text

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
    ("projekt", "projekt QGIS, správa a záznam kontroly", ["publish_project.py"]),
]
NAMES = [s[0] for s in STEPS]


def qgis_root():
    return os.environ.get("QGIS_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(sys.executable)))


def grass_command(script):
    """Command that runs a GRASS script in a temporary EPSG:5514 project.

    Windows: GRASS from the QGIS installation, started through its environment batch files
    (a shell command string). Linux: grass from the QGIS prefix or PATH (an argument list).
    Returns None when GRASS is not found.
    """
    root = qgis_root()
    target = os.path.join(SCR, script.split()[1])
    if os.name != "nt":
        candidates = sorted(glob.glob(os.path.join(root, "bin", "grass*")))
        grass = candidates[0] if candidates else shutil.which("grass")
        if not grass:
            return None
        return [grass, "--tmp-project", "EPSG:5514", "--exec", "python3", target]

    grass = os.path.join(root, "bin", "grass85.bat")
    if not os.path.exists(grass):
        candidates = sorted(glob.glob(os.path.join(root, "bin", "grass*.bat")))
        grass = candidates[0] if candidates else None
    if not grass:
        return None

    version = os.path.splitext(os.path.basename(grass))[0]
    paths = [
        os.path.join(root, "bin", "o4w_env.bat"),
        os.path.join(root, "apps", "grass", version, "etc", "env.bat"),
        os.path.join(root, "bin", "python3.exe"),
        os.path.join(root, "apps", "grass", version, "etc", version + ".py"),
    ]
    if not all(os.path.isfile(path) for path in paths):
        return None

    o4w_env, grass_env, python, grass_script = paths
    return 'call "{}" && call "{}" && "{}" "{}" --tmp-project EPSG:5514 --exec python "{}"'.format(
        o4w_env, grass_env, python, grass_script, target
    )


def run_script(script, env, log, language="sk"):
    if script.startswith("@grass "):
        cmd = grass_command(script)
        if not cmd:
            print(cli_text("grass_missing", language)); return 1
    else:
        cmd = [sys.executable, os.path.join(SCR, script)]
    t0 = time.time()
    with open(log, "a", encoding="utf8") as lf:
        lf.write("\n===== %s  %s\n" % (time.strftime("%H:%M:%S"), cmd if isinstance(cmd, str) else " ".join(cmd)))
        lf.flush()
        p = subprocess.run(cmd, cwd=SCR, env=env, stdout=lf, stderr=subprocess.STDOUT,
                           shell=isinstance(cmd, str))
    print("  %-18s %s  (%.0f s)" % (script.replace("@grass ", ""), "OK" if p.returncode == 0 else cli_text("error_status", language, code=p.returncode), time.time() - t0))
    return p.returncode


def main(argv=None, language="sk"):
    argv = sys.argv[1:] if argv is None else argv
    probe = argparse.ArgumentParser(add_help=False)
    probe.add_argument("--lang", choices=LANGUAGES, default=language)
    language = probe.parse_known_args(argv)[0].lang
    ap = argparse.ArgumentParser(description=EN_DESCRIPTION if language == "en" else __doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lang", choices=LANGUAGES, default=language, help=cli_text("language_help", language))
    ap.add_argument("--site", help=cli_text("site_help", language))
    ap.add_argument("--steps", nargs="+", choices=NAMES, help=cli_text("steps_help", language))
    ap.add_argument("--from", dest="start", choices=NAMES, help=cli_text("from_help", language))
    ap.add_argument("--list", action="store_true", help=cli_text("list_help", language))
    a = ap.parse_args(argv)
    if a.list or not a.site:
        for n, d, s in STEPS: print("%-10s %s  [%s]" % (n, EN_STEPS[n] if language == "en" else d, ", ".join(x.replace("@grass ", "") for x in s)))
        return
    env = dict(os.environ, KP_SITE=a.site, KP_LANG=language, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", QGIS_ROOT=qgis_root())
    os.environ["KP_SITE"] = a.site
    os.environ["KP_LANG"] = language
    import site_cfg
    steps = list(a.steps or (NAMES[NAMES.index(a.start):] if a.start else NAMES))
    if site_cfg.cfg("obvod_shp") and "obvod_ku" in steps and not a.steps: steps.remove("obvod_ku")
    logd = os.path.join(site_cfg.ROOT, "log"); os.makedirs(logd, exist_ok=True)
    run_id = datetime.now().strftime("run_%Y%m%d_%H%M%S_%f")
    log = str(Path(logd) / (run_id + ".log"))
    report = Path(log).with_suffix(".json")
    root = Path(site_cfg.ROOT)
    print(cli_text("site_status", language, name=site_cfg.KU["nazov"], code=site_cfg.KU["kod"], root=site_cfg.ROOT, log=log))
    state = {"site": a.site, "started_utc": run_checks.now(), "steps": steps, "scripts": [],
             "status": "running", "errors": [], "log": log}
    if hasattr(site_cfg, "SITE"):
        config = Path(site_cfg.SITE["_path"])
        state["configuration"] = dict(path=str(config), sha256=run_checks.digest(config),
                                      derived_boundary=not bool(site_cfg.cfg("obvod_shp")))
    failed = state["errors"]
    run_checks.write_json(report, state)
    try:
        if set(steps).intersection(("obvod", "priprava", "vm1", "historia", "muses", "vzfu")):
            backup = run_checks.backup_proposal(root, Path(site_cfg.GPKG), run_id)
            if backup:
                state["backup"] = backup
                print("Backup:", backup)
        for n, d, scripts in STEPS:
            if n not in steps:
                continue
            print("[%s] %s" % (n, EN_STEPS[n] if language == "en" else d))
            if n == "mapy":
                previous = run_checks.snapshot(root / "mapy")
                if not Path(site_cfg.GPKG).is_file():
                    failed.append("missing GeoPackage: " + site_cfg.GPKG)
                    scripts = []
            for script in scripts:
                start = time.monotonic()
                code = run_script(script, env, log, language=language)
                state["scripts"].append(dict(name=script, step=n, exit=code, seconds=round(time.monotonic()-start, 2)))
                if code:
                    failed.append(script)
                    if n != "mapy":
                        break
            if n == "mapy":
                checks = run_checks.verify_maps(root / "mapy", previous)
                state["maps"] = checks
                if checks["incomplete"]:
                    print("Missing or invalid sheets:", ", ".join(checks["incomplete"]))
                    failed.append(f"mapy {len(checks['complete'])}/{checks['expected']}")
            if n in ("stiahnut", "priprava", "projekt"):
                state["sources"] = run_checks.input_manifest(root)
            if n == "projekt" and not failed and (root / "tabulky/project_qa.json").is_file():
                state["project_report"] = str(root / "tabulky/project_qa.json")
            if failed:
                state["skipped_steps"] = [s for s in steps if NAMES.index(s) > NAMES.index(n)]
                if n != "mapy":
                    print(cli_text("required_step_failed", language))
                break
            run_checks.write_json(report, state)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        failed.append(str(exc))
    finally:
        state["finished_utc"] = run_checks.now()
        state["status"] = "failed" if failed or sys.exc_info()[0] else "passed"
        run_checks.write_json(report, state)
    print(cli_text("done", language) if not failed else cli_text("done_with_errors", language, scripts=", ".join(failed)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
