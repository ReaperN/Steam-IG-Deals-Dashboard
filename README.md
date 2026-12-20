# Steam Deal Dashboard

[![CI](https://github.com/ReaperN/Steam-IG-Deals-Dashboard/actions/workflows/ci.yml/badge.svg)](https://github.com/ReaperN/Steam-IG-Deals-Dashboard/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Pyright](https://img.shields.io/badge/type%20checking-Pyright%20strict-4B32C3.svg)](https://microsoft.github.io/pyright/)
[![Latest Release](https://img.shields.io/github/v/release/ReaperN/Steam-IG-Deals-Dashboard)](https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/latest)
[![License](https://img.shields.io/github/license/ReaperN/Steam-IG-Deals-Dashboard)](LICENSE)

A cross-platform Python tool that reads a public Steam wishlist, searches Instant
Gaming for matching **Steam key offers**, and displays price comparisons in a
desktop dashboard. Use it to find potentially cheaper offers and explore your
results without manually checking every game.

Python quality and GUI tests run in CI on Windows, Linux, and macOS. See the
[changelog](CHANGELOG.md) for release notes.

The workflow is:

1. Load a public Steam wishlist and its Steam prices.
2. Search Instant Gaming for matching Steam offers.
3. Export prices and savings to CSV.
4. Open the dashboard to search, filter, and sort the results, or use
   `--no-gui` to view the top discounts in the terminal.

## Features

- Load Steam wishlists by vanity name or Steam ID64
- Retrieve current and original Steam prices
- Search Instant Gaming with the `type[]=Steam` filter and locally check for
  Steam markers in matching results
- Export comparisons and savings to CSV
- View summary metrics and search, filter, or sort results in a Tkinter dashboard
- Track CLI scans with a Rich progress bar, spinner, game counts, percentage,
  elapsed time, and estimated time remaining
- Show the top 10 Steam or Instant Gaming discounts in the CLI with `--no-gui`
- Filter for cheaper Steam offers and choose a small, standard, or large text size
- Choose the Steam country and Instant Gaming currency
- Run the Windows EXE without a separate Python installation

## Requirements

- Python 3.10 or later when running from source
- Windows, Linux, or macOS; the dashboard requires Tkinter and a graphical display
- A public Steam wishlist
- An internet connection for wishlist and price requests

The Windows EXE does not require Python to be installed, but still needs an
internet connection. Source installations use `requests`, `urllib3`, and `rich`;
no Steam API key is required. The CLI's `--no-gui` mode does not require Tkinter
or a graphical display.

## Installation and Usage

### Windows release

Download the [latest Windows ZIP](https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/latest/download/SteamDealDashboard-Windows.zip),
verify it as described below, then extract it and run `SteamDealDashboard.exe`.
See the [changelog](CHANGELOG.md) for release notes and the
[releases page](https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases)
for earlier versions.
[v2.0.0](https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v2.0.0)
moves Python modules into the `steam_deal_dashboard` package and adds a
manually started live search smoke test. Existing top-level Python imports
must be updated; the command-line options are unchanged.
Enter a Steam profile URL or identifier when prompted. The ZIP also contains
the project license and third-party license notices and a CycloneDX SBOM
listing the bundled CPython, Tcl/Tk, and Python packages with their versions.
The SBOM is also available as a separate
[release asset](https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/latest/download/SBOM.cdx.json).
The Windows packager reads the Tk patch version from Tcl package metadata
without opening a window. It fails if the metadata is missing or ambiguous.

The [latest release](https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/latest)
also includes SHA-256 checksums for the ZIP and SBOM. The EXE is unsigned, so
Windows may display a warning.

To check the ZIP in PowerShell, download
[SHA256SUMS.txt](https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/latest/download/SHA256SUMS.txt)
from the same release, place it next to the ZIP, and compare the ZIP's hash
with its entry:

```powershell
Get-Content .\SHA256SUMS.txt
Get-FileHash .\SteamDealDashboard-Windows.zip -Algorithm SHA256
```

If you also download the separate SBOM, check it with
`Get-FileHash .\SBOM.cdx.json -Algorithm SHA256` and compare its entry. Do not
run the executable if the ZIP's hash differs. A checksum downloaded alongside
the ZIP alone cannot prove authenticity if both files were replaced.

The updated release workflow creates GitHub attestations for the ZIP, SBOM,
and checksum file; older releases may not have them. With GitHub CLI installed
and authenticated, verify the ZIP's attestation:

```powershell
gh attestation verify ".\SteamDealDashboard-Windows.zip" `
  --repo ReaperN/Steam-IG-Deals-Dashboard
```

Attestations identify the workflow and source commit that produced a release;
they do not replace the Windows signature or prove that the program is
malware-free. Releases built by the updated workflow with a configured
`VT_API_KEY` also submit the EXE, ZIP, and SBOM to VirusTotal, or reuse an
existing report for the same file hash. Report links appear in the GitHub
Actions workflow summary.
VirusTotal is advisory only: detections can change, false positives are possible,
and clean reports do not establish safety.

### Run from source on Windows

From the project directory:

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python main.py --profile "https://steamcommunity.com/id/NAME/"
```

You can pass a profile identifier instead of a URL or omit the option to be
prompted:

```powershell
python main.py --profile "NAME"
python main.py
```

Alternatively, set `STEAM_PROFILE_URL` for the current PowerShell session:

```powershell
$env:STEAM_PROFILE_URL = "https://steamcommunity.com/profiles/76561198012345678/"
python main.py
```

Supported inputs include Steam vanity URLs (`/id/NAME/`), numeric Steam IDs
(`/profiles/STEAMID64/`), and bare profile identifiers.

On Windows, the workspace defines a VS Code terminal profile named
`Steam Deal Dashboard (PowerShell)` that loads a project-local prototype for
completing `python main.py --` options with Tab. Open a new regular terminal
with that profile from the terminal dropdown. The PowerShell extension's
integrated console and terminals opened before the profile was configured do
not load it automatically. To use the prototype in an existing PowerShell
terminal instead, run `. .\scripts\completion.ps1` once in that terminal.
Neither option modifies your PowerShell profile or virtual environment. The
prototype registers a completer for `python` in that terminal, which can
replace another Python completer there.

### Run from source on Linux or macOS

Install Python 3.10 or later. To use the dashboard, install a Python build with
Tkinter and use a graphical session; on Debian or Ubuntu, the `python3-tk`
package provides Tkinter for the distribution's Python. Tkinter is not needed
for `--no-gui`.

From the project directory:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python main.py --profile "NAME"
# On a server without a graphical session:
python main.py --profile "NAME" --no-gui
```

Native release archives are currently available only for Windows.

### Command-line options

These options also work with the EXE when launched from PowerShell.

| Option | Purpose | Default |
| --- | --- | --- |
| `--profile` | Steam profile URL or identifier (`--profile-url` remains an alias) | `STEAM_PROFILE_URL`, otherwise prompted |
| `--output` | Output CSV path | `steam_prices.csv` |
| `--country` | Two-letter Steam price-region code | `DE` |
| `--currency` | Instant Gaming currency code | `EUR` |
| `--no-gui` | Save the CSV and show the top 10 discounts in the CLI | Dashboard opens |
| `--include-best` | Add the dashboard's `Best Price` and `Best Discount` columns to the CSV | Off |

For example:

```powershell
python main.py --profile "NAME" --country US --currency USD --output ".\prices-us.csv"
```

The wishlist service validates the country code. See `--help` for the supported
Instant Gaming currencies. The selected currency must match Steam prices in the
selected country; no currency conversion is performed. The defaults are fixed
and are not selected automatically from the user's IP address.

For all options:

```powershell
python main.py --help
```

## Price Matching and Data Sources

The wishlist is loaded from the JSON endpoint of
[SteamWishlistCalculator.com](https://www.steamwishlistcalculator.com/),
with `countryCode` selecting the Steam price region. Thanks to
[The-HopelessGamer](https://github.com/The-HopelessGamer/steamwishlistcalculator)
for Steam Wishlist Calculator, the service this project relies on. The
Instant Gaming search uses the selected currency and the Steam filter. The
program also checks for an explicit Steam marker and a matching title locally.
Exact titles are preferred, while known edition suffixes and digit variants
are allowed. These checks are safeguards; results depend on the search
service's filter and page markup.
For each matching price, the product page is also checked for availability.
This adds a request per matching game and may make a scan take longer.

The program does not specifically compare bundles or their contents. Steam
provides the relevant purchase option; Instant Gaming offers with matching
bundle or edition suffixes may still be recognized as title variants. Their
contents and any ownership-based bundle discounts are not checked. Review
such offers yourself before buying.

Neither website provides these interfaces as stable, versioned public APIs.
Changes to their endpoints or search results may require updates. If no
matching Steam offer with a price is found, the CSV contains `Not found`.
Search HTTP errors or unexpected currencies abort the run rather than being
reported as missing offers or producing an incorrect comparison. If a product
page returns an HTTP error, has a network or response decoding failure, or lacks
recognizable availability, its price is retained, availability is shown as
`Unknown`, and a warning is printed. TLS errors abort the scan. Redirects that
specify a query must preserve the original request parameters; otherwise the
scan aborts. The comparison uses the selected Steam region; different purchase
regions, activation restrictions, and additional Instant Gaming fees are not
considered.
External HTTP response bodies are streamed and limited to 10 MiB each; an
oversized response aborts the run instead of being parsed.
Press `Ctrl+C` during a scan to cancel it. An interruption before the export
preserves the configured CSV; if the export has already completed, it may have
been replaced. Build-time license downloads are limited to 1 MiB each
and permit only the configured HTTPS Python, Tcl, and Tcl/Tk license hosts.
Interactive CLI scans use Rich for the progress bar and the current game,
with a spinner and estimated time remaining. Status messages remain above
the bar, and warnings and errors remain on stderr. Redirected
output uses one ordinary status line per completed game instead of animation.
Control characters in external text are displayed as escaped values in the
CLI; the original game data remains unchanged for searches and CSV export.
Progress measures completed game lookups, not the subsequent CSV export.
Network errors are reported without printing request URLs, which may contain
the Steam profile identifier.
If most searches lack recognizable product cards, titles, or parseable prices,
the CLI warns that offers may be unavailable or the search page markup may
have changed; the CSV is still saved.

## CSV and Dashboard

With `--no-gui`, a successful scan prints a summary and a Rich table containing
up to 10 games, sorted by their highest available discount percentage from
Steam or Instant Gaming. The table shows both prices, the winning shop, and
its absolute and percentage savings. Savings use the CSV's shared baseline:
the original Steam price when available, otherwise the current Steam price.
An unavailable IG offer cannot win, but a Steam discount for that game still
qualifies. Equal discount percentages prefer Steam. Games without a positive
discount are omitted; if none qualify, an explicit message replaces the table.
Normal calls use the same Rich scan display and then open the dashboard
without printing the table. Redirected output contains no terminal animation
or color escape sequences.

When running from a source checkout, `steam_prices.csv` is saved in the project
directory. A regular Python package installation uses the current working
directory; the EXE saves it next to the executable. A successful export replaces
an existing results file. If a request or export fails, the existing file is
preserved. The dashboard then displays current and original Steam prices, the
Steam discount, Instant Gaming prices, cheaper offers, and savings. If either
comparison price is missing, `IG better` is empty and the dashboard displays
`—`. External text and price fields are protected against spreadsheet formulas
before export. An empty search field loses focus when clicking elsewhere in the
dashboard. A `Best Price` column after the game name shows the lowest current
price from Steam or an in-stock Instant Gaming offer, with the source named in
the cell and highlighted by a subtle row color. Ties name both sources. The
dashboard opens wide enough to show all columns when the screen allows it.
`Best Discount` appears next to `Best Price` and is sortable numerically. It
compares the best available current price with the original Steam price; if that
price is missing or zero, the discount is unknown. Use `--include-best` to
include both dashboard columns in the CSV, including with `--no-gui`. This
replaces the former `--include-best-price` option.

The dashboard requires the availability column. CSV files created before this
column was introduced must be regenerated with a new scan.

The exported columns include:

| Columns | Contents |
| --- | --- |
| `Game Name` | Wishlist title |
| `Steam Price`, `Original Steam Price` | Current and original Steam prices |
| `Instant Gaming Price` | Matching Instant Gaming price, or `Not found` |
| `Instant Gaming Availability` | `In stock`, `Out of stock`, `Unknown`, or `Not found` |
| `IG better` | Whether Instant Gaming is cheaper than the current Steam price |
| `Overall Savings`, `Overall Savings %` | Savings against the lowest available price |
| `Steam Savings`, `Steam Savings %` | Savings against the current Steam price |
| `Instant Gaming Savings`, `Instant Gaming Savings %` | Savings against the Instant Gaming price |
| `Best Price` | Lowest current available price and source; included with `--include-best` |
| `Best Discount` | Discount of the best available price against the original Steam price; included with `--include-best` |

Savings use the original Steam price as the baseline when available, otherwise
the current Steam price. `IG better` is empty if either current comparison price
is unavailable. Overall savings are empty if no current price is available.
Percentages are empty when the baseline is zero.
An out-of-stock or unknown offer keeps its displayed price but is excluded from
Instant Gaming comparisons, savings, deal metrics, price filters, and price
sorting; it is placed after available prices when sorting by Instant Gaming price.

Dashboard summary cards describe the full wishlist, even when the table is
filtered. The average and best deal use available Instant Gaming savings
percentages; the best deal requires a positive saving.
The filter dropdown also offers `Steam cheaper`: both current prices must be
known and the Instant Gaming offer must be in stock. Equal prices and missing
offers are excluded.
Use `Text size` to select `Small`, `Standard`, or `Large` (9, 10, or 12 pt for
table rows). Standard preserves the existing sizes; other dashboard text,
row heights, and spacing adjust with the selection. The setting applies to
the current window only and does not change automatically on resize.
Dropdowns and scrollbars use the dashboard's dark theme. The window title bar
also uses dark mode on Windows versions that support it.

Open an existing CSV directly from the project directory:

```powershell
python show_csv.py
python show_csv.py "C:\path\to\steam_prices.csv"
```

The dashboard's **Open CSV** button also loads an existing file in the current
format. Use `--output` during a new scan to save to a different location.

## Data and Privacy

The selected Steam profile identifier or Steam ID is sent to Steam Wishlist
Calculator. Game titles are sent to Instant Gaming for offer searches. As with
other web requests, both services receive the connecting IP address. Review
their policies before using the tool.

CSV files contain your wishlist and are excluded from Git by `.gitignore`.
Review exported files before sharing them.

## Build a Single EXE

First activate the project environment and install PyInstaller:

```powershell
python -m pip install -e ".[build]"
.\build.ps1
```

The result is `dist\SteamDealDashboard.exe`. The build is created and checked
in a temporary directory before replacing an existing EXE. No additional project
files are required to run it. PyInstaller extracts components to a temporary
directory at runtime.

## Development and Quality Checks

Install the development tools and builder:

```powershell
python -m pip install -e ".[dev,build]"
```

Before submitting changes or pull requests, run the same checks as CI:

```powershell
python -m compileall -q main.py show_csv.py src scripts tests
python -m ruff format --check main.py show_csv.py src scripts tests
python -m ruff check main.py show_csv.py src scripts tests
python -m pyright
python -m pip_audit
python -m pytest --cov=src --cov=scripts --cov-report=term-missing --cov-fail-under=75
```

The regular tests use mocks and do not require a Steam profile or access to
SteamWishlistCalculator.com or Instant Gaming. CI checks Python 3.10 and 3.13
on Windows, Linux, and macOS, and audits the installed dependencies for known
vulnerabilities after updating pip. Linux GUI tests run under Xvfb. The full
test run includes a coverage report and a 75% minimum. Run
`python -m pytest -k dashboard` to select dashboard tests without the coverage
requirement. On Python 3.10, skip `pip_audit`; CI runs the audit with Python 3.13.

The opt-in dashboard integration tests use real Tkinter widgets and temporary,
synthetic CSV data. They are skipped in the regular local test run and included
in the CI matrix and Windows release checks. Pytest uses Python-level output
capture to avoid intermittent Tk initialization failures with file-descriptor
capture on Windows; native output remains visible. Run them on Windows with:

```powershell
$env:DASHBOARD_GUI_TESTS = "1"
python -m pytest tests\test_dashboard_gui.py
Remove-Item Env:\DASHBOARD_GUI_TESTS
```

On Linux or macOS, run the tests in a graphical session:

```sh
DASHBOARD_GUI_TESTS=1 python -m pytest tests/test_dashboard_gui.py
```

Linux can use `xvfb-run -a` for a virtual display.

After the workflow is present on the default branch, **Dashboard GUI tests**
can be started manually in GitHub Actions. It is separate from the regular CI
and release workflows.

### Live search smoke test

The opt-in smoke test searches Instant Gaming for the public game title
`Hades` and checks that the current parser finds a Steam offer with a price.
It sends no Steam profile or wishlist data, but the service receives the
connecting IP address. It does not check product availability, activation
regions, or the wishlist service.

After the workflow is present on the default branch, start **Live search smoke
test** manually in GitHub Actions. It does not run in regular CI or releases.
To run it locally in PowerShell:

```powershell
$env:LIVE_SMOKE_TESTS = "1"
python -m pytest tests\test_live_smoke.py
Remove-Item Env:\LIVE_SMOKE_TESTS
```

On Linux or macOS:

```sh
LIVE_SMOKE_TESTS=1 python -m pytest tests/test_live_smoke.py
```

A failure can indicate changed markup, a network problem, or an unavailable
test offer; investigate it rather than assuming an application defect.

### Debugging in VS Code

Install the Python and Python Debugger extensions and set up the project
environment as described above. The workspace suggests `.venv` as the Python
environment; if an interpreter is already selected, choose the project
environment using **Python: Select Interpreter**.

In **Run and Debug**, select **Scraper**, **Dashboard**, or **Current File**
and press F5. The scraper prompts for a profile unless `STEAM_PROFILE_URL` is
set. The dashboard opens the default CSV, which must already exist.

## Project Layout

| Path | Purpose |
| --- | --- |
| `main.py` | Wishlist scan and dashboard entry point |
| `show_csv.py` | Open an existing CSV in the dashboard |
| `src/steam_deal_dashboard/` | Wishlist, price matching, CSV export, and dashboard modules |
| `tests/` | Automated tests, including opt-in Tkinter widget tests |
| `build.ps1` | Build and check the Windows EXE |
| `.github/workflows/ci.yml` | GitHub Actions quality checks |
| `.github/workflows/dashboard-gui.yml` | Manually started dashboard widget tests |
| `.github/workflows/live-smoke.yml` | Manually started Instant Gaming search smoke test |
| `.github/workflows/release.yml` | Tagged Windows release automation |
| `.github/dependabot.yml` | Weekly Python dependency and GitHub Actions updates |
| `.vscode/` | VS Code environment and debugger configuration |
| `scripts/package_release.py` | Package the EXE, license notices, and checksum |
| `scripts/release_notes.py` | Extract release notes from the changelog |

Python modules use the `steam_deal_dashboard` package namespace. Existing
imports such as `import pricing` must be updated to use this namespace, for
example `from steam_deal_dashboard import pricing`. Reinstall the project
after updating an existing source checkout.

## Community and Security

- [Contributing](CONTRIBUTING.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Security Policy](SECURITY.md)
- [Threat Model](THREAT_MODEL.md)
- [Changelog](CHANGELOG.md)

## License

This project is available under the [MIT License](LICENSE).
