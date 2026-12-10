# Threat Model

## Scope and Assets

This model covers local source and Windows EXE runs, external price requests,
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

## Main Risks and Existing Controls

| Risk | Existing control or guidance |
| --- | --- |
| Personal wishlist data is exposed | CSV files are ignored by Git; review them before sharing. The services receive the profile identifier or game titles and the connecting IP address. |
| Profile identifiers appear in network error messages | The CLI reports network errors without printing request URLs or exception details. |
| External responses are malformed or use an unexpected currency | The application validates the response structures and price formats it uses and reports errors instead of exporting a misleading comparison. |
| Instant Gaming markup changes hide available offers | A captured result fixture tests the known card structure, and the CLI warns when most searches lack recognizable cards, titles, or parseable prices. Smaller or partial layout changes may still go undetected; review `Not found` results when unexpected. |
| Exported external text becomes a spreadsheet formula | Text and price fields with formula prefixes are escaped during CSV export. Treat CSV files as untrusted when opening them in other programs. |
| A failed export damages a previous result | The export is written to a temporary file before replacing the destination. A successful export still replaces an existing file at that path. |
| Dependencies or CI actions change | Dependabot is configured to propose updates; CI runs syntax, formatting, lint, type, and test checks. Review updates before merging. |
| A download is modified or corrupted | Obtain releases from the project and compare the ZIP with its published SHA-256 checksum. The checksum alone does not establish authenticity if both the ZIP and checksum are replaced. |

## Remaining Limitations

- CSV files are not encrypted; their protection depends on the local filesystem.
- The Windows EXE is unsigned. A checksum does not provide a digital signature.
- External services can change or return incorrect but plausible data; prices,
  matches, activation restrictions, and fees should be checked before purchase.
- Importing an external CSV does not make its contents trustworthy. The export
  protections do not sanitize arbitrary files opened in the dashboard.
- CI and dependency checks cannot rule out every vulnerability, and a
  compromised local machine or upstream service is outside this tool's control.

See [SECURITY.md](SECURITY.md) for vulnerability reporting.
