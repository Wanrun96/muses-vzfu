# SPDX-License-Identifier: GPL-3.0-only
"""Build a QGIS-installable plugin archive from the shared review code and dock."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]


def build(target):
    source = ROOT / "plugin/muses_vzfu"
    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(target.with_suffix(".tmp"), "w", ZIP_DEFLATED) as archive:
        for path in (source / "__init__.py", source / "metadata.txt", source / "panel.py",
                     ROOT / "scripts/review_store.py", ROOT / "LICENSE"):
            archive.write(path, "muses_vzfu/" + path.name)
    target.with_suffix(".tmp").replace(target)
    return target


if __name__ == "__main__":
    print(build(ROOT / "work/muses_vzfu.zip"))
