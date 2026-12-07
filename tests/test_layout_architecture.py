"""Architecture rules of ``layout_engine``, checked without PyQGIS.

* pure modules must import without loading ``qgis``;
* module-level imports inside the package must not form cycles;
* the package must not use wildcard imports.
"""

import ast
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
PACKAGE = SCRIPTS / "layout_engine"

PURE_MODULES = (
    "layout_engine",
    "layout_engine.candidates",
    "layout_engine.config",
    "layout_engine.context",
    "layout_engine.engine",
    "layout_engine.exceptions",
    "layout_engine.export.manager",
    "layout_engine.export.paths",
    "layout_engine.export.verify",
    "layout_engine.geometry.extent",
    "layout_engine.geometry.occupancy",
    "layout_engine.geometry.orientation",
    "layout_engine.geometry.placement",
    "layout_engine.geometry.scale",
    "layout_engine.models",
    "layout_engine.rendering.resources",
    "layout_engine.rendering.study_area",
    "layout_engine.report",
    "layout_engine.scoring",
    "layout_engine.sheet",
    "layout_engine.templates",
    "layout_engine.text",
    "layout_engine.text_fit",
    "layout_engine.validation",
)


def module_name(path):
    parts = path.relative_to(SCRIPTS).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def package_imports(path):
    """Package modules imported at module level (deferred imports are ignored)."""
    name = module_name(path)
    package = name if path.name == "__init__.py" else name.rpartition(".")[0]
    tree = ast.parse(path.read_text(encoding="utf-8"))
    result = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")
                base = base[: len(base) - node.level + 1]
                target = ".".join(base + ([node.module] if node.module else []))
            else:
                target = node.module or ""
            if target.startswith("layout_engine"):
                result.add(target)
                result.update("%s.%s" % (target, alias.name) for alias in node.names)
        elif isinstance(node, ast.Import):
            result.update(
                alias.name
                for alias in node.names
                if alias.name.startswith("layout_engine")
            )
    return result


class ArchitectureTests(unittest.TestCase):
    def test_pure_modules_do_not_load_qgis(self):
        code = (
            "import sys; sys.path.insert(0, %r)\n"
            "import importlib\n"
            "for name in %r: importlib.import_module(name)\n"
            "loaded = sorted(m for m in sys.modules if m.split('.')[0] == 'qgis')\n"
            "print(','.join(loaded))\n"
        ) % (str(SCRIPTS), PURE_MODULES)
        result = subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, check=True
        )
        self.assertEqual(result.stdout.strip(), "")

    def test_package_has_no_import_cycles(self):
        modules = {module_name(path): path for path in PACKAGE.rglob("*.py")}

        def with_ancestors(dep):
            # Importing a.b.c first executes a/__init__ and a/b/__init__.
            parts = dep.split(".")
            return {".".join(parts[:index]) for index in range(1, len(parts) + 1)}

        graph = {}
        for name, path in modules.items():
            deps = set()
            for dep in package_imports(path):
                deps |= with_ancestors(dep)
            # Ancestors of the importing module are already initialising.
            graph[name] = {
                dep
                for dep in deps
                if dep in modules and dep != name and not name.startswith(dep + ".")
            }
        visiting, done = set(), set()

        def visit(node, trail):
            if node in done:
                return
            self.assertNotIn(node, visiting, "import cycle: %s" % " -> ".join(trail))
            visiting.add(node)
            for dep in sorted(graph[node]):
                visit(dep, trail + [dep])
            visiting.discard(node)
            done.add(node)

        for name in sorted(graph):
            visit(name, [name])

    def test_package_uses_no_wildcard_imports(self):
        for path in PACKAGE.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    names = [alias.name for alias in node.names]
                    self.assertNotIn("*", names, str(path))


if __name__ == "__main__":
    unittest.main()
