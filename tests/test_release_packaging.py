"""Tests for Windows release packaging."""

import hashlib
import importlib.metadata
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from zipfile import ZipFile

from scripts import package_release


class ReleasePackagingTests(unittest.TestCase):
    def test_tk_patch_version_rejects_missing_or_ambiguous_metadata(self) -> None:
        tcl = MagicMock()
        tcl.eval.side_effect = [
            "package-handler",
            "",
            "",
            "package-handler",
            "",
            "8.6.15 8.6.16",
        ]
        with patch.object(package_release.tkinter, "TkVersion", 8.6):
            for _ in range(2):
                with self.assertRaisesRegex(RuntimeError, "unique Tk patch version"):
                    package_release._tk_patch_version(tcl)  # pyright: ignore[reportPrivateUsage]

    def test_release_build_waits_for_gui_checks(self) -> None:
        workflow = (
            Path(__file__).resolve().parents[1]
            / ".github"
            / "workflows"
            / "release.yml"
        ).read_text(encoding="utf-8")
        checks = workflow.split("  build:", 1)[0]
        self.assertIn('DASHBOARD_GUI_TESTS: "1"', checks)
        self.assertIn("needs: checks", workflow)

    def test_release_workflow_attests_and_optionally_scans_assets(self) -> None:
        workflow = (
            Path(__file__).resolve().parents[1]
            / ".github"
            / "workflows"
            / "release.yml"
        ).read_text(encoding="utf-8")

        self.assertIn(
            "actions/attest@1e69f48acb82d1966a394da916b4c1698aa569d6", workflow
        )
        self.assertIn("subject-path:", workflow)
        self.assertIn("SHA256SUMS.txt", workflow)
        self.assertIn(
            "crazy-max/ghaction-virustotal@f1336121fcf007c1be06694d681d6ed959ed2ac4",
            workflow,
        )
        self.assertIn("VT_API_KEY: ${{ secrets.VT_API_KEY }}", workflow)
        self.assertIn("if: ${{ env.VT_API_KEY != '' }}", workflow)
        self.assertNotIn("if: ${{ secrets.", workflow)
        self.assertIn("reuse_existing_report: true", workflow)
        self.assertIn("dist\\SteamDealDashboard.exe", workflow)
        self.assertIn("request_rate: 4", workflow)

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

    def test_download_rejects_responses_larger_than_one_mib(self) -> None:
        response = MagicMock()
        response.headers = {}
        response.__enter__.return_value = response
        response.read.side_effect = [
            b"x" * package_release.RELEASE_DOWNLOAD_CHUNK_BYTES
        ] * (
            package_release.MAX_RELEASE_DOWNLOAD_BYTES
            // package_release.RELEASE_DOWNLOAD_CHUNK_BYTES
        ) + [b"x"]
        opener = MagicMock()
        opener.open.return_value = response

        with (
            patch.object(package_release, "build_opener", return_value=opener),
            self.assertRaisesRegex(ValueError, "1 MiB limit"),
        ):
            package_release._download(  # pyright: ignore[reportPrivateUsage]
                "https://raw.githubusercontent.com/tcltk/tcl/core/license"
            )

        response.__exit__.assert_called_once()

    def test_download_rejects_untrusted_license_hosts(self) -> None:
        with self.assertRaisesRegex(ValueError, "untrusted URL"):
            package_release._download(  # pyright: ignore[reportPrivateUsage]
                "https://example.test/license"
            )

    def test_download_redirect_handler_rejects_redirects(self) -> None:
        handler = (
            package_release._LicenseDownloadRedirectHandler()  # pyright: ignore[reportPrivateUsage]
        )
        with self.assertRaisesRegex(ValueError, "HTTP redirect"):
            handler.redirect_request(
                MagicMock(),
                MagicMock(),
                302,
                "Found",
                MagicMock(),
                "https://example.test/license",
            )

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
                patch.object(package_release.tkinter, "Tk") as tk,
                patch.object(
                    package_release, "_tk_patch_version", return_value="8.6.16"
                ),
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

            tk.assert_not_called()
            asset = output / package_release.ASSET_NAME
            sbom_path = output / package_release.SBOM_NAME
            sbom = json.loads(sbom_path.read_text(encoding="utf-8"))
            checksum = (output / "SHA256SUMS.txt").read_text(encoding="ascii")
            self.assertEqual(
                checksum,
                f"{hashlib.sha256(asset.read_bytes()).hexdigest()}  {asset.name}\n"
                f"{hashlib.sha256(sbom_path.read_bytes()).hexdigest()}  "
                f"{sbom_path.name}\n",
            )
            self.assertEqual(sbom["bomFormat"], "CycloneDX")
            self.assertEqual(
                sbom["metadata"]["component"]["name"], "Steam Deal Dashboard"
            )
            self.assertEqual(
                {item["name"]: item["version"] for item in sbom["components"]},
                {
                    "CPython": ".".join(
                        str(part) for part in package_release.sys.version_info[:3]
                    ),
                    "Tcl": "8.6.15",
                    "Tk": "8.6.16",
                    "example": "1.0",
                },
            )
            component_refs = {item["bom-ref"] for item in sbom["components"]}
            self.assertEqual(len(sbom["dependencies"]), 1)
            self.assertEqual(
                sbom["dependencies"][0]["ref"],
                sbom["metadata"]["component"]["bom-ref"],
            )
            self.assertEqual(set(sbom["dependencies"][0]["dependsOn"]), component_refs)
            with ZipFile(asset) as archive:
                self.assertEqual(archive.testzip(), None)
                self.assertEqual(archive.read("SteamDealDashboard.exe"), b"executable")
                self.assertEqual(archive.read("LICENSE"), b"project license")
                self.assertEqual(
                    archive.read(package_release.SBOM_NAME), sbom_path.read_bytes()
                )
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

    def test_refuses_to_replace_existing_sbom(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            sbom_path = output / package_release.SBOM_NAME
            sbom_path.write_text("existing", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                package_release.package_release(
                    output / "app.exe", output, output / "analysis"
                )
            self.assertEqual(sbom_path.read_text(encoding="utf-8"), "existing")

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
                patch.object(
                    package_release, "_tk_patch_version", return_value="8.6.16"
                ),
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
