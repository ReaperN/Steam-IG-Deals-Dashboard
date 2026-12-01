"""Tests for changelog-based release notes."""

import unittest

from scripts.release_notes import extract_release_notes


class ReleaseNotesTests(unittest.TestCase):
    def test_extracts_only_the_requested_dated_release(self) -> None:
        changelog = (
            "# Changelog\n\n"
            "## Unreleased\n\n### Added\n\n- Future change\n\n"
            "## [1.2.0] - 2026-12-01\n\n"
            "### Added\n\n- Feature\n\n### Fixed\n\n- Bug\n\n"
            "## [1.1.0] - 2026-11-30\n\n### Changed\n\n- Older change\n\n"
            "[1.2.0]: https://example.com/v1.2.0\n"
        )
        self.assertEqual(
            extract_release_notes(changelog, "v1.2.0"),
            "### Added\n\n- Feature\n\n### Fixed\n\n- Bug\n",
        )
        self.assertEqual(
            extract_release_notes(changelog, "v1.1.0"),
            "### Changed\n\n- Older change\n",
        )

    def test_rejects_missing_ambiguous_or_empty_release(self) -> None:
        for changelog in (
            "## [1.2.0] - 2026-12-01\n\n- Wrong version\n",
            "## [1.1.0] - 2026-11-30\n\n- First\n"
            "## [1.1.0] - 2026-11-30\n\n- Duplicate\n",
            "## [1.1.0] - 2026-11-30\n\n### Fixed\n",
            "## [1.1.0]\n\n- Missing date\n",
        ):
            with self.subTest(changelog=changelog):
                with self.assertRaises(ValueError):
                    extract_release_notes(changelog, "v1.1.0")

    def test_preserves_referenced_link_definitions(self) -> None:
        changelog = (
            "## [1.1.0] - 2026-11-30\n\n"
            "### Added\n\n- See the [guide][docs].\n\n"
            "[docs]: https://example.com/guide\n"
            "[1.1.0]: https://example.com/v1.1.0\n"
        )
        self.assertEqual(
            extract_release_notes(changelog, "v1.1.0"),
            "### Added\n\n- See the [guide][docs].\n\n"
            "[docs]: https://example.com/guide\n",
        )
