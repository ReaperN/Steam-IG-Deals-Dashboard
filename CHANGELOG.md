# Changelog

This project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [2.0.0] - 2026-12-20

### Added in 2.0.0

- Add an opt-in live Instant Gaming search smoke test and a manual workflow.

### Changed in 2.0.0

- Move Python modules into the `steam_deal_dashboard` package; existing
  top-level imports must be updated.
- Update the threat model to cover supported source platforms.

### Fixed in 2.0.0

- Avoid reporting zero overall savings when only the original Steam price is known.

## [1.0.0] - 2026-12-18

### Added in 1.0.0

- Add a `Best Discount` dashboard column and `--include-best` to export both
  best-price and best-discount columns to CSV.

### Removed in 1.0.0

- Replace `--include-best-price` with `--include-best`, which exports both columns.

## [0.9.0] - 2026-12-18

### Added in 0.9.0

- Add a dashboard `Best Price` column and optional CSV export with
  `--include-best-price`.

### Changed in 0.9.0

- Prefer `--profile` for Steam profile input while retaining `--profile-url` as
  an alias.
- Report the saved CSV path when the dashboard fails to start.
- Log the pip version used by release checks and builds.

## [0.8.0] - 2026-12-14

### Added in 0.8.0

- Support source installations and GUI tests on Windows, Linux, and macOS.
- Run the CLI without Tkinter or a graphical display in `--no-gui` mode.

### Changed in 0.8.0

- Configure Python quality and GUI tests on Windows, Linux, and macOS, and gate
  Windows releases on their own GUI tests.
- Collect Tk package version metadata for Windows release SBOMs without
  opening a window.
- Update pip in CI and release environments before installing and auditing
  dependencies.
- Use Python-level pytest output capture to avoid intermittent Windows Tk
  initialization errors with file-descriptor capture.

### Fixed in 0.8.0

- Preserve the matching price and warn when the product availability request
  fails with an HTTP, network, or response decoding error; TLS errors abort.
- Preserve required request parameters across redirects, rejecting conflicting
  redirect queries.
- Deduplicate wishlist entries by Steam App ID instead of game title.
- Record the full Tk patch version in release SBOMs.
- Cancel pending dashboard scrollbar updates when the window closes.

### Security in 0.8.0

- Escape bidirectional formatting controls in external CLI text.

## [0.7.1] - 2026-12-14

### Security in 0.7.1

- Escape terminal control characters in external CLI text to prevent
  terminal escape-sequence injection without altering exported data.

## [0.7.0] - 2026-12-14

### Changed in 0.7.0

- Raise minimum runtime, build, and development dependency versions to the
  versions used in the current development environment.
- Apply the dark dashboard theme to dropdown lists, scrollbars, and the
  Windows title bar when supported.

### Added in 0.7.0

- Use Rich for CLI scan progress with a spinner, game counts, percentage,
  elapsed time, and estimated time remaining; redirected output uses
  ordinary status lines.
- Show the top 10 discounts with `--no-gui`, choosing the higher available
  Steam or Instant Gaming savings percentage for each game.
- Add a `Steam cheaper` dashboard filter for available, comparable offers.
- Add small, standard, and large dashboard text sizes with matching row
  heights and spacing, keeping the existing sizes as the default.

## [0.6.3] - 2026-12-13

### Security in 0.6.3

- Add GitHub build provenance attestations for the Windows ZIP, SBOM, and
  SHA-256 checksum file.
- Add optional VirusTotal scans of the Windows executable, ZIP, and SBOM.
- Document how to verify release checksums and attestations and explain their
  limitations.

## [0.6.2] - 2026-12-13

### Added in 0.6.2

- Add opt-in Tkinter dashboard integration tests and a manual Windows workflow.

### Fixed in 0.6.2

- Display supported CSV boolean variants consistently with dashboard filters
  and metrics.

## [0.6.1] - 2026-12-13

### Added in 0.6.1

- Allow a running wishlist scan to be cancelled with `Ctrl+C`; an interruption
  before export preserves the existing CSV.
- Add coverage reporting and a 75% minimum to full CI test runs, without
  enforcing the threshold for individual tests.

### Security in 0.6.1

- Restrict release-time license downloads to fixed HTTPS hosts and reject
  redirects.

## [0.6.0] - 2026-12-13

### Added

- Add dependency vulnerability audits to CI and a CycloneDX SBOM to releases,
  including CPython, Tcl/Tk, and bundled package versions.
- Bound external HTTP response sizes and safely follow same-service redirects.
- Limit release-time license downloads to 1 MiB.

### Changed

- Raise minimum dependency versions to include the reviewed security fixes.

### Security

- Limit CI token permissions and pin GitHub Actions to commit SHAs.

## [0.5.0] - 2026-12-12

### Added in 0.5.0

- Check Instant Gaming product availability and display it in the CSV and dashboard.
- Add `--no-gui` to export without opening the dashboard.
- Add an optional PowerShell argument-completion prototype.

### Changed in 0.5.0

- Exclude out-of-stock and unknown Instant Gaming offers from deal comparisons.
- Require the new availability column when opening a CSV; older exports must be regenerated.
- Request the product page for each matching Instant Gaming offer.

## [0.4.0] - 2026-12-10

### Added in 0.4.0

- Warn when most Instant Gaming searches lack recognizable cards, titles, or parseable prices.
- Add a recorded Instant Gaming result fixture for parser regression tests.

### Changed in 0.4.0

- Parse nested Instant Gaming result markup with the standard-library HTML parser.

### Fixed in 0.4.0

- Avoid displaying profile identifiers from network error URLs.
- Declare MIT license metadata using the current package format.
- Fix pytest imports for local release scripts and source modules.
- Use the first parseable price when a matching result contains multiple price elements.
- Normalize supported boolean values consistently in dashboard metrics and filters.
- Accept trailing fields in PyInstaller analysis files.

## [0.3.1] - 2026-12-03

### Added in 0.3.1

- Added the sortable Steam discount percentage to the dashboard.

### Changed in 0.3.1

- Open the dashboard wide enough to show all columns when the screen allows.
- Include Python package license notices based on the executable's build analysis,
  rather than every package installed in the build environment.

## [0.3.0] - 2026-12-01

### Added in 0.3.0

- Dependabot, community and security documentation, and VS Code configurations.
- Automated Windows release packaging with license notices and a checksum.

### Changed in 0.3.0

- Flattened the Python modules directly under `src`; imports using the former
  `steam_prices` package name must be updated.
- Use the working directory for the default CSV in regular package installations.

### Fixed in 0.3.0

- Corrected dashboard handling of prices with thousands separators.
- Translated the remaining Steam ID validation error into English.

## [0.2.0] - 2026-12-01

### Changed in 0.2.0

- Translated the dashboard, command-line messages, documentation, and CSV
  columns into English. CSV files from earlier releases are not compatible.
- Updated the Windows download and included third-party license notices and a
  SHA-256 checksum.

## [0.1.0] - 2026-12-01

### Added in 0.1.0

- Initial Windows release with a standalone EXE and license notices.

[Unreleased]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/compare/v2.0.0...HEAD
[2.0.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v2.0.0
[1.0.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v1.0.0
[0.9.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.9.0
[0.8.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.8.0
[0.7.1]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.7.1
[0.7.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.7.0
[0.6.3]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.6.3
[0.6.2]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.6.2
[0.6.1]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.6.1
[0.6.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.6.0
[0.5.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.5.0
[0.4.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.4.0
[0.3.1]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.3.1
[0.3.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.3.0
[0.2.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.2.0
[0.1.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.1.0
