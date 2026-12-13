"""Tests for CLI orchestration and error handling."""

import csv
import io
import tempfile
import traceback
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import Mock, patch

import requests

import cli
import csv_export
import dashboard
from pricing import InstantGamingOffer, SearchHtmlInspection


class CliTests(unittest.TestCase):
    def test_cancellation_preserves_existing_csv(self) -> None:
        rows = [
            {"Game Name": "Example", "Steam Price": "20€", "Original Steam Price": ""}
        ]
        cancellation_states = iter((False, False, False, True))
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "prices.csv"
            output_path.write_text("existing csv\n", encoding="utf-8")
            with (
                patch.object(cli, "extract_wishlist_rows", return_value=rows),
                patch.object(
                    cli,
                    "get_offer",
                    return_value=InstantGamingOffer("15€", "In stock"),
                ) as get_offer,
                patch.object(cli.time, "sleep"),
                self.assertRaises(cli.ScrapeCancelled),
            ):
                cli.scrape_prices(
                    "example",
                    output_path,
                    cancellation_callback=lambda: next(cancellation_states),
                )

            self.assertEqual(output_path.read_text(encoding="utf-8"), "existing csv\n")
            get_offer.assert_called_once()

    def test_keyboard_interrupt_warns_and_exits_cancellably(self) -> None:
        with (
            patch.object(cli, "scrape_prices", side_effect=KeyboardInterrupt),
            patch.object(cli.sys, "stderr", new=io.StringIO()) as error_output,
            self.assertRaises(SystemExit) as exit_context,
        ):
            cli.main(["--profile-url", "example"])

        self.assertEqual(exit_context.exception.code, 130)
        self.assertIn("CSV may already have been saved", error_output.getvalue())

    def test_interrupt_after_export_does_not_claim_csv_was_preserved(self) -> None:
        with (
            patch.object(cli, "scrape_prices", return_value=Path("prices.csv")),
            patch.object(cli, "launch_dashboard", side_effect=KeyboardInterrupt),
            patch.object(cli.sys, "stderr", new=io.StringIO()) as error_output,
            self.assertRaises(SystemExit) as exit_context,
        ):
            cli.main(["--profile-url", "example"])

        self.assertEqual(exit_context.exception.code, 130)
        self.assertIn("CSV may already have been saved", error_output.getvalue())

    def test_default_csv_paths_remain_at_project_root(self) -> None:
        expected = Path(__file__).resolve().parents[1] / "steam_prices.csv"
        with (
            patch.object(cli.sys, "frozen", False, create=True),
            patch.object(Path, "cwd", return_value=Path(tempfile.gettempdir())),
        ):
            self.assertEqual(cli.default_output_path(), expected)
        self.assertEqual(dashboard.DEFAULT_CSV, expected)

    def test_installed_default_csv_path_uses_working_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            installed_module = root / "site-packages" / "csv_export.py"
            working_dir = root / "working"
            with (
                patch.object(csv_export.sys, "frozen", False, create=True),
                patch.object(csv_export, "__file__", str(installed_module)),
                patch.object(Path, "cwd", return_value=working_dir),
            ):
                self.assertEqual(
                    cli.default_output_path(), working_dir / "steam_prices.csv"
                )
                self.assertEqual(
                    dashboard.default_csv_path(), working_dir / "steam_prices.csv"
                )

    def test_frozen_default_csv_path_is_next_to_executable(self) -> None:
        executable = Path(tempfile.gettempdir()) / "app" / "SteamDealDashboard.exe"
        with (
            patch.object(csv_export.sys, "frozen", True, create=True),
            patch.object(csv_export.sys, "executable", str(executable)),
        ):
            expected = executable.resolve().parent / "steam_prices.csv"
            self.assertEqual(cli.default_output_path(), expected)
            self.assertEqual(dashboard.default_csv_path(), expected)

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

    def test_no_gui_scans_without_opening_dashboard(self) -> None:
        output_path = Path("prices.csv")
        with (
            patch.object(cli, "scrape_prices", return_value=output_path) as scrape,
            patch.object(cli, "launch_dashboard") as launch_dashboard,
        ):
            cli.main(["--profile-url", "example", "--no-gui"])

        scrape.assert_called_once_with(
            "example", cli.DEFAULT_OUTPUT_PATH, country_code="DE", currency="EUR"
        )
        launch_dashboard.assert_not_called()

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

    def test_explicit_output_overrides_default(self) -> None:
        output_path = Path("custom-prices.csv")
        with (
            patch.object(cli, "scrape_prices", return_value=output_path) as scrape,
            patch.object(cli, "launch_dashboard"),
        ):
            cli.main(["--profile-url", "example", "--output", str(output_path)])
        self.assertEqual(scrape.call_args.args[1], output_path.resolve())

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
            patch.object(
                cli, "get_offer", return_value=InstantGamingOffer("$15.00", "In stock")
            ) as get_price,
            patch.object(cli.time, "sleep"),
        ):
            output_path = Path(directory) / "prices.csv"
            cli.scrape_prices("example", output_path, country_code="US", currency="USD")
            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))

        self.assertEqual(wishlist.call_args.kwargs["country_code"], "US")
        self.assertEqual(get_price.call_args.kwargs["currency"], "USD")
        self.assertEqual(row["Overall Savings"], "10.00 USD")

    def test_scrape_exports_out_of_stock_price_without_treating_it_as_a_deal(
        self,
    ) -> None:
        rows = [
            {
                "Game Name": "Orwell",
                "Steam Price": "8€",
                "Original Steam Price": "10€",
            }
        ]
        session = Mock()
        responses = [
            Mock(
                status_code=200,
                text='<article class="item"><a href="/orwell-steam/"></a>'
                '<span class="title">Orwell (Steam)</span>'
                '<div class="price">0.99€</div></article>',
            ),
            Mock(
                status_code=200,
                text='<meta itemprop="availability" '
                'content="http://schema.org/OutOfStock">',
            ),
        ]
        for response, body in zip(
            responses,
            (
                '<article class="item"><a href="/orwell-steam/"></a>'
                '<span class="title">Orwell (Steam)</span>'
                '<div class="price">0.99€</div></article>',
                '<meta itemprop="availability" content="http://schema.org/OutOfStock">',
            ),
            strict=True,
        ):
            response.encoding = "utf-8"
            response.headers = {"Content-Length": str(len(body.encode("utf-8")))}
            response.iter_content.return_value = [body.encode("utf-8")]
        session.get.side_effect = responses
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(cli, "extract_wishlist_rows", return_value=rows),
            patch.object(cli.requests, "Session") as session_factory,
            patch.object(cli.time, "sleep"),
        ):
            session_factory.return_value.__enter__.return_value = session
            path = Path(directory) / "prices.csv"
            cli.scrape_prices("example", path)
            with path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))
        self.assertEqual(row["Instant Gaming Price"], "0.99€")
        self.assertEqual(row["Instant Gaming Availability"], "Out of stock")
        self.assertEqual(row["IG better"], "")
        self.assertEqual(row["Overall Savings"], "2.00€")

    def test_unknown_availability_warns_and_does_not_count_as_deal(self) -> None:
        rows = [
            {"Game Name": "Example", "Steam Price": "8€", "Original Steam Price": ""}
        ]
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(cli, "extract_wishlist_rows", return_value=rows),
            patch.object(
                cli, "get_offer", return_value=InstantGamingOffer("1€", "Unknown")
            ),
            patch.object(cli.time, "sleep"),
            patch.object(cli.sys, "stderr", new=io.StringIO()) as error_output,
        ):
            path = Path(directory) / "prices.csv"
            cli.scrape_prices("example", path)
            with path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))
        self.assertIn(
            "Could not determine Instant Gaming availability", error_output.getvalue()
        )
        self.assertEqual(row["Instant Gaming Availability"], "Unknown")
        self.assertEqual(row["IG better"], "")

    def test_warns_once_when_most_searches_have_no_result_cards(self) -> None:
        rows = [
            {
                "Game Name": f"Example {index}",
                "Steam Price": "20€",
                "Original Steam Price": "",
            }
            for index in range(3)
        ]

        def empty_search(
            _game: str,
            *,
            inspection_callback: Callable[[SearchHtmlInspection], None] | None = None,
            **_kwargs: object,
        ) -> InstantGamingOffer:
            if inspection_callback is not None:
                inspection_callback(SearchHtmlInspection(None, 0, 0, 0, 0))
            return InstantGamingOffer(None, "Not found")

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(cli, "extract_wishlist_rows", return_value=rows),
            patch.object(cli, "get_offer", side_effect=empty_search),
            patch.object(cli.time, "sleep"),
            patch.object(cli.sys, "stderr", new=io.StringIO()) as error_output,
        ):
            output_path = Path(directory) / "prices.csv"
            cli.scrape_prices("example", output_path)

            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                exported_rows = list(csv.DictReader(handle))

        self.assertIn("page markup may have changed", error_output.getvalue())
        self.assertEqual(len(exported_rows), 3)
        self.assertTrue(
            all(row["Instant Gaming Price"] == "Not found" for row in exported_rows)
        )

    def test_warns_when_matched_products_have_no_price_elements(self) -> None:
        rows = [
            {
                "Game Name": f"Example {index}",
                "Steam Price": "20€",
                "Original Steam Price": "",
            }
            for index in range(3)
        ]

        def missing_price(
            _game: str,
            *,
            inspection_callback: Callable[[SearchHtmlInspection], None] | None = None,
            **_kwargs: object,
        ) -> InstantGamingOffer:
            if inspection_callback is not None:
                inspection_callback(SearchHtmlInspection(None, 1, 1, 1, 0))
            return InstantGamingOffer(None, "Not found")

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(cli, "extract_wishlist_rows", return_value=rows),
            patch.object(cli, "get_offer", side_effect=missing_price),
            patch.object(cli.time, "sleep"),
            patch.object(cli.sys, "stderr", new=io.StringIO()) as error_output,
        ):
            cli.scrape_prices("example", Path(directory) / "prices.csv")

        self.assertIn("no recognizable price element", error_output.getvalue())

    def test_warns_when_matched_products_have_unparseable_prices(self) -> None:
        rows = [
            {
                "Game Name": f"Example {index}",
                "Steam Price": "20€",
                "Original Steam Price": "",
            }
            for index in range(3)
        ]

        def unparseable_price(
            _game: str,
            *,
            inspection_callback: Callable[[SearchHtmlInspection], None] | None = None,
            **_kwargs: object,
        ) -> InstantGamingOffer:
            if inspection_callback is not None:
                inspection_callback(SearchHtmlInspection(None, 1, 1, 1, 1))
            return InstantGamingOffer(None, "Not found")

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(cli, "extract_wishlist_rows", return_value=rows),
            patch.object(cli, "get_offer", side_effect=unparseable_price),
            patch.object(cli.time, "sleep"),
            patch.object(cli.sys, "stderr", new=io.StringIO()) as error_output,
        ):
            cli.scrape_prices("example", Path(directory) / "prices.csv")

        self.assertIn("no parseable prices", error_output.getvalue())

    def test_warns_when_result_cards_have_no_recognizable_titles(self) -> None:
        rows = [
            {
                "Game Name": f"Example {index}",
                "Steam Price": "20€",
                "Original Steam Price": "",
            }
            for index in range(3)
        ]

        def missing_title(
            _game: str,
            *,
            inspection_callback: Callable[[SearchHtmlInspection], None] | None = None,
            **_kwargs: object,
        ) -> InstantGamingOffer:
            if inspection_callback is not None:
                inspection_callback(SearchHtmlInspection(None, 1, 0, 0, 0))
            return InstantGamingOffer(None, "Not found")

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(cli, "extract_wishlist_rows", return_value=rows),
            patch.object(cli, "get_offer", side_effect=missing_title),
            patch.object(cli.time, "sleep"),
            patch.object(cli.sys, "stderr", new=io.StringIO()) as error_output,
        ):
            cli.scrape_prices("example", Path(directory) / "prices.csv")

        self.assertIn("no recognizable title", error_output.getvalue())

    def test_does_not_warn_from_too_few_search_samples(self) -> None:
        rows = [
            {
                "Game Name": f"Example {index}",
                "Steam Price": "20€",
                "Original Steam Price": "",
            }
            for index in range(2)
        ]

        def empty_search(
            _game: str,
            *,
            inspection_callback: Callable[[SearchHtmlInspection], None] | None = None,
            **_kwargs: object,
        ) -> InstantGamingOffer:
            if inspection_callback is not None:
                inspection_callback(SearchHtmlInspection(None, 0, 0, 0, 0))
            return InstantGamingOffer(None, "Not found")

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(cli, "extract_wishlist_rows", return_value=rows),
            patch.object(cli, "get_offer", side_effect=empty_search),
            patch.object(cli.time, "sleep"),
            patch.object(cli.sys, "stderr", new=io.StringIO()) as error_output,
        ):
            cli.scrape_prices("example", Path(directory) / "prices.csv")

        self.assertEqual(error_output.getvalue(), "")

    def test_incompatible_steam_currency_fails_before_store_requests(self) -> None:
        rows = [
            {"Game Name": "Example", "Steam Price": "$20", "Original Steam Price": ""}
        ]
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(cli, "extract_wishlist_rows", return_value=rows),
            patch.object(cli, "get_offer") as get_price,
        ):
            output_path = Path(directory) / "prices.csv"
            output_path.write_text("existing", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "currency"):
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

    def test_network_errors_do_not_expose_profile_identifiers(self) -> None:
        url = (
            "https://www.steamwishlistcalculator.com/api/wishlist"
            "?steamId=76561198012345678&vanityUrl=private-name"
        )
        response = requests.Response()
        response.status_code = 403
        response.url = url
        errors = (
            (
                requests.HTTPError(
                    f"403 Client Error for url: {url}", response=response
                ),
                "HTTP 403",
            ),
            (requests.Timeout(f"Timed out: {url}"), "request timed out"),
            (
                requests.ConnectionError(f"Connection failed: {url}"),
                "connection failed",
            ),
            (requests.RequestException(f"Request failed: {url}"), "request failed"),
        )
        for error, expected in errors:
            with (
                self.subTest(error=type(error).__name__),
                patch.object(cli, "scrape_prices", side_effect=error),
                patch.object(cli, "launch_dashboard") as launch_dashboard,
                patch.object(cli.sys, "stderr", new=io.StringIO()) as error_output,
                self.assertRaises(SystemExit) as exit_context,
            ):
                cli.main(["--profile-url", "private-name"])

            self.assertEqual(exit_context.exception.code, 1)
            output = error_output.getvalue() + "".join(
                traceback.format_exception(exit_context.exception)
            )
            self.assertIn(expected, output)
            self.assertNotIn("76561198012345678", output)
            self.assertNotIn("private-name", output)
            self.assertNotIn(url, output)
            launch_dashboard.assert_not_called()

    def test_wishlist_http_error_does_not_print_request_url(self) -> None:
        response = requests.Response()
        response.status_code = 403
        response.raw = io.BytesIO()
        response.url = (
            "https://www.steamwishlistcalculator.com/api/resolveVanityUrl"
            "?vanityUrl=private-name"
        )
        with (
            patch("wishlist.requests.Session") as session,
            patch.object(cli, "launch_dashboard") as launch_dashboard,
            patch.object(cli.sys, "stderr", new=io.StringIO()) as error_output,
            self.assertRaises(SystemExit) as exit_context,
        ):
            session.return_value.__enter__.return_value.get.return_value = response
            cli.main(["--profile-url", "private-name"])

        self.assertEqual(exit_context.exception.code, 1)
        self.assertIn("HTTP 403", error_output.getvalue())
        self.assertNotIn("private-name", error_output.getvalue())
        launch_dashboard.assert_not_called()

    def test_waits_before_closing_console_on_frozen_error(self) -> None:
        with (
            patch.object(cli.sys, "frozen", True, create=True),
            patch("builtins.input") as input_prompt,
            self.assertRaises(SystemExit),
        ):
            cli.main(["--profile-url", "https://example.com/"])

        input_prompt.assert_called_once_with("Press Enter to close the window...")


if __name__ == "__main__":
    unittest.main()
