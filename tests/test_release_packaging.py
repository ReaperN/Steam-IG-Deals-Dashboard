"""Tests for Windows release packaging."""

import hashlib
import importlib.metadata
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from scripts import package_release


class ReleasePackagingTests(unittest.TestCase):
    @staticmethod
    def write_analysis(
        root: Path, source: Path, extra_fields: tuple[object, ...] = ()
    ) -> Path:
        analysis = root / "Analysis-00.toc"
        toc: list[object] = [None] * 20
        toc[13:20] = [[("example", str(source), "PYMODULE")], [], [], [], [], [], []]
        toc.extend(extra_fields)
        analysis.write_text(repr(tuple(toc)), encoding="utf-8")
        return analysis

    def test_packages_licenses_and_matching_checksum(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executable = root / "app.exe"
            executable.write_bytes(b"executable")
            (root / "LICENSE").write_text("project license", encoding="utf-8")
            python_root = root / "python"
            python_root.mkdir()
            (python_root / "LICENSE.txt").write_text("python license", encoding="utf-8")
            tk_dir = python_root / "tcl" / f"tk{package_release.tkinter.TkVersion}"
            tk_dir.mkdir(parents=True)
            (tk_dir / "license.terms").write_text("tk license", encoding="utf-8")
            metadata = root / "example-1.0.dist-info"
            (metadata / "licenses").mkdir(parents=True)
            (metadata / "METADATA").write_text(
                "Name: example\nVersion: 1.0\n", encoding="utf-8"
            )
            (metadata / "licenses" / "LICENSE").write_text(
                "dependency license", encoding="utf-8"
            )
            module = root / "example.py"
            module.write_text("", encoding="utf-8")
            vendored_license = root / "example" / "vendor" / "LICENSE"
            vendored_license.parent.mkdir(parents=True)
            vendored_license.write_text("vendored license", encoding="utf-8")
            (metadata / "RECORD").write_text(
                "example.py,,\nexample-1.0.dist-info/licenses/LICENSE,,\n"
                "example/vendor/LICENSE,,\n",
                encoding="utf-8",
            )
            distribution = importlib.metadata.PathDistribution(metadata)
            unused_metadata = root / "build_tool-1.0.dist-info"
            unused_metadata.mkdir()
            (unused_metadata / "METADATA").write_text(
                "Name: build-tool\nVersion: 1.0\n", encoding="utf-8"
            )
            (unused_metadata / "RECORD").write_text("", encoding="utf-8")
            unused = importlib.metadata.PathDistribution(unused_metadata)
            analysis = self.write_analysis(root, module, extra_fields=("new field",))
            output = root / "output"
            with (
                patch.object(package_release, "PROJECT_ROOT", root),
                patch.object(package_release.sys, "base_prefix", str(python_root)),
                patch.object(package_release.tkinter, "Tcl") as tcl,
                patch.object(
                    package_release, "_download", side_effect=[b"python", b"tcl"]
                ),
                patch.object(
                    package_release.importlib.metadata,
                    "distributions",
                    return_value=[distribution, unused],
                ),
                patch.object(
                    package_release.sysconfig, "get_path", return_value=str(root)
                ),
            ):
                tcl.return_value.eval.return_value = "8.6.15"
                package_release.package_release(executable, output, analysis)

            asset = output / package_release.ASSET_NAME
            checksum = (output / "SHA256SUMS.txt").read_text(encoding="ascii")
            self.assertEqual(
                checksum,
                f"{hashlib.sha256(asset.read_bytes()).hexdigest()}  {asset.name}\n",
            )
            with ZipFile(asset) as archive:
                self.assertEqual(archive.testzip(), None)
                self.assertEqual(archive.read("SteamDealDashboard.exe"), b"executable")
                self.assertEqual(archive.read("LICENSE"), b"project license")
                self.assertEqual(
                    archive.read(
                        "Third-Party-Licenses/example-1.0/"
                        "example-1.0.dist-info/licenses/LICENSE"
                    ),
                    b"dependency license",
                )
                self.assertEqual(
                    archive.read("Third-Party-Licenses/Tcl/license.terms"), b"tcl"
                )
                self.assertEqual(
                    archive.read("Third-Party-Licenses/Tk/license.terms"), b"tk license"
                )
                self.assertEqual(
                    archive.read(
                        "Third-Party-Licenses/example-1.0/example/vendor/LICENSE"
                    ),
                    b"vendored license",
                )
                self.assertFalse(
                    any("build-tool" in name for name in archive.namelist())
                )

    def test_refuses_to_replace_existing_assets(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            asset = output / package_release.ASSET_NAME
            asset.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):
                package_release.package_release(
                    output / "app.exe", output, output / "analysis"
                )
            self.assertEqual(asset.read_bytes(), b"existing")

    def test_missing_license_fails_without_final_assets(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executable = root / "app.exe"
            executable.write_bytes(b"executable")
            (root / "LICENSE").write_text("project", encoding="utf-8")
            python_root = root / "python"
            python_root.mkdir()
            (python_root / "LICENSE.txt").write_text("python", encoding="utf-8")
            tk_dir = python_root / "tcl" / f"tk{package_release.tkinter.TkVersion}"
            tk_dir.mkdir(parents=True)
            (tk_dir / "license.terms").write_text("tk", encoding="utf-8")
            metadata = root / "example-1.0.dist-info"
            metadata.mkdir()
            (metadata / "METADATA").write_text(
                "Name: example\nVersion: 1.0\n", encoding="utf-8"
            )
            module = root / "example.py"
            module.write_text("", encoding="utf-8")
            (metadata / "RECORD").write_text("example.py,,\n", encoding="utf-8")
            distribution = importlib.metadata.PathDistribution(metadata)
            analysis = self.write_analysis(root, module)
            output = root / "output"
            with (
                patch.object(package_release, "PROJECT_ROOT", root),
                patch.object(package_release.sys, "base_prefix", str(python_root)),
                patch.object(package_release.tkinter, "Tcl") as tcl,
                patch.object(package_release, "_download", return_value=b"license"),
                patch.object(
                    package_release.importlib.metadata,
                    "distributions",
                    return_value=[distribution],
                ),
                patch.object(
                    package_release.sysconfig, "get_path", return_value=str(root)
                ),
            ):
                tcl.return_value.eval.return_value = "8.6.15"
                with self.assertRaisesRegex(RuntimeError, "No installed license"):
                    package_release.package_release(executable, output, analysis)
            self.assertEqual(list(output.iterdir()), [])

    def test_unknown_bundled_file_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            analysis = self.write_analysis(root, root / "unknown.py")
            with (
                patch.object(
                    package_release.sysconfig, "get_path", return_value=str(root)
                ),
                patch.object(
                    package_release.importlib.metadata, "distributions", return_value=[]
                ),
                self.assertRaisesRegex(
                    RuntimeError, "no installed distribution metadata"
                ),
            ):
                package_release.package_release(
                    root / "app.exe", root / "output", analysis
                )

    def test_unrecognized_analysis_format_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            analysis = Path(directory) / "Analysis-00.toc"
            analysis.write_text("()", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Unsupported PyInstaller analysis"):
                package_release.package_release(
                    Path(directory) / "app.exe", Path(directory) / "output", analysis
                )
