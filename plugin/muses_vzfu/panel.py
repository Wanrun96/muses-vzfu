# SPDX-License-Identifier: GPL-3.0-only
"""QGIS dock for the same site YAMLs and processing stages as the CLI."""
import json
import os
from pathlib import Path
import shutil

import yaml
from qgis.core import Qgis, QgsApplication, QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import QProcess, QProcessEnvironment, Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QComboBox, QDockWidget, QFileDialog, QInputDialog, QLabel, QListWidget,
    QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)
try:
    from qgis.PyQt.QtGui import QAction
except ImportError:
    from qgis.PyQt.QtWidgets import QAction

from .review_store import REVIEWABLE, record


JOBS = {
    "Celý výpočet": [],
    "Iba obvod a kontrola výmer": ["--steps", "obvod_ku", "obvod"],
    "Načítať a overiť podklady": ["--steps", "stiahnut", "priprava"],
    "Od prípravy údajov": ["--from", "priprava"],
    "Od návrhu MÚSES": ["--from", "muses"],
    "Od návrhu VZFU": ["--from", "vzfu"],
    "Mapy, projekt a správa": ["--steps", "mapy", "projekt"],
    "Projekt a správa": ["--steps", "projekt"],
}


def boundary_site(template, boundary):
    """Create a new, private site configuration without reusing another boundary's grids."""
    from osgeo import ogr

    template = template.resolve()
    boundary = boundary.resolve(strict=True)
    if boundary.suffix.lower() not in (".shp", ".gpkg"):
        raise ValueError("Vyberte SHP alebo GeoPackage.")
    source = ogr.Open(str(boundary))
    if source is None or source.GetLayerCount() != 1:
        raise ValueError("Súbor musí obsahovať práve jednu vrstvu obvodu.")
    source = None
    layer = QgsVectorLayer(str(boundary), "Obvod PPÚ", "ogr")
    if (not layer.isValid() or layer.featureCount() <= 0
            or layer.geometryType() not in (Qgis.GeometryType.Polygon, Qgis.GeometryType.Line)
            or layer.crs().authid() != "EPSG:5514"):
        raise ValueError("Vyžaduje sa neprázdna polygónová alebo líniová vrstva v EPSG:5514.")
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


class Plugin:
    def __init__(self, iface):
        self.iface = iface
        self.dock = None
        self.site = None
        self.process = None
        self.issues = []

    def initGui(self):
        self.action = QAction("MÚSES a VZFU", self.iface.mainWindow())
        self.action.triggered.connect(self.show)
        self.iface.addPluginToMenu("MÚSES a VZFU", self.action)

    def unload(self):
        self.iface.removePluginMenu("MÚSES a VZFU", self.action)
        if self.dock:
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
        self.action.deleteLater()

    def show(self):
        if self.dock is not None:
            self.dock.show()
            self.dock.raise_()
            return
        self.dock = QDockWidget("MÚSES a VZFU", self.iface.mainWindow())
        widget = QWidget()
        layout = QVBoxLayout(widget)
        self.dock.setWidget(widget)

        def button(label, handler):
            control = QPushButton(label)
            control.clicked.connect(handler)
            layout.addWidget(control)
            return control

        self.choose = button("Vybrať konfiguráciu územia…", self.select_site)
        self.info = QLabel("Vyberte súbor YAML z priečinka sites.")
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        self.boundary = button("Vybrať obvod PPÚ pre nový výpočet…", self.select_boundary)
        self.boundary.setEnabled(False)
        self.job = QComboBox()
        self.job.addItems(list(JOBS))
        layout.addWidget(self.job)
        self.run_button = button("Spustiť výpočet", self.start)
        self.run_button.setEnabled(False)
        button("Otvoriť projekt QGIS", self.open_project)
        button("Zobraziť výsledky a záznamy", self.open_folder)
        layout.addWidget(QLabel("Na kontrolu · dvojklik zobrazí prvok"))
        self.listing = QListWidget()
        self.listing.itemDoubleClicked.connect(self.zoom)
        layout.addWidget(self.listing)
        self.review_button = button("Uložiť vybrané prvky na posúdenie…", self.accept)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(300)
        layout.addWidget(self.log)
        self.iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)

    def select_site(self):
        name, _ = QFileDialog.getOpenFileName(self.dock, "Konfigurácia muses-vzfu", "", "YAML (*.yaml)")
        if not name:
            return
        try:
            self.load_site(Path(name))
        except (ValueError, KeyError, TypeError, OSError, yaml.YAMLError) as exc:
            self.log.appendPlainText(str(exc))

    def load_site(self, path):
        repo = path.resolve().parents[1]
        if path.parent.name != "sites" or not (repo / "run.py").is_file():
            raise ValueError("Vyberte konfiguráciu sites/*.yaml z lokálneho projektu muses-vzfu.")
        config = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
        area = config["ku"]
        root = (path.parent / config.get("pracovny_priecinok", "../work/" + path.stem)).resolve()
        source = config.get("obvod_shp") or "odvodený z katastra a OSM"
        self.info.setText(f"{area['nazov']} · {area['kod']}\nObvod – {source}")
        self.site, self.repo, self.root = path, repo, root
        self.run_button.setEnabled(True)
        self.boundary.setEnabled(True)
        self.refresh()

    def select_boundary(self):
        if not self.site or self.process is not None:
            return
        name, _ = QFileDialog.getOpenFileName(self.dock, "Obvod PPÚ v EPSG:5514", "",
                                              "Obvod PPÚ (*.shp *.gpkg)")
        if not name:
            return
        try:
            self.load_site(boundary_site(self.site, Path(name)))
            self.job.setCurrentText("Iba obvod a kontrola výmer")
            self.log.appendPlainText(f"Nová konfigurácia {self.site}\nVýstupy {self.root}")
        except (OSError, RuntimeError, ValueError, TypeError, KeyError, yaml.YAMLError) as exc:
            self.log.appendPlainText(str(exc))

    def refresh(self):
        self.listing.clear()
        self.issues = []
        report = self.root / "tabulky/project_qa.json"
        if report.is_file():
            data = json.loads(report.read_text(encoding="utf-8"))
            self.issues = data["issues"]
            for item in self.issues:
                self.listing.addItem(f"{item['code']} · {item['reason']}")
            self.log.appendPlainText("\n".join(data["notes"]))
        else:
            self.log.appendPlainText("Záznam kontroly ešte nie je vytvorený.")

    def start(self):
        if not self.site or self.process is not None:
            return
        project = QgsProject.instance()
        if any(layer.isEditable() for layer in project.mapLayers().values()):
            self.log.appendPlainText("Najprv ukončite úpravy vrstiev.")
            return
        if project.fileName() and Path(project.fileName()).parent.resolve() == self.root:
            self.log.appendPlainText("Pred prepočtom zatvorte projekt daného územia, aby sa uvoľnil GeoPackage.")
            return
        try:
            program = interpreter()
        except ValueError as exc:
            self.log.appendPlainText(str(exc))
            return
        process = QProcess(self.iface.mainWindow())
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUTF8", "1")
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("QT_QPA_PLATFORM", "offscreen")
        if os.name == "nt":
            env.insert("QGIS_ROOT", str(Path(program).parents[1]))
        process.setProcessEnvironment(env)
        process.setWorkingDirectory(str(self.repo))
        process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        process.readyReadStandardOutput.connect(self.output)
        process.finished.connect(self.finished)
        process.errorOccurred.connect(self.process_error)
        self.process = process
        self.choose.setEnabled(False)
        self.boundary.setEnabled(False)
        self.job.setEnabled(False)
        self.run_button.setEnabled(False)
        self.review_button.setEnabled(False)
        self.log.clear()
        args = ["run.py", "--site", str(self.site), *JOBS[self.job.currentText()]]
        process.start(program, args)

    def output(self):
        if self.process:
            text = bytes(self.process.readAllStandardOutput()).decode("utf-8", "replace")
            self.log.appendPlainText(text.rstrip())

    def process_error(self, error):
        if self.process:
            self.log.appendPlainText(self.process.errorString())
            if error == QProcess.ProcessError.FailedToStart:
                self.finished(1)

    def finished(self, code, *args):
        if not self.process:
            return
        self.output()
        self.process.deleteLater()
        self.process = None
        self.choose.setEnabled(True)
        self.boundary.setEnabled(True)
        self.job.setEnabled(True)
        self.run_button.setEnabled(True)
        self.review_button.setEnabled(True)
        if code == 0:
            self.refresh()
        else:
            self.log.appendPlainText(f"Výpočet sa nepodaril (kód {code}). Podrobnosti sú v priečinku log.")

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
