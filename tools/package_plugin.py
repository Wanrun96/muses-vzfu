# SPDX-License-Identifier: GPL-3.0-only
"""Build a standalone QGIS plugin with a private copy of the processing scripts."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def package_files() -> dict[str, Path]:
    """Bundle application code, icon, map catalog, locator data and license."""
    source = ROOT / "plugin/muses_vzfu"
    scripts = ROOT / "scripts"
    files = {
        "LICENSE": ROOT / "LICENSE",
        "logo.svg": source / "logo.svg",
        "metadata.txt": source / "metadata.txt",
        "review_store.py": scripts / "review_store.py",
        "runtime/run.py": ROOT / "run.py",
        "runtime/scripts/map_catalog.txt": scripts / "map_catalog.txt",
        "runtime/scripts/slovakia_overview.geojson": scripts / "slovakia_overview.geojson",
    }
    for path in source.rglob("*.py"):
        files[path.relative_to(source).as_posix()] = path
    for path in scripts.rglob("*.py"):
        if path.name in {"experimental_rust_migration_failed.py", "publish_partial.py"}:
            continue  # Unrelated experiment and the local terrain campaign exporter.
        files["runtime/" + path.relative_to(ROOT).as_posix()] = path
    return files


def build(target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    with ZipFile(temporary, "w") as archive:
        for name, path in sorted(package_files().items()):
            # Fixed ZIP metadata keeps the same build independent of source mtimes.
            entry = ZipInfo("muses_vzfu/" + name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, path.read_bytes(), compress_type=ZIP_DEFLATED)
    temporary.replace(target)
    return target


if __name__ == "__main__":
    print(build(ROOT / "work/muses_vzfu.zip"))
