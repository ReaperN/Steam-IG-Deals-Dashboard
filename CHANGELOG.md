# Changelog

This project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and uses [Semantic Versioning](https://semver.org/).

## Unreleased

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

[Unreleased]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/compare/v0.4.0...HEAD
[0.4.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.4.0
[0.3.1]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.3.1
[0.3.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.3.0
[0.2.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.2.0
[0.1.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.1.0
