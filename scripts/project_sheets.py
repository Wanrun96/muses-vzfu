# SPDX-License-Identifier: GPL-3.0-only
"""Portable A3 layouts for reviewing exported maps in the QGIS layout manager."""
import json
import shutil
from collections.abc import Iterable
from pathlib import Path

from qgis.core import (
    QgsLayoutItemPicture,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsPrintLayout,
    QgsProject,
)
from qgis.PyQt.QtGui import QImageReader
from run_checks import output_paths


def _layout_name(sheet: str, report: Path) -> str:
    series = "VZFU" if sheet.startswith("VZFU/") else "MÚSES"
    info = json.loads(report.read_text(encoding="utf-8-sig")) if report.is_file() else {}
    if info.get("map_code") and info.get("map_title"):
        return f"{series} · {info['map_code']} · {info['map_title']}"
    # Older exports used only the sheet's filename as a descriptive identifier.
    return f"{series} · {Path(sheet).name.replace('_', ' ')}"


def add_sheet_layouts(project: QgsProject, root: Path, sheets: Iterable[str]) -> dict[str, str]:
    """Keep the print PDFs on disk and attach the previews to the QGZ itself."""
    links = {}
    for sheet in sheets:
        pdf, png, report = output_paths(root / "mapy", sheet)
        if not pdf.is_file():
            raise FileNotFoundError(pdf)
        size = QImageReader(str(png)).size()
        if size.isEmpty():
            raise ValueError(f"Cannot read map preview: {png}")
        page = QgsLayoutSize(420, 297) if size.width() > size.height() else QgsLayoutSize(297, 420)
        layout = QgsPrintLayout(project)
        layout.initializeDefaults()
        name = _layout_name(sheet, report)
        layout.setName(name)
        layout.pageCollection().page(0).setPageSize(page)
        image = QgsLayoutItemPicture(layout)
        image.setId(pdf.relative_to(root).as_posix())
        attached = project.createAttachedFile(png.name)
        if not attached:
            raise RuntimeError(f"Cannot attach map preview: {png}")
        shutil.copyfile(png, attached)
        image.setPicturePath(attached)
        layout.addLayoutItem(image)
        image.attemptResize(page)
        image.attemptMove(QgsLayoutPoint(0, 0))
        if image.isMissingImage() or not project.layoutManager().addLayout(layout):
            raise RuntimeError(f"Cannot add layout: {name}")
        links[name] = Path(attached).name
    return links


def verify_sheet_layouts(project: QgsProject, links: dict[str, str]) -> None:
    """Verify each layout uses the expected embedded attachment after reopening."""
    attachments = {Path(path).name: Path(path) for path in project.attachedFiles()}
    layouts = project.layoutManager()
    for name, filename in links.items():
        layout = layouts.layoutByName(name)
        images = [item for item in layout.items() if isinstance(item, QgsLayoutItemPicture)] if layout else []
        if (len(images) != 1 or images[0].isMissingImage()
                or Path(images[0].picturePath()) != attachments.get(filename)):
            raise RuntimeError(f"Cannot reopen layout: {name}")
