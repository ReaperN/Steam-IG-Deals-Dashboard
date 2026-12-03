# Changelog

This project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and uses [Semantic Versioning](https://semver.org/).

## Unreleased

## [0.3.1] - 2026-12-03

### Added

- Added the sortable Steam discount percentage to the dashboard.

### Changed

- Open the dashboard wide enough to show all columns when the screen allows.
- Include Python package license notices based on the executable's build analysis,
  rather than every package installed in the build environment.

## [0.3.0] - 2026-12-01

### Added

- Dependabot, community and security documentation, and VS Code configurations.
- Automated Windows release packaging with license notices and a checksum.

### Changed

- Flattened the Python modules directly under `src`; imports using the former
  `steam_prices` package name must be updated.
- Use the working directory for the default CSV in regular package installations.

### Fixed

- Corrected dashboard handling of prices with thousands separators.
- Translated the remaining Steam ID validation error into English.

## [0.2.0] - 2026-12-01

### Changed

- Translated the dashboard, command-line messages, documentation, and CSV
  columns into English. CSV files from earlier releases are not compatible.
- Updated the Windows download and included third-party license notices and a
  SHA-256 checksum.

## [0.1.0] - 2026-12-01

### Added

- Initial Windows release with a standalone EXE and license notices.

[0.3.1]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.3.1
[0.3.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.3.0
[0.2.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.2.0
[0.1.0]: https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/tag/v0.1.0
