"""Package the Windows executable with license notices and a checksum."""

import argparse
import hashlib
import importlib.metadata
import sys
import tempfile
import tkinter
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile

ASSET_NAME = "SteamDealDashboard-Windows.zip"
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _download(url: str) -> bytes:
    with urlopen(url, timeout=30) as response:
        return response.read()


def package_release(executable: Path, output_dir: Path) -> None:
    """Create the release ZIP and SHA-256 checksum in an empty output directory."""
    output_dir.mkdir(parents=True, exist_ok=True)
    if (output_dir / ASSET_NAME).exists() or (output_dir / "SHA256SUMS.txt").exists():
        raise FileExistsError("Release assets already exist in the output directory.")

    with tempfile.TemporaryDirectory(dir=output_dir) as staging:
        archive_path = Path(staging) / ASSET_NAME
        _write_archive(executable, archive_path)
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


def _write_archive(executable: Path, archive_path: Path) -> None:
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

        for distribution in importlib.metadata.distributions():
            name = distribution.metadata["Name"]
            if name.lower().replace("_", "-") == "steam-deal-dashboard":
                continue
            license_files = [
                file
                for file in distribution.files or ()
                if ".dist-info" in str(file)
                and file.name.lower().startswith(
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
    args = parser.parse_args()
    package_release(args.executable, args.output_dir)


if __name__ == "__main__":
    main()
