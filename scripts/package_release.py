"""Package the Windows executable with license notices and a checksum."""

import argparse
import ast
import hashlib
import importlib.metadata
import json
import os
import sys
import sysconfig
import tempfile
import tkinter
from pathlib import Path
from typing import TypeGuard
from urllib.parse import quote, urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    Request,
    build_opener,
)
from zipfile import ZIP_DEFLATED, ZipFile

ASSET_NAME = "SteamDealDashboard-Windows.zip"
SBOM_NAME = "SBOM.cdx.json"
MAX_RELEASE_DOWNLOAD_BYTES = 1024 * 1024
RELEASE_DOWNLOAD_CHUNK_BYTES = 64 * 1024
PROJECT_ROOT = Path(__file__).resolve().parents[1]
ALLOWED_LICENSE_DOWNLOAD_HOSTS = frozenset(
    {"docs.python.org", "raw.githubusercontent.com"}
)


class _LicenseDownloadRedirectHandler(HTTPRedirectHandler):
    """Reject redirects so license assets cannot move to untrusted hosts."""

    def redirect_request(
        self,
        req: Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> Request:
        raise ValueError("Downloaded license file used an HTTP redirect.")


def _download(url: str) -> bytes:
    parsed_url = urlsplit(url)
    try:
        allowed_port = parsed_url.port in {None, 443}
    except ValueError:
        allowed_port = False
    if (
        parsed_url.scheme != "https"
        or parsed_url.hostname is None
        or parsed_url.hostname.casefold() not in ALLOWED_LICENSE_DOWNLOAD_HOSTS
        or not allowed_port
    ):
        raise ValueError("Downloaded license file used an untrusted URL.")

    opener = build_opener(_LicenseDownloadRedirectHandler())
    with opener.open(
        Request(url, headers={"User-Agent": "SteamDealDashboard"}),
        timeout=30,
    ) as response:
        content_length = response.headers.get("Content-Length")
        if content_length is not None:
            try:
                declared_length = int(content_length)
            except (TypeError, ValueError):
                declared_length = 0
            if declared_length > MAX_RELEASE_DOWNLOAD_BYTES:
                raise ValueError("Downloaded license file exceeds the 1 MiB limit.")

        content = bytearray()
        while len(content) <= MAX_RELEASE_DOWNLOAD_BYTES:
            chunk_size = min(
                RELEASE_DOWNLOAD_CHUNK_BYTES,
                MAX_RELEASE_DOWNLOAD_BYTES + 1 - len(content),
            )
            chunk = response.read(chunk_size)
            if not chunk:
                return bytes(content)
            if len(content) + len(chunk) > MAX_RELEASE_DOWNLOAD_BYTES:
                raise ValueError("Downloaded license file exceeds the 1 MiB limit.")
            content.extend(chunk)
    raise ValueError("Downloaded license file exceeds the 1 MiB limit.")


def package_release(executable: Path, output_dir: Path, analysis: Path) -> None:
    """Create release assets in an empty output directory."""
    output_dir.mkdir(parents=True, exist_ok=True)
    if any(
        (output_dir / name).exists()
        for name in (ASSET_NAME, SBOM_NAME, "SHA256SUMS.txt")
    ):
        raise FileExistsError("Release assets already exist in the output directory.")

    with tempfile.TemporaryDirectory(dir=output_dir) as staging:
        archive_path = Path(staging) / ASSET_NAME
        sbom_path = Path(staging) / SBOM_NAME
        distributions = _bundled_distributions(analysis)
        sbom = _create_sbom(distributions)
        sbom_path.write_bytes(sbom)
        _write_archive(executable, archive_path, distributions, sbom)

        archive_digest = _sha256(archive_path)
        sbom_digest = hashlib.sha256(sbom).hexdigest()
        checksum_path = Path(staging) / "SHA256SUMS.txt"
        checksum_path.write_text(
            f"{archive_digest}  {ASSET_NAME}\n{sbom_digest}  {SBOM_NAME}\n",
            encoding="ascii",
        )
        archive_path.rename(output_dir / ASSET_NAME)
        sbom_path.rename(output_dir / SBOM_NAME)
        checksum_path.rename(output_dir / "SHA256SUMS.txt")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _tk_patch_version(tcl: tkinter.Tk) -> str:
    """Find the single compatible Tk patch version in Tcl package metadata."""
    if not tcl.eval("package unknown"):
        raise RuntimeError("Tcl has no package discovery handler for Tk.")
    base_version = str(tkinter.TkVersion)
    tcl.eval(f"{{*}}[package unknown] Tk {base_version}")
    versions = [
        version
        for version in tcl.eval("package versions Tk").split()
        if version.startswith(
            (f"{base_version}.", f"{base_version}a", f"{base_version}b")
        )
    ]
    if len(versions) != 1:
        raise RuntimeError(
            "Cannot determine a unique Tk patch version from Tcl package metadata."
        )
    return versions[0]


def _create_sbom(
    distributions: list[importlib.metadata.Distribution],
) -> bytes:
    """Create a CycloneDX inventory of the app, runtimes, and bundled packages."""
    project_name = "steam-deal-dashboard"
    project_version = importlib.metadata.version(project_name)
    project_purl = _package_url(project_name, project_version)
    python_version = ".".join(str(part) for part in sys.version_info[:3])
    tcl = tkinter.Tcl()
    tcl_version = tcl.eval("info patchlevel")
    tk_version = _tk_patch_version(tcl)
    runtime_components = [
        _generic_component("CPython", python_version),
        _generic_component("Tcl", tcl_version),
        _generic_component("Tk", tk_version),
    ]
    components = runtime_components
    for distribution in sorted(
        distributions, key=lambda item: item.metadata["Name"].casefold()
    ):
        name = distribution.metadata["Name"]
        if name.lower().replace("_", "-") == project_name:
            continue
        version = distribution.version
        purl = _package_url(name, version)
        components.append(
            {
                "type": "library",
                "name": name,
                "version": version,
                "purl": purl,
                "bom-ref": purl,
            }
        )

    dependencies = [
        {
            "ref": project_purl,
            "dependsOn": [component["bom-ref"] for component in components],
        }
    ]
    document: dict[str, object] = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {
            "component": {
                "type": "application",
                "name": "Steam Deal Dashboard",
                "version": project_version,
                "purl": project_purl,
                "bom-ref": project_purl,
            }
        },
        "components": components,
        "dependencies": dependencies,
    }
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _package_url(name: str, version: str) -> str:
    normalized_name = name.lower().replace("_", "-")
    return f"pkg:pypi/{quote(normalized_name, safe='.-')}@{quote(version, safe='.-')}"


def _generic_component(name: str, version: str) -> dict[str, str]:
    purl = f"pkg:generic/{quote(name.lower(), safe='.-')}@{quote(version, safe='.-')}"
    return {
        "type": "framework",
        "name": name,
        "version": version,
        "purl": purl,
        "bom-ref": purl,
    }


def _is_tuple(value: object) -> TypeGuard[tuple[object, ...]]:
    return isinstance(value, tuple)


def _is_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def _bundled_distributions(analysis: Path) -> list[importlib.metadata.Distribution]:
    toc: object = ast.literal_eval(analysis.read_text(encoding="utf-8"))
    if not _is_tuple(toc) or len(toc) < 20:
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


def _write_archive(
    executable: Path,
    archive_path: Path,
    distributions: list[importlib.metadata.Distribution],
    sbom: bytes,
) -> None:
    python_root = Path(sys.base_prefix)
    tcl_version = tkinter.Tcl().eval("info patchlevel")
    tcl_tag = "core-" + tcl_version.replace(".", "-")
    python_docs = (
        f"https://docs.python.org/{sys.version_info.major}.{sys.version_info.minor}"
    )

    with ZipFile(archive_path, "x", compression=ZIP_DEFLATED) as archive:
        archive.write(executable, "SteamDealDashboard.exe")
        archive.writestr(SBOM_NAME, sbom)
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
