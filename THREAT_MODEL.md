# Threat Model

## Scope and Assets

This model covers source runs on Windows, Linux, and macOS, Windows EXE runs, external price requests,
CSV export and import, and the project's dependencies and CI. The assets are
the user's wishlist and profile identifier, generated CSV files, the local
environment, and release artifacts. The application does not require a Steam
API key.

## Trust Boundaries

- The user's machine and filesystem execute the program and store CSV files.
- Steam Wishlist Calculator and Instant Gaming are external services; their
  responses and the data they receive cross a network boundary.
- A CSV opened in the dashboard may come from outside the application.
- Python dependencies, GitHub Actions, and release downloads come from
  separate distribution sources.

## Assumptions

- The tool is used locally by one user, interactively or through the CLI,
  and does not handle authentication credentials.
- External services may return malformed or unexpectedly large responses.
- A local attacker who can modify the project environment, executable, or
  imported files is outside the protection provided by this application.

## Main Risks and Existing Controls

| Risk | Existing control or guidance |
| --- | --- |
| Personal wishlist data is exposed | CSV files are ignored by Git; review them before sharing. The services receive the profile identifier or game titles and the connecting IP address. |
| Profile identifiers appear in network error messages | The CLI reports network errors without printing request URLs or exception details. |
| External responses are malformed, oversized, or use an unexpected currency | HTTP responses are streamed with a 10 MiB per-response limit, and only HTTPS redirects to the configured service hosts are followed. Redirects retain required request parameters or are rejected if their query changes them. TLS errors abort the scan. The application validates response structures and price formats and reports errors instead of exporting a misleading comparison. |
| Instant Gaming markup changes hide available offers | A captured result fixture tests the known card structure, and the CLI warns when most searches lack recognizable cards, titles, or parseable prices. Smaller or partial layout changes may still go undetected; review `Not found` results when unexpected. |
| Exported external text becomes a spreadsheet formula | Text and price fields with formula prefixes are escaped during CSV export. Treat CSV files as untrusted when opening them in other programs. |
| External text manipulates terminal output | CLI output escapes terminal control characters and bidirectional formatting controls while keeping the exported data unchanged. |
| A failed export damages a previous result | The export is written to a temporary file before replacing the destination. A successful export still replaces an existing file at that path. |
| Dependencies or CI actions change | Runtime and build dependencies have minimum versions covering the reviewed fixes, CI runs `pip-audit`, GitHub Actions are pinned to commit SHAs, and the CI token is limited to repository contents read access. Review dependency and action updates before merging. |
| A build-time license download is unexpectedly large or redirected to an untrusted host | The release packager allows only fixed HTTPS license hosts, rejects redirects, and limits each downloaded license file to 1 MiB. |
| A download is modified or corrupted | Obtain releases from the project and compare the ZIP with its published SHA-256 checksum. The checksum alone does not establish authenticity if both the ZIP and checksum are replaced. |
| A release asset is falsely attributed to the project build | GitHub Actions creates artifact attestations for the ZIP, SBOM, and checksum file. Verify the downloaded ZIP with `gh attestation verify` when GitHub CLI is available. |
| A release contains a recognized or newly uploaded malicious file | When a repository-maintainer secret is configured, releases are submitted to VirusTotal and report links are retained in the workflow summary. VirusTotal is an advisory scan and cannot replace provenance or local analysis. |

## Remaining Limitations

- CSV files are not encrypted; their protection depends on the local filesystem.
- The Windows EXE is unsigned. A checksum does not provide a digital signature.
- Release builds resolve dependencies from minimum-version requirements rather
  than a complete lock file. CI audits the resolved build environment, and each
  release includes a CycloneDX SBOM for CPython, Tcl/Tk, and the detected Python
  packages included in the executable. Download the [latest SBOM](https://github.com/ReaperN/Steam-IG-Deals-Dashboard/releases/latest/download/SBOM.cdx.json).
- External services can change or return incorrect but plausible data; prices,
  matches, activation restrictions, and fees should be checked before purchase.
- Importing an external CSV does not make its contents trustworthy. The export
  protections do not sanitize arbitrary files opened in the dashboard.
- CI and dependency checks cannot rule out every vulnerability, and a
  compromised local machine or upstream service is outside this tool's control.

See [SECURITY.md](SECURITY.md) for vulnerability reporting.
