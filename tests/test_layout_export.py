"""QGIS-independent tests of output paths, file verification and the export protocol."""

import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from layout_engine.exceptions import LayoutExportError  # noqa: E402
from layout_engine.export.manager import ExportManager  # noqa: E402
from layout_engine.export.paths import resolve_output_paths  # noqa: E402
from layout_engine.export.verify import (  # noqa: E402
    PNG_SIGNATURE,
    expected_pixels,
    read_png_size,
    verify_pdf,
    verify_png_size,
)

A3 = (420.0, 297.0)


def png_bytes(width, height):
    return (
        PNG_SIGNATURE
        + struct.pack(">I", 13)
        + b"IHDR"
        + struct.pack(">II", width, height)
        + b"\x08\x06\x00\x00\x00"
    )


def pdf_writer(content=b"%PDF-1.7\n", succeeded=True):
    def write(layout, path, dpi):
        path.write_bytes(content)
        return succeeded, "status-%s" % succeeded

    return write


def png_writer(size=None, succeeded=True):
    def write(layout, path, dpi):
        width, height = size or expected_pixels(A3, dpi)
        path.write_bytes(png_bytes(width, height))
        return succeeded, "status-%s" % succeeded

    return write


class PathTests(unittest.TestCase):
    def test_paths_follow_existing_directory_structure(self):
        paths = resolve_output_paths("/out", "VZFU/A_UM_1_sirsie_vztahy")
        self.assertEqual(paths.pdf, Path("/out/VZFU/A_UM_1_sirsie_vztahy.pdf"))
        self.assertEqual(
            paths.png, Path("/out/nahlad/VZFU/A_UM_1_sirsie_vztahy.png")
        )
        self.assertEqual(
            paths.report, Path("/out/VZFU/A_UM_1_sirsie_vztahy.layout.json")
        )
        self.assertEqual(paths.temporary_pdf.name, "A_UM_1_sirsie_vztahy.tmp.pdf")

    def test_names_escaping_the_output_directory_are_rejected(self):
        for name in ("../x", "/abs/x", "a/../../x"):
            with self.subTest(name=name), self.assertRaises(LayoutExportError):
                resolve_output_paths("/out", name)


class VerificationTests(unittest.TestCase):
    def test_pdf_signature_is_required(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "a.pdf"
            path.write_bytes(b"%PDF-1.4")
            verify_pdf(path, path)
            path.write_bytes(b"<html>")
            with self.assertRaises(LayoutExportError):
                verify_pdf(path, path)
            path.write_bytes(b"")
            with self.assertRaises(LayoutExportError):
                verify_pdf(path, path)

    def test_png_size_is_read_from_header(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "a.png"
            path.write_bytes(png_bytes(1819, 1286))
            self.assertEqual(read_png_size(path, path), (1819, 1286))
            path.write_bytes(b"GIF89a" + b"\0" * 30)
            with self.assertRaises(LayoutExportError):
                read_png_size(path, path)

    def test_png_dimensions_tolerate_two_percent(self):
        width, height = expected_pixels(A3, 110)
        self.assertEqual((width, height), (1819, 1286))
        verify_png_size((width + 30, height), A3, 110)
        with self.assertRaises(LayoutExportError):
            verify_png_size((height, width), A3, 110)


class ExportManagerTests(unittest.TestCase):
    def run_export(self, manager, directory):
        paths = resolve_output_paths(directory, "VZFU/sheet")
        return paths, manager.export(object(), paths, A3, 300, 110)

    def test_successful_export_publishes_both_files(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = ExportManager(pdf_writer(), png_writer())
            paths, result = self.run_export(manager, directory)
            self.assertTrue(paths.pdf.is_file() and paths.png.is_file())
            self.assertFalse(paths.temporary_pdf.exists())
            self.assertEqual(result.png_size_px, (1819, 1286))
            self.assertEqual((result.pdf_status, result.png_status), ("success",) * 2)

    def assert_failed_export_keeps_previous_outputs(self, manager, message):
        with tempfile.TemporaryDirectory() as directory:
            paths = resolve_output_paths(directory, "VZFU/sheet")
            paths.pdf.parent.mkdir(parents=True)
            paths.pdf.write_bytes(b"previous")
            with self.assertRaisesRegex(LayoutExportError, message):
                manager.export(object(), paths, A3, 300, 110)
            self.assertEqual(paths.pdf.read_bytes(), b"previous")
            self.assertFalse(paths.png.exists())
            self.assertFalse(paths.temporary_pdf.exists())
            self.assertFalse(paths.temporary_png.exists())

    def test_failed_status_cleans_temporary_files(self):
        self.assert_failed_export_keeps_previous_outputs(
            ExportManager(pdf_writer(), png_writer(succeeded=False)),
            "PNG export failed",
        )
        self.assert_failed_export_keeps_previous_outputs(
            ExportManager(pdf_writer(succeeded=False), png_writer()),
            "PDF export failed",
        )

    def test_invalid_files_are_rejected(self):
        self.assert_failed_export_keeps_previous_outputs(
            ExportManager(pdf_writer(b"not a pdf"), png_writer()),
            "PDF export produced an invalid file",
        )
        self.assert_failed_export_keeps_previous_outputs(
            ExportManager(pdf_writer(), png_writer(size=(100, 100))),
            "PNG dimensions do not match",
        )


if __name__ == "__main__":
    unittest.main()
