# SPDX-FileCopyrightText: 2026 Anton Rakhno
# SPDX-License-Identifier: GPL-3.0-only
"""Sequential test run of many sites (sites/t_order.txt) with statistics and cleanup.

For every site: run.bat --site <site>, collect statistics into work/_tests/<site>/stats.json
and a row in work/_tests/stats.csv, keep PDF maps, CSV tables, logs and small text outputs,
then delete large data (work/<site>/data, PNG previews).

Resumable: a site with an existing stats.json is skipped. Usage:
    python tools/terrain_batch.py [--only t_mojs t_cicov] [--timeout-h 3] [--min-free-gb 15]
"""
import argparse, csv, glob, json, os, re, shutil, subprocess, sys, time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(REPO, "work")
OUT = os.path.join(WORK, "_tests")
EXPECTED_SHEETS = 39


def dir_size(path):
    total = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def site_meta(site):
    path = os.path.join(REPO, "sites", site + ".yaml")
    text = open(path, encoding="utf8").read()
    first = text.splitlines()[0]
    m = re.match(r"# Testovacia konfigurácia: (.+?) – (.+)\.$", first)
    kod = re.search(r'kod: "(\d+)"', text).group(1)
    return {"ku": m.group(1) if m else site, "celok": m.group(2) if m else "", "kod": kod}


def parse_stdout(text):
    """Per-script status lines printed by run.py: '  script.py   OK  (12 s)'."""
    scripts = []
    for line in text.splitlines():
        m = re.match(r"\s+(\S+\.py)\s+(.+?)\s+\((\d+) s\)\s*$", line)
        if m:
            scripts.append({"script": m.group(1), "ok": m.group(2) == "OK", "status": m.group(2), "s": int(m.group(3))})
    return scripts


def log_errors(logdir):
    """Last exception line of every failed block and all warning-like lines from run logs."""
    errors, warnings = [], []
    for log in sorted(glob.glob(os.path.join(logdir, "run_*.log"))):
        block, cmd = [], ""
        for line in open(log, encoding="utf8", errors="replace").read().splitlines() + ["===== END"]:
            if line.startswith("===== "):
                tb = [l for l in block if re.match(r"^\w*(Error|Exception|Exit)\b|^\w+Error:|^RuntimeError|^SystemExit", l.strip())]
                if any(l.startswith("Traceback") for l in block) or tb:
                    errors.append({"cmd": cmd, "error": (tb[-1] if tb else block[-1] if block else "").strip()[:400]})
                block, cmd = [], os.path.basename(line.split()[-1]) if line.split() else ""
            else:
                block.append(line)
                low = line.lower()
                if ("warn" in low or "varovanie" in low or "upozornenie" in low or "pozor" in low) and len(warnings) < 200:
                    warnings.append(line.strip()[:300])
    return errors, warnings


def read_tables(tabdir):
    tables = {}
    for f in sorted(glob.glob(os.path.join(tabdir, "*.csv"))):
        try:
            rows = list(csv.reader(open(f, encoding="utf-8-sig", errors="replace"), delimiter=";"))
        except Exception as e:  # keep going, record the problem
            rows = [["read error", str(e)]]
        tables[os.path.basename(f)] = rows[:200]
    return tables


def run_site(site, timeout_h):
    meta = site_meta(site)
    root = os.path.join(WORK, site)
    dst = os.path.join(OUT, site)
    os.makedirs(dst, exist_ok=True)
    t0 = time.time()
    cmd = ["cmd", "/c", os.path.join(REPO, "run.bat"), "--site", site]
    try:
        p = subprocess.run(cmd, cwd=REPO, capture_output=True, timeout=timeout_h * 3600,
                           encoding="utf8", errors="replace")
        code, stdout, stderr = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        code = "timeout"
        stdout = (e.stdout or b"").decode("utf8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        stderr = (e.stderr or b"").decode("utf8", "replace") if isinstance(e.stderr, bytes) else (e.stderr or "")
        subprocess.run(["taskkill", "/F", "/T", "/IM", "python-qgis.exe"], capture_output=True)
    duration = time.time() - t0
    open(os.path.join(dst, "stdout.txt"), "w", encoding="utf8").write(stdout)
    open(os.path.join(dst, "stderr.txt"), "w", encoding="utf8").write(stderr)

    scripts = parse_stdout(stdout)
    pdfs = sorted(os.path.relpath(f, os.path.join(root, "mapy")) for f in glob.glob(os.path.join(root, "mapy", "**", "*.pdf"), recursive=True))
    sizes = {d: dir_size(os.path.join(root, d)) for d in ("data", "mapy", "tabulky", "log")}
    errors, warnings = log_errors(os.path.join(root, "log"))
    small = {}
    for f in glob.glob(os.path.join(root, "data", "*.txt")):
        small[os.path.basename(f)] = open(f, encoding="utf8", errors="replace").read()[:2000]
    stats = dict(meta, site=site, exit=code, duration_min=round(duration / 60, 1),
                 scripts=scripts, failed=[s["script"] for s in scripts if not s["ok"]],
                 n_pdf=len(pdfs), missing_sheets=EXPECTED_SHEETS - len(pdfs), pdfs=pdfs,
                 size_mb={k: round(v / 2**20, 1) for k, v in sizes.items()}, errors=errors,
                 warnings=warnings, data_txt=small, tables=read_tables(os.path.join(root, "tabulky")),
                 finished=time.strftime("%Y-%m-%d %H:%M:%S"))

    # keep: PDFs, tables, logs (copied), historical control image; delete large data
    for sub in ("tabulky", "log"):
        if os.path.isdir(os.path.join(root, sub)):
            shutil.copytree(os.path.join(root, sub), os.path.join(dst, sub), dirs_exist_ok=True)
    hk = os.path.join(root, "data", "raw", "img", "hist_kontrola.png")
    if os.path.exists(hk):
        shutil.copy2(hk, os.path.join(dst, "hist_kontrola.png"))
    shutil.rmtree(os.path.join(root, "data"), ignore_errors=True)
    shutil.rmtree(os.path.join(root, "mapy", "nahlad"), ignore_errors=True)
    stats["size_after_mb"] = round(dir_size(root) / 2**20, 1)

    json.dump(stats, open(os.path.join(dst, "stats.json"), "w", encoding="utf8"), ensure_ascii=False, indent=1)
    row = {"site": site, "ku": meta["ku"], "kod": meta["kod"], "celok": meta["celok"], "exit": code,
           "duration_min": stats["duration_min"], "n_pdf": len(pdfs), "failed": " ".join(stats["failed"]),
           "n_errors": len(errors), "first_error": errors[0]["error"] if errors else "",
           "data_mb": stats["size_mb"]["data"], "kept_mb": stats["size_after_mb"], "finished": stats["finished"]}
    path = os.path.join(OUT, "stats.csv")
    new = not os.path.exists(path)
    with open(path, "a", encoding="utf-8-sig" if new else "utf8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row), delimiter=";")
        if new:
            w.writeheader()
        w.writerow(row)
    return row


# ŠGÚDŠ (ags.geology.sk) is not awaited: it was down for days; prep1.py then creates empty geology layers.
SERVICES = {"ÚGKK": "https://inspirews.skgeodesy.sk/geoserver/cp/ows?service=WFS&request=GetCapabilities",
            "VÚPOP": "https://portal.vupop.sk/arcgis/rest/services?f=json"}


def wait_services(max_wait_h=24):
    """Block until the ÚGKK and VÚPOP data services answer."""
    import urllib.request
    t0 = time.time()
    while True:
        down = []
        for name, url in SERVICES.items():
            try:
                urllib.request.urlopen(url, timeout=60).read(100)
            except Exception as e:
                down.append("%s (%s)" % (name, str(e)[:80]))
        if not down:
            return True
        if time.time() - t0 > max_wait_h * 3600:
            print("services still down after %d h: %s" % (max_wait_h, ", ".join(down)), flush=True)
            return False
        print("%s waiting for: %s" % (time.strftime("%H:%M"), ", ".join(down)), flush=True)
        time.sleep(600)


def download_failed(site):
    """True when a required VÚPOP layer failed to download during the run."""
    for log in glob.glob(os.path.join(WORK, site, "log", "run_*.log")):
        text = open(log, encoding="utf8", errors="replace").read()
        if re.search(r"^FAIL (bpej|lpis) ", text, re.M):
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="+")
    ap.add_argument("--timeout-h", type=float, default=3)
    ap.add_argument("--min-free-gb", type=float, default=15)
    a = ap.parse_args()
    order = a.only or [l.strip() for l in open(os.path.join(REPO, "sites", "t_order.txt"), encoding="utf8") if l.strip()]
    os.makedirs(OUT, exist_ok=True)
    for i, site in enumerate(order, 1):
        if os.path.exists(os.path.join(OUT, site, "stats.json")):
            print("[%d/%d] %s skip (done)" % (i, len(order), site), flush=True)
            continue
        free = shutil.disk_usage(REPO).free / 2**30
        if free < a.min_free_gb:
            print("STOP: only %.1f GB free" % free, flush=True)
            sys.exit(2)
        for attempt in range(3):
            if not wait_services():
                sys.exit(3)
            print("[%d/%d] %s start %s (attempt %d)" % (i, len(order), site, time.strftime("%H:%M"), attempt + 1), flush=True)
            shutil.rmtree(os.path.join(WORK, site), ignore_errors=True)
            r = run_site(site, a.timeout_h)
            if not download_failed(site):
                break
            # the service dropped during the run: keep the attempt for the statistics, run again
            print("[%d/%d] %s download failed, retry" % (i, len(order), site), flush=True)
            bad = os.path.join(OUT, "_retries", "%s_%d" % (site, attempt + 1))
            shutil.rmtree(bad, ignore_errors=True)
            shutil.move(os.path.join(OUT, site), bad)
            with open(os.path.join(bad, "..", "retries.txt"), "a", encoding="utf8") as f:
                f.write("%s attempt %d download failed %s\n" % (site, attempt + 1, time.strftime("%Y-%m-%d %H:%M")))
        print("[%d/%d] %s exit=%s %s min pdf=%s failed=%s data=%s MB" % (i, len(order), site, r["exit"], r["duration_min"],
              r["n_pdf"], r["failed"] or "-", r["data_mb"]), flush=True)
    print("ALL DONE", flush=True)


if __name__ == "__main__":
    main()
