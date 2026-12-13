# Contributing

Thank you for helping improve Steam Deal Dashboard. Please follow the
[Code of Conduct](CODE_OF_CONDUCT.md) in project interactions.

## Development Setup

The project requires Python 3.10 or later. On Windows, from the project
directory:

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

Install the optional `build` extra if you need to build the Windows EXE; see
the [README](README.md#build-a-single-exe).

## Checks

Run the same checks as CI before submitting a pull request:

```powershell
python -m compileall -q main.py show_csv.py src scripts tests
python -m ruff format --check main.py show_csv.py src scripts tests
python -m ruff check main.py show_csv.py src scripts tests
python -m pyright
python -m pip_audit
python -m pytest --cov=src --cov=scripts --cov-report=term-missing --cov-fail-under=75
```

The regular tests use mocks and do not require a Steam profile or network
access. CI runs on Windows with Python 3.10 and 3.13; the dependency audit runs
on Python 3.13.
Skip `pip_audit` when running these commands with Python 3.10.
The full test run reports coverage and requires at least 75%. To run a single
test file without that requirement, use `python -m pytest tests\test_dashboard.py`.
The opt-in tests using real Tkinter widgets are documented in the
[README](README.md#development-and-quality-checks). They are excluded from
regular CI; a separate workflow can be started manually from the Actions tab
after it is available on the default branch.

## Changes and Pull Requests

- Describe the problem and keep changes focused.
- Add or update tests for changed behavior and update documentation as needed.
- Do not commit credentials, personal wishlist CSV files, virtual environments,
  or generated build artifacts. Use sanitized examples in issues and tests.
- Check that CI passes and respond to review feedback.

For vulnerabilities, follow the private reporting guidance in
[SECURITY.md](SECURITY.md) rather than posting details publicly.

## Releases

Move the relevant unreleased changes in [CHANGELOG.md](CHANGELOG.md) into a
dated `## [VERSION] - YYYY-MM-DD` entry, add its release link, and update the
version in `pyproject.toml` before tagging.
Pushing a stable tag such as `v0.6.3` runs the Windows CI checks, builds the
EXE, packages license notices, and publishes a release with the [Windows ZIP](https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/latest/download/SteamDealDashboard-Windows.zip),
[CycloneDX SBOM](https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/latest/download/SBOM.cdx.json),
and [SHA-256 checksums](https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/latest/download/SHA256SUMS.txt).
The packaged Python distribution licenses are selected from the PyInstaller
analysis, including bundled components of build tools; unknown installed files
stop packaging rather than being silently omitted.
The tag must match the project version. The release notes come from the matching
changelog entry; a missing, duplicate, or empty entry stops the release. The EXE
remains unsigned. The release workflow attests the packaged ZIP, SBOM, and
SHA-256 checksum file. If maintainers set a repository secret named `VT_API_KEY`,
the workflow also scans the EXE, ZIP, and SBOM with VirusTotal, reusing an
existing report when available, and exposes report links in the workflow
summary. Requests are limited to four per minute for the free public API.
VirusTotal scanning is skipped when the secret is absent.
