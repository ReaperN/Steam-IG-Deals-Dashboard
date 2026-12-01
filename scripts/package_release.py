"""Package the Windows executable with license notices and a checksum."""

import argparse
import ast
import hashlib
import importlib.metadata
import os
import sys
import sysconfig
import tempfile
import tkinter
from pathlib import Path
from typing import TypeGuard
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile

ASSET_NAME = "SteamDealDashboard-Windows.zip"
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _download(url: str) -> bytes:
    with urlopen(url, timeout=30) as response:
        return response.read()


def package_release(executable: Path, output_dir: Path, analysis: Path) -> None:
    """Create the release ZIP and SHA-256 checksum in an empty output directory."""
    output_dir.mkdir(parents=True, exist_ok=True)
    if (output_dir / ASSET_NAME).exists() or (output_dir / "SHA256SUMS.txt").exists():
        raise FileExistsError("Release assets already exist in the output directory.")

    with tempfile.TemporaryDirectory(dir=output_dir) as staging:
        archive_path = Path(staging) / ASSET_NAME
        _write_archive(executable, archive_path, analysis)
        digest = hashlib.sha256()
        with archive_path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        checksum_path = Path(staging) / "SHA256SUMS.txt"
        checksum_path.write_text(
            f"{digest.hexdigest()}  {ASSET_NAME}\n", encoding="ascii"
        )
        archive_path.rename(output_dir / ASSET_NAME)
        checksum_path.rename(output_dir / "SHA256SUMS.txt")


def _is_tuple(value: object) -> TypeGuard[tuple[object, ...]]:
    return isinstance(value, tuple)


def _is_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def _bundled_distributions(analysis: Path) -> list[importlib.metadata.Distribution]:
    toc: object = ast.literal_eval(analysis.read_text(encoding="utf-8"))
    if not _is_tuple(toc) or len(toc) != 20:
        raise ValueError("Unsupported PyInstaller analysis format.")

    bundled_paths: set[str] = set()
    site_roots = {
        os.path.normcase(os.path.abspath(sysconfig.get_path(key)))
        for key in ("purelib", "platlib")
    }
    for entries in toc[13:20]:
        if not _is_list(entries):
            raise ValueError("Unsupported PyInstaller analysis entries.")
        for entry in entries:
            if (
                not _is_tuple(entry)
                or len(entry) != 3
                or not isinstance(entry[0], str)
                or not isinstance(entry[1], str)
                or not isinstance(entry[2], str)
            ):
                raise ValueError("Unsupported PyInstaller analysis entry.")
            path = os.path.normcase(os.path.abspath(entry[1]))
            if any(path.startswith(root + os.sep) for root in site_roots):
                bundled_paths.add(path)

    distributions: list[importlib.metadata.Distribution] = []
    unmatched_paths = bundled_paths.copy()
    for distribution in importlib.metadata.distributions():
        files = distribution.files or ()
        paths = {
            os.path.normcase(os.path.abspath(str(distribution.locate_file(file))))
            for file in files
        }
        if bundled_paths.intersection(paths):
            distributions.append(distribution)
            unmatched_paths.difference_update(paths)

    if unmatched_paths:
        raise RuntimeError(
            "Bundled files have no installed distribution metadata: "
            + ", ".join(sorted(unmatched_paths))
        )
    if not distributions:
        raise RuntimeError("No bundled Python distributions found in the analysis.")
    return distributions


def _write_archive(executable: Path, archive_path: Path, analysis: Path) -> None:
    distributions = _bundled_distributions(analysis)
    python_root = Path(sys.base_prefix)
    tcl_version = tkinter.Tcl().eval("info patchlevel")
    tcl_tag = "core-" + tcl_version.replace(".", "-")
    python_docs = (
        f"https://docs.python.org/{sys.version_info.major}.{sys.version_info.minor}"
    )

    with ZipFile(archive_path, "x", compression=ZIP_DEFLATED) as archive:
        archive.write(executable, "SteamDealDashboard.exe")
        archive.write(PROJECT_ROOT / "LICENSE", "LICENSE")
        archive.write(
            python_root / "LICENSE.txt", "Third-Party-Licenses/Python/LICENSE.txt"
        )
        archive.write(
            python_root / "tcl" / f"tk{tkinter.TkVersion}" / "license.terms",
            "Third-Party-Licenses/Tk/license.terms",
        )
        archive.writestr(
            "Third-Party-Licenses/Python/license.html",
            _download(f"{python_docs}/license.html"),
        )
        archive.writestr(
            "Third-Party-Licenses/Tcl/license.terms",
            _download(
                f"https://raw.githubusercontent.com/tcltk/tcl/{tcl_tag}/license.terms"
            ),
        )

        for distribution in distributions:
            name = distribution.metadata["Name"]
            if name.lower().replace("_", "-") == "steam-deal-dashboard":
                continue
            license_files = [
                file
                for file in distribution.files or ()
                if file.name.lower().startswith(
                    ("license", "licence", "copying", "notice")
                )
            ]
            if not license_files:
                raise RuntimeError(f"No installed license files found for {name}.")
            for file in license_files:
                archive.write(
                    Path(str(distribution.locate_file(file))),
                    f"Third-Party-Licenses/{name}-{distribution.version}/{file}",
                )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("analysis", type=Path)
    args = parser.parse_args()
    package_release(args.executable, args.output_dir, args.analysis)


if __name__ == "__main__":
    main()
