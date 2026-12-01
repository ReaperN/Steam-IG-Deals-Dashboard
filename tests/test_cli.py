"""Tests for CLI orchestration and error handling."""

import csv
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from steam_prices import cli


class CliTests(unittest.TestCase):
    def test_handles_redirected_output_with_limited_encoding(self) -> None:
        def scrape_with_unicode(*_args: object, **_kwargs: object) -> Path:
            print("📋 東京")
            return Path("prices.csv")

        for error_mode in ("strict", "surrogateescape"):
            with self.subTest(error_mode=error_mode):
                buffer = io.BytesIO()
                stream = io.TextIOWrapper(buffer, encoding="cp1252", errors=error_mode)
                with (
                    patch.object(cli.sys, "stdout", stream),
                    patch.object(cli, "scrape_prices", side_effect=scrape_with_unicode),
                    patch.object(cli, "launch_dashboard"),
                ):
                    cli.main(["--profile-url", "example"])
                    stream.flush()
                    self.assertIn(b"\\U0001f4cb", buffer.getvalue())
                    self.assertIn(b"\\u6771\\u4eac", buffer.getvalue())
                stream.close()

    def test_opens_dashboard_after_successful_scrape(self) -> None:
        output_path = Path("steam_prices.csv")
        with (
            patch.object(cli, "scrape_prices", return_value=output_path) as scrape,
            patch.object(cli, "launch_dashboard") as launch_dashboard,
        ):
            cli.main(["--profile-url", "https://steamcommunity.com/id/example/"])

        scrape.assert_called_once_with(
            "https://steamcommunity.com/id/example/",
            cli.DEFAULT_OUTPUT_PATH,
            country_code="DE",
            currency="EUR",
        )
        launch_dashboard.assert_called_once_with(output_path)

    def test_passes_normalized_region_and_currency_to_scraper(self) -> None:
        output_path = Path("steam_prices.csv")
        with (
            patch.object(cli, "scrape_prices", return_value=output_path) as scrape,
            patch.object(cli, "launch_dashboard"),
        ):
            cli.main(
                ["--profile-url", "example", "--country", "us", "--currency", "usd"]
            )
        scrape.assert_called_once_with(
            "example", cli.DEFAULT_OUTPUT_PATH, country_code="US", currency="USD"
        )

    def test_scrape_uses_region_and_currency_through_export(self) -> None:
        rows = [
            {
                "Game Name": "Example",
                "Steam Price": "$20.00",
                "Original Steam Price": "$25.00",
            }
        ]
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(cli, "extract_wishlist_rows", return_value=rows) as wishlist,
            patch.object(cli, "get_price", return_value="$15.00") as get_price,
            patch.object(cli.time, "sleep"),
        ):
            output_path = Path(directory) / "prices.csv"
            cli.scrape_prices("example", output_path, country_code="US", currency="USD")
            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))

        self.assertEqual(wishlist.call_args.kwargs["country_code"], "US")
        self.assertEqual(get_price.call_args.kwargs["currency"], "USD")
        self.assertEqual(row["Ersparnis absolut"], "10.00 USD")

    def test_incompatible_steam_currency_fails_before_store_requests(self) -> None:
        rows = [
            {"Game Name": "Example", "Steam Price": "$20", "Original Steam Price": ""}
        ]
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(cli, "extract_wishlist_rows", return_value=rows),
            patch.object(cli, "get_price") as get_price,
        ):
            output_path = Path(directory) / "prices.csv"
            output_path.write_text("existing", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Währung"):
                cli.scrape_prices(
                    "example", output_path, country_code="US", currency="EUR"
                )
            self.assertEqual(output_path.read_text(encoding="utf-8"), "existing")
            get_price.assert_not_called()

    def test_does_not_open_dashboard_when_scrape_fails(self) -> None:
        with (
            patch.object(cli, "scrape_prices", side_effect=RuntimeError("failed")),
            patch.object(cli, "launch_dashboard") as launch_dashboard,
            self.assertRaises(SystemExit),
        ):
            cli.main(["--profile-url", "https://steamcommunity.com/id/example/"])

        launch_dashboard.assert_not_called()

    def test_reports_invalid_wishlist_response_type(self) -> None:
        with (
            patch.object(
                cli,
                "scrape_prices",
                side_effect=TypeError("invalid wishlist response"),
            ),
            patch.object(cli, "launch_dashboard") as launch_dashboard,
            patch.object(cli.sys, "stderr", new=io.StringIO()) as error_output,
            self.assertRaises(SystemExit) as exit_context,
        ):
            cli.main(["--profile-url", "NAME"])

        self.assertEqual(exit_context.exception.code, 1)
        self.assertIn("invalid wishlist response", error_output.getvalue())
        launch_dashboard.assert_not_called()

    def test_waits_before_closing_console_on_frozen_error(self) -> None:
        with (
            patch.object(cli.sys, "frozen", True, create=True),
            patch("builtins.input") as input_prompt,
            self.assertRaises(SystemExit),
        ):
            cli.main(["--profile-url", "https://example.com/"])

        input_prompt.assert_called_once_with(
            "Drücke Enter, um das Fenster zu schließen..."
        )


if __name__ == "__main__":
    unittest.main()
