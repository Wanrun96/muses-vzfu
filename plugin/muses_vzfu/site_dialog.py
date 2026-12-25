# SPDX-License-Identifier: GPL-3.0-only
"""Collect a new cadastral area and its destination without writing any files."""
import os
import re
from pathlib import Path

from qgis.PyQt.QtCore import QDate, QLocale, QRegularExpression
from qgis.PyQt.QtGui import QRegularExpressionValidator
from qgis.PyQt.QtWidgets import (
    QApplication,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


class SiteDialog(QDialog):
    """Expose the validated config, output_dir and optional boundary on acceptance."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Nové územie · MÚSES a VZFU")
        self.config = {}
        self.output_dir = None
        self.boundary = None
        self.fields = {}
        self.labels = {}

        layout = QVBoxLayout(self)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        sections = QVBoxLayout(content)
        sections.setContentsMargins(0, 0, 0, 0)
        self.scroll.setWidget(content)
        layout.addWidget(self.scroll)

        def section(title):
            group = QGroupBox(title)
            sections.addWidget(group)
            return QFormLayout(group)

        def field(form, key, label, hint="", browse=None):
            edit = QLineEdit()
            edit.setObjectName(key)
            edit.setPlaceholderText(hint)
            self.fields[key] = edit
            self.labels[key] = label
            if browse is None:
                form.addRow(label, edit)
            else:
                edit.setClearButtonEnabled(True)
                button = QPushButton("Vybrať…")
                button.setAutoDefault(False)
                button.clicked.connect(browse)
                row = QHBoxLayout()
                row.addWidget(edit)
                row.addWidget(button)
                form.addRow(label, row)
            return edit

        def note(form, text):
            label = QLabel(text)
            label.setWordWrap(True)
            form.addRow(label)

        area = section("Katastrálne územie")
        field(area, "nazov", "Názov k. ú.", "napr. Krasňany")
        code = field(area, "kod", "Kód k. ú.", "6 číslic, napr. 828459")
        code.setValidator(QRegularExpressionValidator(QRegularExpression("[0-9]{6}"), code))
        field(area, "obec", "Obec")
        field(area, "okres", "Okres")
        field(area, "kraj", "Kraj")

        details = section("Údaje na mapách a v dokumentácii")
        field(details, "autor", "Autor")
        today = QDate.currentDate()
        self.datum = QDateEdit(QDate(today.year(), today.month(), 1))
        self.datum.setDisplayFormat("MM/yyyy")
        details.addRow("Dátum", self.datum)
        field(details, "datum_text", "Dátum slovom")
        year = field(details, "rok", "Rok")
        year.setValidator(QRegularExpressionValidator(QRegularExpression("[0-9]{4}"), year))
        self.datum.dateChanged.connect(self._update_date)
        self._update_date(self.datum.date())

        files = section("Obvod a výsledky")
        field(files, "boundary", "Obvod PPÚ", "Voliteľný súbor SHP alebo GPKG", self._choose_boundary)
        note(files, "Vyberte jednu líniovú alebo polygónovú vrstvu v EPSG:5514. "
             "Bez súboru sa obvod odhadne z katastra a údajov OpenStreetMap.")
        field(files, "output_dir", "Priečinok výsledkov", "Vyberte cieľový priečinok", self._choose_directory)
        note(files, "V zvolenom priečinku vznikne nový podpriečinok podľa kódu k. ú. "
             "Existujúce výsledky zostanú zachované.")
        sections.addStretch()

        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        buttons = QDialogButtonBox.StandardButton
        self.buttons = QDialogButtonBox(buttons.Ok | buttons.Cancel)
        self.buttons.button(buttons.Ok).setText("Vytvoriť územie")
        self.buttons.button(buttons.Cancel).setText("Zrušiť")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        screen = parent.screen() if parent else QApplication.primaryScreen()
        available = screen.availableGeometry()
        self.resize(min(620, int(available.width() * 0.9)),
                    min(content.sizeHint().height() + self.buttons.sizeHint().height() + 52,
                        int(available.height() * 0.9)))
        self.fields["nazov"].setFocus()

    def _update_date(self, date):
        month = QLocale("sk_SK").standaloneMonthName(date.month())
        self.fields["datum_text"].setText(f"{month} {date.year()}")
        self.fields["rok"].setText(str(date.year()))

    def _choose_directory(self):
        edit = self.fields["output_dir"]
        path = QFileDialog.getExistingDirectory(self, "Priečinok výsledkov", edit.text().strip())
        if path:
            edit.setText(str(Path(path)))

    def _choose_boundary(self):
        edit = self.fields["boundary"]
        path, _ = QFileDialog.getOpenFileName(self, "Obvod PPÚ v EPSG:5514", edit.text().strip(),
                                              "Obvod PPÚ (*.shp *.gpkg *.SHP *.GPKG)")
        if path:
            edit.setText(str(Path(path)))

    def _invalid(self, key, message):
        self.error.setText(message)
        self.error.show()
        edit = self.fields[key]
        edit.setFocus()
        edit.selectAll()
        self.scroll.ensureWidgetVisible(edit)

    def accept(self):
        values = {key: edit.text().strip() for key, edit in self.fields.items()}
        for key, text in values.items():
            if key != "boundary" and not text:
                return self._invalid(key, f"Vyplňte pole „{self.labels[key]}“.")
        if not re.fullmatch("[0-9]{6}", values["kod"]):
            return self._invalid("kod", "Kód katastrálneho územia musí mať šesť číslic.")
        if not re.fullmatch("[0-9]{4}", values["rok"]) or values["rok"] == "0000":
            return self._invalid("rok", "Zadajte platný štvormiestny rok.")
        output = Path(values["output_dir"])
        if not output.is_absolute() or not output.is_dir() or not os.access(output, os.W_OK):
            return self._invalid("output_dir", "Vyberte existujúci priečinok s právom zápisu.")
        boundary = Path(values["boundary"]) if values["boundary"] else None
        if boundary and (not boundary.is_absolute() or boundary.suffix.lower() not in (".shp", ".gpkg")
                         or not boundary.is_file()):
            return self._invalid("boundary", "Vyberte existujúci súbor SHP alebo GPKG s obvodom PPÚ.")
        self.config = {
            "ku": {key: values[key] for key in ("nazov", "kod", "obec", "okres", "kraj")},
            "autor": values["autor"],
            "datum": self.datum.date().toString("MM/yyyy"),
            "datum_text": values["datum_text"],
            "rok": values["rok"],
        }
        self.output_dir = output
        self.boundary = boundary
        super().accept()
