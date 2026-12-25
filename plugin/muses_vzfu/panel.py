# SPDX-License-Identifier: GPL-3.0-only
"""QGIS dock for creating, running and revisiting portable calculation folders."""
import json
import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import yaml
from qgis.core import QgsApplication, QgsProject
from qgis.PyQt.QtCore import QProcess, QProcessEnvironment, Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QIcon
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDockWidget,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

try:
    from qgis.PyQt.QtGui import QAction
except ImportError:
    from qgis.PyQt.QtWidgets import QAction

from .auto_retry import AutoRetry, ERRORS as RETRY_ERRORS, SERVICES, read_report, run_id
from .review_store import REVIEWABLE, record
from .site_dialog import SiteDialog
from .site_storage import create_site, read_site, saved_site, validated_boundary

RUNTIME = Path(__file__).resolve().parent / "runtime"
LOGO = Path(__file__).with_name("logo.svg")
SITE_ERRORS = (ValueError, KeyError, TypeError, OSError, RuntimeError, yaml.YAMLError)
BOUNDARY_JOB = "Iba obvod a kontrola výmer"
PARTIAL_NOTICE = "Pracovná verzia bez VÚPOP · dostupných 29 z 39 máp."
PARTIAL_INPUTS = "Podklady bez VÚPOP. Mapové listy zatiaľ nie sú overené."
COMPLETED_NOTICE = ("Pracovná verzia · 39 z 39 máp. Pôvodných 29 máp a návrh ciest zostali "
                    "bez zmeny. Rozsah doplnenia nájdete v sprava.md.")
COMPLETED_HINT = "Po doplnení VÚPOP použite „Projekt a správa“ alebo „Celý výpočet“."
JOBS = {
    "Celý výpočet": [],
    BOUNDARY_JOB: ["--steps", "obvod_ku", "obvod"],
    "Načítať a overiť podklady": ["--steps", "stiahnut", "priprava"],
    "Od prípravy údajov": ["--from", "priprava"],
    "Od návrhu MÚSES": ["--from", "muses"],
    "Od návrhu VZFU": ["--from", "vzfu"],
    "Mapy, projekt a správa": ["--steps", "mapy", "projekt"],
    "Projekt a správa": ["--steps", "projekt"],
}
RESUME_JOBS = {"Od prípravy údajov", "Od návrhu MÚSES", "Od návrhu VZFU", "Mapy, projekt a správa"}


def published_maps(project, report):
    """Only count published PDFs from the installed catalog, never paths supplied by the report."""
    if report.get("project") != project.name or not project.is_file():
        return False
    skipped = report.get("skipped", {})
    outputs = report.get("outputs", {})
    if not isinstance(skipped, dict) or not isinstance(outputs, dict):
        return False
    expected = 29 if report.get("mode") == "without-vupop" else 39
    catalog = set((RUNTIME / "scripts/map_catalog.txt").read_text(encoding="utf-8").splitlines())
    sheets = catalog.difference(skipped)
    if len(sheets) != expected or len(skipped) != len(catalog) - expected:
        return False
    for sheet in sheets:
        name = f"mapy/{sheet}.pdf"
        path = project.parent / name
        if name not in outputs or not path.is_file():
            return False
        with path.open("rb") as pdf:
            if pdf.read(5) != b"%PDF-":
                return False
    return True


def boundary_site(template, boundary):
    """Keep the CLI site layout for legacy work folders only."""
    template = template.resolve()
    boundary = validated_boundary(boundary)
    config = yaml.safe_load(template.read_text(encoding="utf-8-sig"))
    base = "local_ppu_" + template.stem.removeprefix("local_ppu_")
    number = 1
    while True:
        slug = base if number == 1 else f"{base}_{number}"
        path = template.with_name(slug + ".yaml")
        if not path.exists() and not (template.parents[1] / "work" / slug).exists():
            break
        number += 1
    config.pop("rozsah", None)
    config.update(obvod_shp=str(boundary), pracovny_priecinok="../work/" + slug, gpkg=slug + ".gpkg")
    with path.open("x", encoding="utf-8") as file:
        yaml.safe_dump(config, file, allow_unicode=True, sort_keys=False)
    return path


def interpreter():
    base = Path(QgsApplication.prefixPath())
    if os.name == "nt":
        candidate = base.parent.parent / "bin/python3.exe"
        if not candidate.is_file():
            raise ValueError(f"Nenájdený Python QGIS v {candidate}")
        return str(candidate)
    return shutil.which("python3") or "/usr/bin/python3"


def process_environment():
    env = QProcessEnvironment.systemEnvironment()
    env.remove("KP_TERRAIN_MODE")
    env.remove("KP_AUTO_WITHOUT_VUPOP")
    env.remove("KP_COMPLETE_VUPOP")
    env.insert("MUSES_PROJECT_LAYOUTS", "1")
    env.insert("PYTHONDONTWRITEBYTECODE", "1")
    env.insert("PYTHONUTF8", "1")
    env.insert("PYTHONUNBUFFERED", "1")
    env.insert("QT_QPA_PLATFORM", "offscreen")
    if os.name == "nt":
        # QGIS Desktop adds PyQGIS to its own sys.path, not the child's PYTHONPATH.
        prefix = Path(QgsApplication.prefixPath())
        env.insert("QGIS_ROOT", str(prefix.parent.parent))
        env.insert("MUSES_QGIS_PREFIX", str(prefix))
        paths = [str(prefix / "python"), env.value("PYTHONPATH")]
        env.insert("PYTHONPATH", os.pathsep.join(filter(None, paths)))
    return env


def missing_input(job, gpkg):
    """A preview GeoPackage may contain the boundary but no design inputs."""
    required = {
        "Načítať a overiť podklady": "obvod",
        "Od prípravy údajov": "obvod",
        "Od návrhu MÚSES": "vm1_raw",
        "Od návrhu VZFU": "biocentra",
        "Mapy, projekt a správa": "hony",
        "Projekt a správa": "hony",
    }.get(job)
    if required and gpkg.is_file():
        with closing(sqlite3.connect(gpkg.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            if db.execute("SELECT 1 FROM gpkg_contents WHERE table_name = ?", (required,)).fetchone():
                if job == "Od prípravy údajov":
                    raw = gpkg.parent / "raw"
                    for name in ("katastre.geojson", "osm.json", "geologia50.geojson",
                                 "wms-ps_ProtectedSite.geojson", "dmr.tif", "img/hm3.jpg"):
                        if not (raw / name).is_file():
                            return f"raw/{name}"
                return None
    return required


class Plugin:
    def __init__(self, iface):
        self.iface = iface
        self.dock = None
        self.site = None
        self.process = None
        self.completing = False
        self.restore_project = None
        self.observed_project = None
        self.published_mode = None
        self.issues = []
        self.manual_lock = None
        self.unloaded = False

    def initGui(self):
        self.unloaded = False
        self.auto = AutoRetry(self)
        self.action = QAction(QIcon(str(LOGO)), "MÚSES a VZFU", self.iface.mainWindow())
        self.action.triggered.connect(self.show)
        self.iface.addPluginToMenu("MÚSES a VZFU", self.action)

    def unload(self):
        self.unloaded = True
        self.auto.stop()
        self.iface.removePluginMenu("MÚSES a VZFU", self.action)
        if self.dock:
            self.iface.projectRead.disconnect(self.detect_site)
            self.iface.newProjectCreated.disconnect(self.detect_site)
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
        self.action.deleteLater()

    def show(self):
        if self.dock is not None:
            if not self.detect_site() and self.site and not self.process:
                self.controls()
                self.refresh()
            self.dock.show()
            self.dock.raise_()
            return
        self.dock = QDockWidget("MÚSES a VZFU", self.iface.mainWindow())
        widget = QWidget()
        layout = QVBoxLayout(widget)
        self.dock.setWidget(widget)

        def button(label, handler, row=layout):
            control = QPushButton(label)
            control.clicked.connect(handler)
            row.addWidget(control)
            return control

        header = QHBoxLayout()
        self.logo = QLabel()
        self.logo.setAccessibleName("VZFÚ a MÚSES")
        self.logo.setPixmap(self.action.icon().pixmap(76, 54))
        header.addWidget(self.logo)
        actions = QVBoxLayout()
        header.addLayout(actions, 1)
        layout.addLayout(header)
        self.choose = button("Nové územie…", self.new_site, actions)
        self.reopen = button("Otvoriť uložený výpočet…", self.select_site, actions)
        self.info = QLabel("Zadajte údaje o území a vyberte priečinok výsledkov.")
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        self.coverage = QLabel()
        self.coverage.setWordWrap(True)
        self.coverage.hide()
        layout.addWidget(self.coverage)
        self.complete_button = button("Dopočítať 10 máp VÚPOP", lambda: self.start(completion=True))
        self.complete_button.setToolTip("Overí dostupnosť VÚPOP a doplní chýbajúce mapy do projektu. "
                                       "Pôvodných 29 máp a hranice honov sa nezmenia.")
        self.complete_button.hide()
        self.auto_check = QCheckBox("Automaticky pokračovať po obnovení služby")
        self.auto_check.setToolTip("Kontrola každých 10 minút, kým je QGIS spustený. "
                                   "Pri úpravách sa doplnenie odloží. Uložený projekt sa môže znova otvoriť.")
        self.auto_check.toggled.connect(self.auto.toggle)
        layout.addWidget(self.auto_check)
        self.auto_status = QLabel()
        self.auto_status.setWordWrap(True)
        self.auto_status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.auto_status)
        self.auto.display()
        self.boundary = button("Vybrať obvod PPÚ pre nový výpočet…", self.select_boundary)
        self.job = QComboBox()
        self.job.addItems(list(JOBS))
        layout.addWidget(self.job)
        self.run_button = button("Spustiť výpočet", self.start)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.hide()
        layout.addWidget(self.status)
        self.job.currentTextChanged.connect(self.job_hint)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.project_button = button("Otvoriť projekt QGIS", self.open_project, row)
        self.sheets_button = button("Mapové listy…", self.open_sheet, row)
        self.folder_button = button("Zobraziť výsledky a záznamy", self.open_folder)
        layout.addWidget(QLabel("Na kontrolu · dvojklik zobrazí prvok"))
        self.listing = QListWidget()
        self.listing.itemDoubleClicked.connect(self.zoom)
        layout.addWidget(self.listing)
        self.review_button = button("Uložiť vybrané prvky na posúdenie…", self.accept)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(300)
        layout.addWidget(self.log)
        self.controls()
        self.iface.projectRead.connect(self.detect_site)
        self.iface.newProjectCreated.connect(self.detect_site)
        self.detect_site()
        self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)

    def detect_site(self):
        """Follow actual project changes, preserving a folder selected on the same canvas."""
        name = QgsProject.instance().fileName()
        if self.process is not None or self.auto.worker or name == self.observed_project:
            return False
        self.observed_project = name
        project = Path(name)
        if project.suffix.lower() != ".qgz":
            return False
        try:
            if project.name.lower() == "podklady.qgz" or (
                    project.parent.parent.name == "work" and project.stem == project.parent.name):
                if not (project.parent / "nastavenia").is_dir() and project.parent.parent.name != "work":
                    return False
                settings = saved_site(project.parent)
            elif project.stem.startswith("ku_"):
                settings = project.parent / "nastavenia" / (project.stem + ".yaml")
            else:
                return False
            if settings.is_file() and settings.resolve() != self.site:
                self.load_site(settings)
                return True
        except SITE_ERRORS as exc:
            self.feedback(str(exc))
        return False

    def controls(self):
        idle = self.process is None and not self.auto.worker
        ready = idle and self.site is not None
        self.choose.setEnabled(idle)
        self.auto_check.setEnabled(ready)
        self.reopen.setEnabled(idle)
        self.folder_button.setEnabled(self.site is not None)
        for control in (self.boundary, self.job, self.run_button, self.complete_button):
            control.setEnabled(ready)
        final = ready and (self.root / (self.site.stem + ".qgz")).is_file()
        self.project_button.setEnabled(final or (ready and (self.root / "podklady.qgz").is_file()))
        self.sheets_button.setEnabled(final)
        self.review_button.setEnabled(final)
        self.project_button.setToolTip("Otvoriť vypočítaný projekt alebo náhľad obvodu." if self.project_button.isEnabled() else
                                      "Náhľad bude dostupný po vytvorení obvodu.")
        self.sheets_button.setToolTip("Zobraziť mapové listy vo vypočítanom projekte." if final else
                                     "Mapové listy sú dostupné po vytvorení máp a projektu.")
        self.review_button.setToolTip("Vyberte prvky v otvorenom projekte." if final else
                                     "Najprv vytvorte a otvorte projekt s návrhovými vrstvami.")

    def job_hint(self):
        self.status.hide()
        if not self.site or self.process:
            return
        if not self.job.model().item(self.job.currentIndex()).isEnabled():
            self.feedback(COMPLETED_HINT)
            return
        try:
            missing = missing_input(self.job.currentText(), self.gpkg)
        except sqlite3.Error as exc:
            self.feedback(f"Nepodarilo sa overiť vrstvy – {exc}")
            return
        if missing:
            self.status.setText(self.missing_message(missing))
            self.status.show()

    def missing_message(self, missing):
        if missing.startswith("raw/"):
            return (f"Chýba podklad {missing}. Najprv vyberte „Načítať a overiť podklady“ "
                    "alebo spustite celý výpočet.")
        if missing == "obvod" or not self.gpkg.is_file():
            return (f"Chýba vrstva {missing}. Najprv vytvorte obvod cez „{BOUNDARY_JOB}“ "
                    "alebo spustite celý výpočet.")
        return (f"Chýba vrstva {missing}. Tento krok nadväzuje na spracované podklady. "
                "Vyberte „Celý výpočet“.")

    def feedback(self, message):
        self.status.setText(message)
        self.status.show()
        self.log.appendPlainText(message)

    def new_site(self):
        dialog = SiteDialog(self.dock)
        while dialog.exec():
            try:
                self.load_site(create_site(dialog.config, dialog.output_dir, dialog.boundary))
                if dialog.boundary:
                    self.job.setCurrentText(BOUNDARY_JOB)
                return
            except SITE_ERRORS as exc:
                dialog.error.setText(str(exc))
                dialog.error.show()

    def select_site(self):
        name = QFileDialog.getExistingDirectory(self.dock, "Priečinok uloženého výpočtu")
        if not name:
            return
        try:
            self.load_site(saved_site(name))
        except SITE_ERRORS as exc:
            self.feedback(str(exc))

    def load_site(self, path):
        path = Path(path).resolve()
        config, root = read_site(path)
        area = config["ku"]
        source = "zo zadania" if config.get("obvod_shp") else "odvodený z katastra a OSM"
        gpkg = (root / "data" / config.get("gpkg", path.stem + ".gpkg")).resolve()
        self.area_info = f"{area['nazov']} · {area['kod']}\nObvod – {source}\nVýsledky – {root.name}"
        self.area_code = str(area["kod"])
        self.info.setToolTip(str(root))
        self.site, self.root, self.gpkg = path, root, gpkg
        self.observed_project = QgsProject.instance().fileName()
        self.log.clear()
        self.log.appendPlainText(f"Výsledky – {root}")
        self.status.hide()
        self.job.setCurrentIndex(0)
        self.controls()
        self.refresh()
        self.auto.select()
        if not self.project_button.isEnabled() and not self.gpkg.is_file():
            self.status.setText("Obvod ešte nie je vytvorený. Začnite voľbou „Iba obvod a kontrola výmer“ "
                                "alebo spustite celý výpočet. Projekt sa sprístupní po vytvorení obvodu.")
            self.status.show()

    def select_boundary(self):
        if not self.site or self.process is not None:
            return
        name, _ = QFileDialog.getOpenFileName(self.dock, "Obvod PPÚ v EPSG:5514", "",
                                              "Obvod PPÚ (*.shp *.gpkg)")
        if not name:
            return
        try:
            if self.site.parent.name == "nastavenia":
                config, _ = read_site(self.site)
                site = create_site(config, self.root.parent, Path(name))
            else:
                site = boundary_site(self.site, Path(name))
            self.load_site(site)
            self.job.setCurrentText(BOUNDARY_JOB)
        except SITE_ERRORS as exc:
            self.feedback(str(exc))

    def show_boundary_source(self):
        text = self.area_info
        path = self.root / "data/hranica_zdroj.json"
        if path.is_file():
            try:
                record = json.loads(path.read_bytes())
                if record["kod"] == self.area_code:
                    text += f"\nHranica – {record['label']}"
            except (OSError, KeyError, TypeError, ValueError) as exc:
                self.log.appendPlainText(f"Nepodarilo sa overiť zdroj hranice – {exc}")
        self.info.setText(text)

    def update_jobs(self, mode):
        # run.py cannot safely resume a mixed, incrementally completed proposal.
        for index in range(self.job.count()):
            if self.job.itemText(index) in RESUME_JOBS:
                item = self.job.model().item(index)
                item.setEnabled(mode != "completed-vupop")
                item.setToolTip(COMPLETED_HINT if not item.isEnabled() else "")
        if mode == "completed-vupop" and self.job.currentText() in RESUME_JOBS:
            self.job.setCurrentText("Projekt a správa")

    def refresh(self):
        self.show_boundary_source()
        self.listing.clear()
        self.issues = []
        self.published_mode = None
        self.coverage.hide()
        self.coverage.setText(PARTIAL_INPUTS)
        self.complete_button.hide()
        mode = self.root / "data/source_mode.json"
        source_mode = None
        if mode.is_file():
            try:
                source_mode = json.loads(mode.read_text(encoding="utf-8"))["mode"]
                self.coverage.setVisible(source_mode == "without-vupop")
            except (OSError, ValueError, TypeError, KeyError) as exc:
                self.log.appendPlainText(f"Nepodarilo sa overiť zdroje údajov – {exc}")
        self.update_jobs(source_mode)
        report = self.root / "tabulky/project_qa.json"
        if not report.is_file():
            return
        try:
            data = json.loads(report.read_text(encoding="utf-8"))
            if (not isinstance(data, dict) or not isinstance(data.get("issues"), list)
                    or not isinstance(data.get("notes"), list)):
                raise TypeError("Neplatný formát súboru project_qa.json")
            published = data.get("mode")
            if not mode.is_file():
                source_mode = published
                self.update_jobs(source_mode)
            project = self.root / (self.site.stem + ".qgz")
            if published != source_mode:
                self.coverage.setText("Podklady sa zmenili. Uložený projekt nezodpovedá aktuálnym podkladom.")
                self.coverage.show()
                return
            items = [f"{item['code']} · {item['reason']}" for item in data["issues"]]
            notes = "\n".join(data["notes"])
            if published in ("without-vupop", "completed-vupop", "full"):
                if published_maps(project, data):
                    self.published_mode = published
                    if published == "without-vupop":
                        self.coverage.setText(PARTIAL_NOTICE)
                        self.coverage.show()
                        self.complete_button.show()
                    elif published == "completed-vupop":
                        self.coverage.setText(COMPLETED_NOTICE)
                        self.coverage.show()
                else:
                    self.coverage.setText("Projekt alebo mapové listy nie sú úplné. Skontrolujte priečinok výsledkov.")
                    self.coverage.show()
            for note in data.get("cadastral_sources", []):
                self.log.appendPlainText(note)
            self.log.appendPlainText(notes)
            self.issues = data["issues"]
            self.listing.addItems(items)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self.log.appendPlainText(f"Nepodarilo sa prečítať záznam kontroly – {exc}")

    def start(self, *, completion=False):
        if not self.site or self.process is not None or self.auto.worker:
            return
        if self.detect_site():
            self.feedback("Aktívne územie sa zmenilo. Skontrolujte výber a spustite výpočet znova.")
            return
        if completion:
            self.refresh()
            if self.published_mode != "without-vupop":
                self.feedback("Na doplnenie VÚPOP je potrebný projekt so všetkými pôvodnými mapami.")
                return
        elif not self.job.model().item(self.job.currentIndex()).isEnabled():
            self.feedback(COMPLETED_HINT)
            return
        project = QgsProject.instance()
        if any(layer.isEditable() for layer in project.mapLayers().values()):
            self.feedback("Najprv ukončite úpravy vrstiev.")
            return
        inside = project.fileName() and Path(project.fileName()).parent.resolve() == self.root
        if inside and not (completion and self.current()):
            self.feedback("Projekt tohto územia je otvorený. Uložte zmeny, vytvorte prázdny projekt "
                          "(Ctrl+N) a znova spustite výpočet.")
            return
        try:
            if not (RUNTIME / "run.py").is_file():
                self.feedback("Chýbajú skripty výpočtu. Nainštalujte kompletný ZIP doplnku.")
                return
            missing = None if completion else missing_input(self.job.currentText(), self.gpkg)
            if missing:
                self.feedback(self.missing_message(missing))
                return
            program = interpreter()
        except (ValueError, sqlite3.Error) as exc:
            self.feedback(str(exc))
            return
        try:
            self.manual_lock = self.auto.store.claim(self.site)
        except RETRY_ERRORS as exc:
            self.feedback(f"Nepodarilo sa zamknúť výpočet – {exc}")
            return
        if not self.manual_lock:
            self.feedback("Výpočet tohto územia už prebieha v inom okne QGIS.")
            return
        self.restore_project = None
        if inside:
            # QGIS asks about unsaved edits before releasing locks on the GeoPackage.
            previous = project.fileName()
            if not self.iface.newProject(True) or project.fileName() or project.mapLayers():
                self.manual_lock.release()
                self.manual_lock = None
                self.feedback("Doplnenie máp sa nespustilo. Najprv zatvorte pôvodný projekt.")
                return
            self.restore_project = previous
        self.completing = completion
        self.publishes = not completion and (self.job.currentText() == "Celý výpočet"
                                             or self.job.currentText() in RESUME_JOBS
                                             or self.job.currentText() == "Projekt a správa")
        process = QProcess(self.iface.mainWindow())
        self.token = run_id()
        env = process_environment()
        env.insert("MUSES_RUN_ID", self.token)
        process.setProcessEnvironment(env)
        process.setWorkingDirectory(str(RUNTIME))
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        process.readyReadStandardOutput.connect(self.output)
        process.finished.connect(self.finished)
        process.errorOccurred.connect(self.process_error)
        self.process = process
        self.controls()
        self.log.clear()
        self.failure = ""
        if not completion and self.job.currentText() in ("Celý výpočet", "Načítať a overiť podklady"):
            self.coverage.hide()
            self.coverage.setText(PARTIAL_INPUTS)
        job = self.complete_button.text() if completion else self.job.currentText()
        self.feedback(f"Prebieha výpočet – {job}")
        options = ["--complete-vupop"] if completion else JOBS[job]
        args = [str(RUNTIME / "run.py"), "--site", str(self.site), *options]
        process.start(program, args)

    def output(self):
        if self.process and not self.unloaded:
            text = bytes(self.process.readAllStandardOutput()).decode("utf-8", "replace")
            if text.strip():
                self.log.appendPlainText(text.rstrip())
            for line in text.splitlines():
                if line.startswith("[VÚPOP] "):
                    if not self.completing:
                        self.coverage.setText(PARTIAL_INPUTS)
                        self.coverage.show()
                elif line.startswith("[") and "] " in line:
                    self.status.setText(line.split("] ", 1)[1])
                if line.startswith("Chyba – "):
                    self.failure = line

    def process_error(self, error):
        if self.process:
            if not self.unloaded:
                self.log.appendPlainText(self.process.errorString())
            if error == QProcess.ProcessError.FailedToStart:
                self.finished(1)

    def finished(self, code, *args):
        if not self.process:
            return
        self.output()
        self.process.deleteLater()
        self.process = None
        completing, previous = self.completing, self.restore_project
        self.completing, self.restore_project = False, None
        try:
            if not self.unloaded:
                self.controls()
                self.refresh()
            partial = self.publishes and self.published_mode == "without-vupop"
            if self.unloaded and not code and self.publishes:
                state = read_report(self.root, self.token)
                partial = state["mode"] == "without-vupop" and bool(state.get("project_report"))
            self.auto.result(self.site, self.root, self.token, code, partial)
            self.auto.display()
        except RETRY_ERRORS as exc:
            self.auto.display(str(exc))
        finally:
            self.manual_lock.release()
            self.manual_lock = None
        if self.unloaded:
            return
        if code == 0:
            if completing:
                self.feedback("Hotovo. V projekte je všetkých 39 máp."
                              if self.published_mode in ("completed-vupop", "full")
                              else "Doplnenie skončilo. Úplnosť máp sa nepodarilo overiť.")
            elif self.job.currentText() == BOUNDARY_JOB:
                self.feedback("Obvod je pripravený. Skontrolujte projekt a tabuľku obvod_vymery.csv. "
                              "Na vytvorenie máp zvoľte „Celý výpočet“.")
            elif self.job.currentText() == "Načítať a overiť podklady":
                self.feedback("Podklady sú pripravené. Na vytvorenie máp zvoľte „Od prípravy údajov“.")
            elif not self.complete_button.isHidden():
                self.feedback("Hotovo bez VÚPOP. Projekt obsahuje 29 máp. "
                              "Zoznam 10 vynechaných máp a dôvody nájdete v sprava.md.")
            else:
                self.feedback("Výpočet bol úspešne dokončený.")
        elif completing and code == 42:
            self.feedback("VÚPOP stále neodpovedá. Pôvodných 29 máp zostalo bez zmeny. Skúste to neskôr."
                          if self.published_mode == "without-vupop" else "VÚPOP stále neodpovedá. Skúste to neskôr.")
        elif not completing and code == 43:
            self.feedback("Kataster ÚGKK (WFS) aj archív ZBGIS sú nedostupné. Skúste to neskôr. "
                          "Na výpočet samotného obvodu môžete použiť vlastný súbor SHP alebo GPKG.")
        elif code in SERVICES:
            self.feedback(f"{SERVICES[code]} – služba nie je dostupná. Výpočet sa prerušil.")
        else:
            message = self.failure or f"Výpočet sa nepodaril (kód {code}). Podrobnosti sú v priečinku log."
            if not completing and not self.sheets_button.isEnabled() and self.project_button.isEnabled():
                message += " Obvod je uložený. Otvorte ho cez „Otvoriť projekt QGIS“."
            self.feedback(message)
        if previous:
            project = QgsProject.instance()
            blank = not project.fileName() and not project.isDirty() and not project.mapLayers()
            if blank and not self.iface.addProject(previous):
                self.log.appendPlainText("Projekt otvorte tlačidlom „Otvoriť projekt QGIS“.")
        self.detect_site()

    def open_project(self):
        if not self.site or self.process:
            return
        file = self.root / (self.site.stem + ".qgz")
        if not file.exists():
            file = self.root / "podklady.qgz"
        if file.exists():
            self.iface.addProject(str(file))
        else:
            self.log.appendPlainText("Projekt zatiaľ nie je pripravený.")

    def open_folder(self):
        if self.site and self.root.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.root)))

    def open_sheet(self):
        if self.site and not self.current() and not self.process:
            self.open_project()
        if not self.current():
            self.feedback("Najprv otvorte projekt QGIS vybraného územia.")
            return
        layouts = QgsProject.instance().layoutManager().printLayouts()
        if not layouts:
            self.feedback("V projekte chýbajú mapové listy. Zvoľte „Projekt a správa“.")
            return
        by_name = {item.name(): item for item in layouts}
        name, ok = QInputDialog.getItem(self.dock, "Mapové listy", "Vyberte mapu", list(by_name), 0, False)
        if ok:
            self.iface.openLayoutDesigner(by_name[name])

    def current(self):
        if not self.site:
            return False
        return Path(QgsProject.instance().fileName()).resolve() == self.root / (self.site.stem + ".qgz")

    def zoom(self, item):
        if not self.current():
            self.log.appendPlainText("Otvorte projekt vybraného územia.")
            return
        issue = self.issues[self.listing.row(item)]
        for layer in QgsProject.instance().mapLayers().values():
            if layer.customProperty("muses/source") == issue["layer"]:
                node = QgsProject.instance().layerTreeRoot().findLayer(layer.id())
                node.setItemVisibilityChecked(True)
                self.iface.setActiveLayer(layer)
                layer.selectByIds([issue["fid"]])
                self.iface.mapCanvas().zoomToSelected(layer)
                return

    def accept(self):
        layer = self.iface.activeLayer()
        if not self.current() or not layer or layer.customProperty("muses/source") not in REVIEWABLE:
            self.log.appendPlainText("Vyberte návrhovú vrstvu otvoreného projektu.")
            return
        selected = layer.selectedFeatures()
        if not selected:
            self.log.appendPlainText("Vyberte aspoň jeden prvok.")
            return
        note, ok = QInputDialog.getText(self.dock, "Posúdené prvky", "Poznámka, zdroj alebo výsledok obhliadky")
        if not ok:
            return
        try:
            saved = record(self.root / "data/posudene.gpkg", layer, selected, note)
            key = layer.customProperty("muses/source")
            project = QgsProject.instance()
            existing = next((v for v in project.mapLayers().values()
                             if v.customProperty("muses/accepted") == key), None)
            if existing is None:
                saved.setCustomProperty("muses/accepted", key)
                saved.setName("Posúdené · " + layer.name())
                project.addMapLayer(saved)
            else:
                existing.reload()
                existing.triggerRepaint()
            self.log.appendPlainText(f"Uložené na samostatnú úpravu ({len(selected)}). Výpočet ostáva bez zmeny.")
        except (RuntimeError, ValueError, OSError) as exc:
            self.log.appendPlainText(str(exc))
