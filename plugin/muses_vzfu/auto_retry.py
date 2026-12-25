# SPDX-License-Identifier: GPL-3.0-only
"""Profile-local retry queue. Only a positive network probe can start a calculation."""
import hashlib
import json
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path

import yaml
from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QProcess, QTimer
from qgis.PyQt.QtWidgets import QApplication

from .retry_store import Store
from .site_storage import read_site

INTERVAL = 10 * 60
SERVICES = {42: "VÚPOP", 43: "Kataster ÚGKK / ZBGIS", 44: "DMR (WCS)", 45: "ZBGIS (WMS)",
            46: "OSM Overpass", 47: "ŠGÚDŠ", 48: "DVRM05"}
ERRORS = (OSError, sqlite3.Error, ValueError, TypeError, KeyError, RuntimeError, yaml.YAMLError)
TOKEN = re.compile(r"run_\d{8}_\d{6}_\d{6}")


def run_id():
    return datetime.now().strftime("run_%Y%m%d_%H%M%S_%f")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_report(root, token):
    if not TOKEN.fullmatch(token):
        raise ValueError("Chybný identifikátor výpočtu.")
    path = root / "log" / (token + ".json")
    result = json.loads(path.read_bytes())
    if not isinstance(result, dict):
        raise ValueError("Neplatný záznam výpočtu.")
    return result


def make_job(site, root, code, token="", delay=INTERVAL):
    job = dict(code=code, run=token, due=time.time() + delay, config=digest(site), enabled=True)
    if code == 42:
        job["qa"] = digest(root / "tabulky/project_qa.json")
    else:
        report = read_report(root, token)
        if (code not in SERVICES or report.get("status") != "waiting-service"
                or report.get("site") != str(site) or report["retry"]["code"] != code
                or report["configuration"]["sha256"] != job["config"]):
            raise ValueError("Výpočet nezodpovedá záznamu o výpadku služby.")
        job["log"] = digest(root / "log" / (token + ".json"))
    return job


def files_busy(gpkg):
    # A different QGIS instance may still be using this folder, even on a clean canvas.
    for suffix in ("-wal", "-journal"):
        journal = Path(str(gpkg) + suffix)
        if journal.exists() and journal.stat().st_size:
            return True
    if os.name == "nt" and gpkg.is_file():
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel.CreateFileW
        create.restype = wintypes.HANDLE
        create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                           wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        handle = create(str(gpkg), 0x80000000, 0, None, 3, 0, None)  # read-only, OPEN_EXISTING
        if handle == wintypes.HANDLE(-1).value:
            return True
        kernel.CloseHandle(wintypes.HANDLE(handle))
    return False


class AutoRetry:
    def __init__(self, owner):
        self.owner = owner
        profile = Path(os.environ.get("MUSES_RETRY_PROFILE") or QgsApplication.qgisSettingsDirPath())
        self.store = Store(profile / "muses_vzfu/auto_retry.sqlite")
        self.probe = self.worker = self.lock = self.restore = None
        self.site = self.job = None
        self.stopped = False
        self.timer = QTimer(owner.iface.mainWindow())
        self.timer.timeout.connect(self.tick)
        self.timer.start(5000)

    def stop(self):
        self.stopped = True
        self.timer.stop()
        self.timer.deleteLater()
        if self.probe:
            self.probe.kill()
        # A calculation already publishing a project must finish and release its lock.

    def display(self, problem=""):
        p = self.owner
        if self.stopped or not p.dock:
            return
        try:
            job = self.store.get(p.site) if p.site else None
        except ERRORS as exc:
            problem, job = str(exc), None
        p.auto_check.blockSignals(True)
        p.auto_check.setChecked(not job or job.get("enabled", True))
        p.auto_check.blockSignals(False)
        p.auto_check.setEnabled(bool(p.site and not p.process and not self.worker))
        text = ""
        if self.worker:
            text = f"Automaticky pokračujem · {self.site.stem} · {SERVICES[self.job['code']]}"
        elif job and job.get("code") in SERVICES:
            name = SERVICES[job["code"]]
            if not job.get("enabled", True):
                text = f"{name} · automatické pokračovanie je vypnuté."
            elif job.get("paused"):
                text = f"{name} · {job['paused']}"
            elif self.probe and self.site == p.site:
                text = f"Overujem dostupnosť – {name}…"
            else:
                when = time.strftime("%H:%M", time.localtime(job["due"]))
                text = f"{name} · ďalšia kontrola o {when}."
                if job.get("note"):
                    text += " " + job["note"]
        if problem:
            text = f"Automatické pokračovanie – {problem}"
        p.auto_status.setText(text)
        p.auto_status.setVisible(bool(text))

    def select(self):
        """Recognize existing portable partial projects once the user selects them."""
        p = self.owner
        try:
            if p.published_mode == "without-vupop" and self.store.get(p.site) is None:
                lock = self.store.claim(p.site)
                if lock:
                    try:
                        if self.store.get(p.site) is None:
                            self.store.put(p.site, make_job(p.site, p.root, 42, delay=0))
                    finally:
                        lock.release()
            self.display()
        except ERRORS as exc:
            self.display(str(exc))

    def toggle(self, enabled):
        p = self.owner
        if not p.site or p.process or self.worker:
            return
        try:
            job = self.store.get(p.site) or {}
            if enabled and not job.get("code") and p.published_mode == "without-vupop":
                job = make_job(p.site, p.root, 42)
            job.update(enabled=enabled, due=time.time())
            job.pop("paused", None)
            job.pop("note", None)
            self.store.put(p.site, job)
            self.display()
        except ERRORS as exc:
            self.display(str(exc))

    def result(self, site, root, token, code, published_partial=False, expected=None):
        """Replace only the job that this process started. Keep explicit opt-outs."""
        old = expected or self.store.get(site) or {}
        enabled = old.get("enabled", True)
        if code in SERVICES and code != 42:
            try:
                job = make_job(site, root, code, token)
            except ERRORS:
                # Never run an older job against partially replaced inputs.
                if old:
                    self.store.replace_if(site, old, dict(old, paused="Chýba platný záznam posledného výpočtu."))
                raise
        elif (code == 42 or (code == 0 and published_partial)):
            job = make_job(site, root, 42)
        elif code and old.get("code"):
            job = dict(old, paused="Výpočet sa zastavil. Skontrolujte posledný záznam v priečinku log.")
        else:
            job = {}
        if job or not enabled:
            job["enabled"] = enabled
        if expected is not None:
            self.store.replace_if(site, expected, job or None)
        elif job:
            self.store.put(site, job)
        else:
            self.store.remove(site)

    def tick(self):
        if self.stopped or self.probe or self.worker or self.owner.process:
            return
        try:
            if self.timer.interval() != 30000:
                self.timer.setInterval(30000)
            now = time.time()
            for key, job in self.store.load().items():
                if (not job.get("enabled") or job.get("paused") or job.get("code") not in SERVICES
                        or job.get("due", 0) > now):
                    continue
                site = Path(key)
                # Reserve the next poll before opening a socket. A second QGIS skips it.
                reserved = dict(job, due=now + INTERVAL)
                if not self.store.replace_if(site, job, reserved):
                    continue
                self.site, self.job = site, reserved
                try:
                    self.check()
                except ERRORS as exc:
                    self.pause(str(exc))
                break
            self.display()
        except ERRORS as exc:
            self.display(str(exc))

    def check(self):
        from .panel import RUNTIME, interpreter, process_environment
        if not self.site.is_file():
            self.defer("Priečinok územia nie je dostupný.")
            return
        program = interpreter()
        probe = self.probe = QProcess(self.owner.iface.mainWindow())
        probe.setProcessEnvironment(process_environment())
        probe.setWorkingDirectory(str(RUNTIME))
        probe.finished.connect(lambda code, *_: self.checked(probe, code))
        probe.errorOccurred.connect(lambda err: self.checked(probe, 2)
                                   if err == QProcess.ProcessError.FailedToStart else None)
        probe.start(program, ["-s", str(RUNTIME / "scripts/probe_services.py"), str(self.job["code"])])

    def pause(self, message):
        self.store.replace_if(self.site, self.job, dict(self.job, paused=message))

    def defer(self, message):
        self.store.replace_if(self.site, self.job, dict(self.job, note=message, due=time.time() + INTERVAL))

    def checked(self, probe, code):
        if self.probe is not probe:
            return
        self.probe = None
        probe.deleteLater()
        if self.stopped:
            return
        try:
            if code == 1:
                self.defer("Služba zatiaľ neodpovedá.")
            elif code:
                self.pause("Nepodarilo sa spustiť kontrolu služby. Skontrolujte inštaláciu doplnku.")
            elif self.owner.process or QApplication.activeModalWidget():
                self.defer("Čakám na ukončenie práce v QGIS.")
            else:
                self.lock = self.store.claim(self.site)
                if self.lock and self.store.get(self.site) == self.job:
                    self.resume()
        except ERRORS as exc:
            self.pause(str(exc))
        finally:
            if not self.worker:
                self.release()
            self.display()

    def resume(self):
        from .panel import RUNTIME, QgsProject, interpreter, process_environment, published_maps
        site, job = self.site, self.job
        config, root = read_site(site)
        self.root = root
        if digest(site) != job["config"]:
            self.pause("Nastavenia sa zmenili. Skontrolujte výpočet a spustite ho ručne.")
            return
        if job["code"] == 42:
            path = root / "tabulky/project_qa.json"
            report = json.loads(path.read_bytes())
            marker = root / "data/source_mode.json"
            if (not isinstance(report, dict) or report.get("mode") != "without-vupop"
                    or digest(path) != job["qa"] or not published_maps(root / (site.stem + ".qgz"), report)
                    or (marker.exists() and json.loads(marker.read_bytes())["mode"] != "without-vupop")):
                self.pause("Projekt sa zmenil. Skontrolujte mapy a zdroje údajov.")
                return
            options = ["--complete-vupop"]
        else:
            token = job["run"]
            if (not TOKEN.fullmatch(token) or digest(root / "log" / (token + ".json")) != job["log"]
                    or any(p.stem > token and TOKEN.fullmatch(p.stem) for p in (root / "log").glob("run_*.json"))):
                self.pause("Výpočet sa zmenil. Skontrolujte záznamy v priečinku log.")
                return
            options = ["--resume-waiting", token]
        program = interpreter()
        gpkg = (root / "data" / config.get("gpkg", site.stem + ".gpkg")).resolve()
        project = QgsProject.instance()
        current = project.fileName()
        if current and Path(current).resolve() in (root / (site.stem + ".qgz"), root / "podklady.qgz"):
            if project.isDirty() or any(layer.isEditable() or layer.providerType() == "memory"
                                        for layer in project.mapLayers().values()):
                self.defer("Najprv uložte projekt a ukončite úpravy vrstiev.")
                return
            if not self.owner.iface.newProject(False) or project.fileName() or project.mapLayers():
                self.defer("Zatvorte otvorený projekt územia.")
                return
            self.restore = current
        elif any(str(gpkg).replace("\\", "/").casefold() in str(layer.source()).replace("\\", "/").casefold()
                 for layer in project.mapLayers().values()):
            self.defer("Údaje sú otvorené v inom projekte.")
            return
        if files_busy(gpkg):
            self.defer("Údaje používa iné okno. Zatvorte projekt územia.")
            return
        if self.store.get(site) != job:
            return
        self.token = run_id()
        env = process_environment()
        env.insert("MUSES_RUN_ID", self.token)
        child = self.worker = QProcess(self.owner.iface.mainWindow())
        child.setWorkingDirectory(str(RUNTIME))
        child.setProcessEnvironment(env)
        child.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        child.readyReadStandardOutput.connect(self.output)
        child.finished.connect(lambda code, *_: self.finished(child, code))
        child.errorOccurred.connect(lambda err: self.finished(child, 1)
                                   if err == QProcess.ProcessError.FailedToStart else None)
        if self.owner.dock:
            self.owner.controls()
        child.start(program, [str(RUNTIME / "run.py"), "--site", str(site), *options])

    def output(self):
        if self.worker:
            text = bytes(self.worker.readAllStandardOutput()).decode("utf-8", "replace")
            if not self.stopped and self.owner.site == self.site and text.strip():
                self.owner.log.appendPlainText(text.rstrip())

    def release(self):
        from .panel import QgsProject
        if self.lock:
            self.lock.release()
            self.lock = None
        previous, self.restore = self.restore, None
        if previous and not self.stopped:
            project = QgsProject.instance()
            if not project.fileName() and not project.isDirty() and not project.mapLayers():
                self.owner.iface.addProject(previous)

    def finished(self, child, code):
        if child is not self.worker:
            return
        self.output()
        self.worker = None
        child.deleteLater()
        p = self.owner
        try:
            partial = False
            if code == 0:
                state = read_report(self.root, self.token)
                if state["status"] != "passed" or state["site"] != str(self.site):
                    raise ValueError("Výsledok automatického výpočtu sa nepodarilo overiť.")
                partial = state["mode"] == "without-vupop" and bool(state.get("project_report"))
            self.result(self.site, self.root, self.token, code, partial, self.job)
        except ERRORS as exc:
            self.pause(str(exc))
        finally:
            self.release()
            if not self.stopped and p.dock:
                p.controls()
                if p.site == self.site:
                    p.refresh()
                    if not code and p.published_mode == "completed-vupop":
                        p.feedback("VÚPOP je dostupný. Doplnených 10 máp, spolu 39 z 39.")
                    elif not code:
                        p.feedback("Automatické pokračovanie je dokončené. Skontrolujte výsledky.")
                    elif code not in SERVICES:
                        p.feedback("Výpočet sa zastavil. Podrobnosti nájdete v priečinku log.")
                p.detect_site()
                self.display()
