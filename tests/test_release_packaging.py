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
            (metadata / "RECORD").write_text(
                "example-1.0.dist-info/licenses/LICENSE,,\n", encoding="utf-8"
            )
            distribution = importlib.metadata.PathDistribution(metadata)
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
                    return_value=[distribution],
                ),
            ):
                tcl.return_value.eval.return_value = "8.6.15"
                package_release.package_release(executable, output)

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

    def test_refuses_to_replace_existing_assets(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            asset = output / package_release.ASSET_NAME
            asset.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):
                package_release.package_release(output / "app.exe", output)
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
            (metadata / "RECORD").write_text("", encoding="utf-8")
            distribution = importlib.metadata.PathDistribution(metadata)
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
            ):
                tcl.return_value.eval.return_value = "8.6.15"
                with self.assertRaisesRegex(RuntimeError, "No installed license"):
                    package_release.package_release(executable, output)
            self.assertEqual(list(output.iterdir()), [])
