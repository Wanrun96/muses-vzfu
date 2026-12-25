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
import json
import re
from pathlib import Path
from datetime import datetime

REPO = os.path.dirname(os.path.abspath(__file__))
SCR = os.path.join(REPO, "scripts")
sys.path.insert(0, SCR)
import run_checks
import sqlite3
from cli_i18n import LANGUAGES, EN_DESCRIPTION, EN_STEPS, cli_text
from partial_catalog import SKIPPED, SUPPORTED
from source_catalog import (VUPOP_UNAVAILABLE, WFS_UNAVAILABLE, DMR_UNAVAILABLE, WMS_UNAVAILABLE,
                            OSM_UNAVAILABLE, GEOLOGY_UNAVAILABLE, NETWORK_UNAVAILABLE)


def vupop_outage(script, code, env):
    return (script == "fetch.py" and code == VUPOP_UNAVAILABLE
            and env.get("KP_ALLOW_VUPOP_FALLBACK") == "1")


def partial_mode(state, env, language, resumed=False):
    """Run subsequent scripts on the original site, explicitly excluding soil inputs."""
    state.update(mode="without-vupop", skipped_maps=SKIPPED)
    env["KP_AUTO_WITHOUT_VUPOP"] = "1"
    message = cli_text("partial_resume" if resumed else "partial_run", language,
                       count=len(SUPPORTED), total=len(run_checks.CATALOG))
    print("[VÚPOP]", message, flush=True)
    with open(state["log"], "a", encoding="utf-8") as log:
        log.write(message + "\n")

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
RUN_ID = re.compile(r"run_\d{8}_\d{6}_\d{6}")
DOWNLOADS = {
    "ku_obvod.py": {WFS_UNAVAILABLE, OSM_UNAVAILABLE, NETWORK_UNAVAILABLE},
    "fetch.py": {GEOLOGY_UNAVAILABLE, NETWORK_UNAVAILABLE},
    "fetch2.py": {WFS_UNAVAILABLE, DMR_UNAVAILABLE, OSM_UNAVAILABLE, NETWORK_UNAVAILABLE},
    "fetch_wms.py": {WMS_UNAVAILABLE, NETWORK_UNAVAILABLE},
    "getimg.py": {WMS_UNAVAILABLE, NETWORK_UNAVAILABLE},
    "osm_protected.py": {OSM_UNAVAILABLE, NETWORK_UNAVAILABLE},
    "bpv_offset.py": {DMR_UNAVAILABLE, OSM_UNAVAILABLE, NETWORK_UNAVAILABLE},
}


def resume_plan(logd, token, state):
    """Only resume a known acquisition failure of the latest run in this workspace."""
    invalid = ValueError("Neaktuálny alebo neplatný záznam výpočtu. Skontrolujte nastavenia územia.")
    if not RUN_ID.fullmatch(token):
        raise invalid
    directory = Path(logd)
    if any(p.stem > token and RUN_ID.fullmatch(p.stem) for p in directory.glob("run_*.json")):
        raise invalid
    record = json.loads((directory / (token + ".json")).read_bytes())
    if (not isinstance(record, dict) or record.get("status") != "waiting-service"
            or record.get("site") != state["site"] or not state.get("configuration")
            or record.get("configuration") != state["configuration"]
            or record.get("mode") not in ("full", "without-vupop")):
        raise invalid
    retry = record["retry"]
    step, script, code = retry["step"], retry["script"], retry["code"]
    steps = record["steps"]
    results = record["scripts"]
    if (not isinstance(steps, list) or not all(s in NAMES for s in steps) or step not in steps
            or script not in next(scripts for n, _, scripts in STEPS if n == step)
            or code not in DOWNLOADS.get(script, ()) or record["errors"] != [script]
            or not isinstance(results, list) or not results or not isinstance(results[-1], dict)
            or (results[-1].get("step"), results[-1].get("name"), results[-1].get("exit"))
            != (step, script, code)):
        raise invalid
    state["resumed_from"] = token
    state["steps"] = [s for s in NAMES[NAMES.index(step):] if s in steps]
    if record.get("backup"):
        state["backup"] = record["backup"]
    return script, record["mode"]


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


def run_script(script, env, log, language="sk", arguments=()):
    if script.startswith("@grass "):
        cmd = grass_command(script)
        if not cmd:
            print(cli_text("grass_missing", language)); return 1
    else:
        cmd = [sys.executable, os.path.join(SCR, script), *arguments]
    t0 = time.time()
    with open(log, "a", encoding="utf8") as lf:
        lf.write("\n===== %s  %s\n" % (time.strftime("%H:%M:%S"), cmd if isinstance(cmd, str) else " ".join(cmd)))
        lf.flush()
        if env.get("MUSES_PROJECT_LAYOUTS") == "1" and isinstance(cmd, list):
            # Keep full diagnostics in the file, and show service failures in the dock.
            with subprocess.Popen(cmd, cwd=SCR, env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace") as p:
                last = ""
                for line in p.stdout:
                    lf.write(line)
                    if line.strip():
                        last = line.strip()
                    if line.lstrip().startswith(("retry ", "FAIL ", "Overpass ", "[mapy] ", "[kataster] ", "[obvod] ")):
                        lf.flush()
                        print(line.strip())
                if p.wait() and last and not vupop_outage(script, p.returncode, env):
                    print("Chyba –", last[:300])
        else:
            p = subprocess.run(cmd, cwd=SCR, env=env, stdout=lf, stderr=subprocess.STDOUT,
                               shell=isinstance(cmd, str))
    status = "OK" if p.returncode == 0 else cli_text("error_status", language, code=p.returncode)
    if vupop_outage(script, p.returncode, env):
        status = cli_text("partial_status", language)
    print("  %-18s %s  (%.0f s)" % (script.replace("@grass ", ""), status, time.time() - t0))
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
    ap.add_argument("--complete-vupop", action="store_true", help=cli_text("complete_help", language))
    ap.add_argument("--resume-waiting", metavar="RUN_ID",
                    help="Resume after a service outage" if language == "en" else "Pokračovať po výpadku služby")
    ap.add_argument("--list", action="store_true", help=cli_text("list_help", language))
    a = ap.parse_args(argv)
    if a.resume_waiting is not None and (a.steps or a.start or a.list or a.complete_vupop or not a.site):
        ap.error("--resume-waiting RUN_ID --site SITE")
    if a.complete_vupop and (a.steps or a.start or a.list or not a.site):
        ap.error(cli_text("complete_usage", language))
    if a.list or not a.site:
        for n, d, s in STEPS: print("%-10s %s  [%s]" % (n, EN_STEPS[n] if language == "en" else d, ", ".join(x.replace("@grass ", "") for x in s)))
        return
    env = dict(os.environ, KP_SITE=a.site, KP_LANG=language, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", QGIS_ROOT=qgis_root())
    env.pop("KP_AUTO_WITHOUT_VUPOP", None)
    env.pop("KP_COMPLETE_VUPOP", None)
    env["KP_ALLOW_VUPOP_FALLBACK"] = "1"
    # Older QGIS Desktop docks launch python3.exe directly, without python-qgis.bat.
    if os.name == "nt":
        bindings = Path(env["QGIS_ROOT"]) / "apps/qgis/python"
        paths = env.get("PYTHONPATH", "").split(os.pathsep)
        if (bindings / "qgis").is_dir() and bindings not in map(Path, paths):
            env["PYTHONPATH"] = os.pathsep.join([str(bindings), *filter(None, paths)])
    os.environ["KP_SITE"] = a.site
    os.environ["KP_LANG"] = language
    import site_cfg
    steps = list(a.steps or (NAMES[NAMES.index(a.start):] if a.start else NAMES))
    if a.complete_vupop:
        steps = ["complete-vupop"]
    if site_cfg.cfg("obvod_shp") and "obvod_ku" in steps and not a.steps: steps.remove("obvod_ku")
    logd = os.path.join(site_cfg.ROOT, "log"); os.makedirs(logd, exist_ok=True)
    run_id = env.pop("MUSES_RUN_ID", "")
    if not RUN_ID.fullmatch(run_id) or (Path(logd) / (run_id + ".json")).exists():
        run_id = datetime.now().strftime("run_%Y%m%d_%H%M%S_%f")
    log = str(Path(logd) / (run_id + ".log"))
    report = Path(log).with_suffix(".json")
    root = Path(site_cfg.ROOT)
    print(cli_text("site_status", language, name=site_cfg.KU["nazov"], code=site_cfg.KU["kod"], root=site_cfg.ROOT, log=log))
    state = {"site": a.site, "started_utc": run_checks.now(), "steps": steps, "scripts": [], "mode": "full",
             "status": "running", "errors": [], "log": log}
    if hasattr(site_cfg, "SITE"):
        config = Path(site_cfg.SITE["_path"])
        state["configuration"] = dict(path=str(config), sha256=run_checks.digest(config),
                                      derived_boundary=not bool(site_cfg.cfg("obvod_shp")))
    failed = state["errors"]
    result = 0
    first_script = None
    try:
        if a.resume_waiting is not None:
            first_script, mode = resume_plan(logd, a.resume_waiting, state)
            steps = state["steps"]
            if mode == "without-vupop" and "stiahnut" in steps:
                partial_mode(state, env, language, resumed=True)
        run_checks.write_json(report, state)
        if a.complete_vupop:
            from complete_vupop import complete

            def invoke(script, child, arguments):
                start = time.monotonic()
                code = run_script(script, child, log, language, arguments)
                state["scripts"].append(dict(name=script, step="complete-vupop", arguments=list(arguments),
                                             exit=code, seconds=round(time.monotonic() - start, 2)))
                run_checks.write_json(report, state)
                return code

            result = complete(site_cfg, env, run_id, state, invoke)
            steps = []
        # A fresh download always retries VÚPOP. Later runs from a selected step
        # must honour the inputs that were actually downloaded for this workspace.
        mode_file = root / "data/source_mode.json"
        if ("stiahnut" not in steps and set(steps).difference({"obvod_ku", "obvod"})
                and mode_file.is_file()):
            saved = json.loads(mode_file.read_text(encoding="utf-8"))
            if saved["mode"] == "without-vupop":
                partial_mode(state, env, language, resumed=True)
            elif saved["mode"] == "completed-vupop":
                if steps != ["projekt"]:
                    raise ValueError(cli_text("complete_resume", language))
                state["mode"] = saved["mode"]
                env["KP_COMPLETE_VUPOP"] = "1"
        if not first_script and set(steps).intersection(("obvod", "priprava", "vm1", "historia", "muses", "vzfu")):
            backup = run_checks.backup_proposal(root, Path(site_cfg.GPKG), run_id)
            if backup:
                state["backup"] = backup
                print("Backup:", backup)
        for n, d, scripts in STEPS:
            if n not in steps:
                continue
            if first_script:
                scripts = scripts[scripts.index(first_script):]
                first_script = None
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
                if vupop_outage(script, code, env):
                    partial_mode(state, env, language)
                    run_checks.write_json(report, state)
                    continue
                if code:
                    failed.append(script)
                    if code in DOWNLOADS.get(script, ()):
                        result = code
                        state["retry"] = dict(code=code, step=n, script=script)
                    if result == WFS_UNAVAILABLE:
                        state["unavailable"] = "INSPIRE CP WFS / ZBGIS"
                    if n != "mapy":
                        break
            partial = state["mode"] == "without-vupop"
            if n == "obvod_ku" and not failed and (root / "data/hranica_zdroj.json").is_file():
                state["boundary_source"] = json.loads((root / "data/hranica_zdroj.json").read_bytes())
            if n == "mapy":
                catalog = SUPPORTED if partial else run_checks.CATALOG
                checks = run_checks.verify_maps(root / "mapy", previous, catalog=catalog)
                state["maps"] = checks
                if checks["incomplete"]:
                    print("Missing or invalid sheets:", ", ".join(checks["incomplete"]))
                    failed.append(f"mapy {len(checks['complete'])}/{checks['expected']}")
                elif partial and not failed:
                    run_checks.archive_omitted_maps(root, run_id, SKIPPED)
            if n in ("stiahnut", "priprava", "projekt"):
                state["sources"] = run_checks.input_manifest(root, without_vupop=partial)
            if n == "stiahnut" and not failed:
                mode_file.parent.mkdir(parents=True, exist_ok=True)
                run_checks.write_json(mode_file, {"mode": state["mode"], "run_id": run_id})
                if not site_cfg.cfg("obvod_shp") and (root / "data/raw/ku_hranica.geojson").is_file():
                    from input_cache import document_inputs

                    document_inputs(root, site_cfg.KU)
            if n == "projekt" and not failed and (root / "tabulky/project_qa.json").is_file():
                state["project_report"] = str(root / "tabulky/project_qa.json")
            if failed:
                state["skipped_steps"] = [s for s in steps if NAMES.index(s) > NAMES.index(n)]
                if n != "mapy":
                    print(cli_text("required_step_failed", language))
                break
            run_checks.write_json(report, state)
    except (OSError, ValueError, RuntimeError, sqlite3.Error, KeyError, TypeError) as exc:
        result = 0
        state.pop("retry", None)
        failed.append(str(exc))
        print("Chyba –", exc)
    finally:
        state["finished_utc"] = run_checks.now()
        state["status"] = "failed" if failed or sys.exc_info()[0] else "passed"
        if result == VUPOP_UNAVAILABLE:
            state["status"] = "waiting-vupop"
        elif result and "retry" in state:
            state["status"] = "waiting-service"
        run_checks.write_json(report, state)
    if result:
        sys.exit(result)
    print(cli_text("done", language) if not failed else cli_text("done_with_errors", language, scripts=", ".join(failed)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
