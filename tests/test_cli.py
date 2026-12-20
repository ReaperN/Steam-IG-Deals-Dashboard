"""Tests for CLI orchestration and error handling."""

import csv
import io
import os
import re
import subprocess
import sys
import tempfile
import tkinter
import traceback
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import requests
from rich.console import Console

from steam_deal_dashboard import cli, csv_export, dashboard
from steam_deal_dashboard.pricing import InstantGamingOffer, SearchHtmlInspection


class CliTests(unittest.TestCase):
    def test_cli_can_scan_and_summarize_without_tkinter(self) -> None:
        code = """
import builtins
import sys
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
original_import = builtins.__import__
def import_without_tk(name, *args, **kwargs):
    if name == 'tkinter' or name == '_tkinter' or name.startswith('tkinter.'):
        raise ModuleNotFoundError('Tk is unavailable', name=name)
    return original_import(name, *args, **kwargs)
builtins.__import__ = import_without_tk
from steam_deal_dashboard import cli
from steam_deal_dashboard.pricing import InstantGamingOffer
rows = [{'Game Name': 'Example', 'Steam Price': 'Free', 'Original Steam Price': ''}]
with (
    patch.object(cli, 'extract_wishlist_rows', return_value=rows),
    patch.object(cli, 'get_offer', return_value=InstantGamingOffer(None, 'Not found')),
    patch.object(cli.time, 'sleep'),
):
    cli.main(['--profile-url', 'example', '--output', sys.argv[2], *sys.argv[3:]])
"""
        source = str(Path(__file__).resolve().parents[1] / "src")
        with tempfile.TemporaryDirectory() as directory:
            for arguments, expected_code in ((["--no-gui"], 0), ([], 1)):
                with self.subTest(arguments=arguments):
                    filename = "no-gui.csv" if arguments else "dashboard.csv"
                    path = str(Path(directory) / filename)
                    expected_path = str(Path(path).resolve())
                    completed = subprocess.run(
                        [sys.executable, "-c", code, source, path, *arguments],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        env={**os.environ, "PYTHONUTF8": "1"},
                        check=False,
                    )
                    self.assertEqual(
                        completed.returncode, expected_code, completed.stderr
                    )
                    if arguments:
                        self.assertIn("1 games scanned", completed.stdout)
                    else:
                        self.assertIn(
                            "requires a Python installation with Tkinter",
                            completed.stderr,
                        )
                        self.assertIn(
                            f"CSV was saved to: {expected_path}", completed.stderr
                        )
                        self.assertTrue(Path(path).is_file())

    def test_dashboard_display_failure_has_actionable_error(self) -> None:
        with (
            patch.object(cli, "scrape_prices", return_value=Path("prices.csv")),
            patch.object(
                dashboard, "PriceDashboard", side_effect=tkinter.TclError("no display")
            ),
            patch.object(cli.sys, "stderr", new=io.StringIO()) as errors,
            self.assertRaises(SystemExit) as failure,
        ):
            cli.main(["--profile-url", "example"])
        self.assertEqual(failure.exception.code, 1)
        self.assertIn("graphical display", errors.getvalue())
        self.assertIn("--no-gui", errors.getvalue())
        self.assertIn("CSV was saved to: prices.csv", errors.getvalue())

    def test_external_title_cannot_inject_terminal_controls_during_scan(self) -> None:
        title = "Hades 🎮 \x1b]52;c;aGVsbG8=\x07\x9b2J\nSpoof"
        rows = [{"Game Name": title, "Steam Price": "20€", "Original Steam Price": ""}]
        for interactive in (False, True):
            with (
                self.subTest(interactive=interactive),
                tempfile.TemporaryDirectory() as d,
            ):
                output, errors = io.StringIO(), io.StringIO()
                console = Console(
                    file=output,
                    force_terminal=interactive,
                    width=200,
                    legacy_windows=False,
                    markup=False,
                    highlight=False,
                )
                error_console = Console(file=errors, width=200)
                with (
                    patch.object(
                        cli,
                        "_console",
                        side_effect=lambda *, stderr=False: (
                            error_console if stderr else console
                        ),
                    ),
                    patch.object(cli, "extract_wishlist_rows", return_value=rows),
                    patch.object(
                        cli,
                        "get_offer",
                        return_value=InstantGamingOffer("15€", "Unknown"),
                    ) as get_offer,
                    patch.object(cli.time, "sleep"),
                ):
                    path = Path(d) / "prices.csv"
                    cli.scrape_prices("example", path)
                get_offer.assert_called_once()
                self.assertEqual(get_offer.call_args.args[0], title)
                with path.open(encoding="utf-8-sig", newline="") as handle:
                    self.assertEqual(next(csv.DictReader(handle))["Game Name"], title)
                for stream in (output.getvalue(), errors.getvalue()):
                    self.assertNotIn("\x1b]52;", stream)
                    self.assertNotIn("\x07", stream)
                    self.assertNotIn("\x9b", stream)
                    self.assertIn("Hades 🎮", stream)
                    self.assertIn(r"\x1b]52;c;aGVsbG8=\x07\x9b2J\x0aSpoof", stream)

    def test_cli_summary_escapes_control_sequences_from_csv(self) -> None:
        title = "Game \x1b]52;c;aGVsbG8=\x07"
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            csv_export.write_prices_to_csv(
                [(title, "10€", "15€", "20€", "In stock")], path
            )
            with path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))
            for field in ("Steam Price", "Instant Gaming Price", "Steam Savings"):
                row[field] += " \x1b]52;c;aGVsbG8=\x07"
            with path.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(row))
                writer.writeheader()
                writer.writerow(row)
            with patch.object(
                cli, "_console", return_value=Console(file=output, width=250)
            ):
                cli.show_cli_summary(path)
        self.assertNotIn("\x1b]52;", output.getvalue())
        self.assertNotIn("\x07", output.getvalue())
        self.assertEqual(output.getvalue().count(r"\x1b]52;c;aGVsbG8=\x07"), 4)

    def test_cli_error_escapes_external_control_characters(self) -> None:
        errors = io.StringIO()
        controls = "".join(map(chr, [*range(32), *range(127, 160)]))
        escaped = "".join(f"\\x{ord(char):02x}" for char in controls)
        with (
            patch.object(
                cli, "scrape_prices", side_effect=ValueError(f"Bad 🎮 {controls} café")
            ),
            patch.object(cli.sys, "stderr", errors),
            self.assertRaises(SystemExit),
        ):
            cli.main(["--profile-url", "example"])
        self.assertNotIn("\x1b", errors.getvalue())
        self.assertIn(f"Bad 🎮 {escaped} café", errors.getvalue())

    def test_terminal_escapes_bidi_controls_without_changing_normal_unicode(
        self,
    ) -> None:
        controls = "".join(
            map(
                chr,
                (
                    0x061C,
                    0x200E,
                    0x200F,
                    *range(0x202A, 0x202F),
                    *range(0x2066, 0x206A),
                ),
            )
        )
        escaped = "".join(f"\\u{ord(char):04x}" for char in controls)
        title = f"עברית 👩\u200d💻 {controls} café"
        rows = [{"Game Name": title, "Steam Price": "20€", "Original Steam Price": ""}]
        output = io.StringIO()
        errors = io.StringIO()
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(cli, "extract_wishlist_rows", return_value=rows),
            patch.object(
                cli, "get_offer", return_value=InstantGamingOffer("15€", "Unknown")
            ),
            patch.object(cli.time, "sleep"),
            patch.object(cli.sys, "stdout", output),
            patch.object(cli.sys, "stderr", errors),
        ):
            path = Path(directory) / "prices.csv"
            cli.scrape_prices("example", path)
            with path.open(encoding="utf-8-sig", newline="") as handle:
                self.assertEqual(next(csv.DictReader(handle))["Game Name"], title)

        for text in (output.getvalue(), errors.getvalue()):
            self.assertIn(f"עברית 👩\u200d💻 {escaped} café", text)
            for char in controls:
                self.assertNotIn(char, text)

    def test_scan_progress_in_redirected_output_counts_completed_games(self) -> None:
        rows = [
            {"Game Name": game, "Steam Price": "20€", "Original Steam Price": ""}
            for game in ("First", "Second")
        ]
        output = io.StringIO()
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(cli, "extract_wishlist_rows", return_value=rows),
            patch.object(
                cli,
                "get_offer",
                side_effect=[
                    InstantGamingOffer("15€", "In stock"),
                    InstantGamingOffer(None, "Not found"),
                ],
            ),
            patch.object(cli.time, "sleep"),
            patch.object(cli.time, "monotonic", side_effect=[10, 12, 15]),
            patch.object(cli.sys, "stdout", output),
        ):
            cli.scrape_prices("example", Path(directory) / "prices.csv")

        text = output.getvalue()
        self.assertIn("1/2 games | 50% | 2s | First: 15€ (In stock)", text)
        self.assertIn("2/2 games | 100% | 5s | Second: ❌ Not found", text)
        self.assertNotIn("\r", text)
        self.assertNotIn("[####################]", text)

    def test_terminal_scan_progress_reaches_full_bar_before_export_message(
        self,
    ) -> None:
        output = io.StringIO()
        rows = [
            {"Game Name": "Example", "Steam Price": "20€", "Original Steam Price": ""}
        ]
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(
                cli,
                "_console",
                return_value=Console(
                    file=output, force_terminal=True, width=120, legacy_windows=False
                ),
            ),
            patch.object(cli, "extract_wishlist_rows", return_value=rows),
            patch.object(
                cli, "get_offer", return_value=InstantGamingOffer("15€", "In stock")
            ),
            patch.object(cli.time, "sleep"),
        ):
            cli.scrape_prices("example", Path(directory) / "prices.csv")
        text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", output.getvalue())
        self.assertIn("0%", text)
        self.assertIn("100%", text)
        self.assertIn("1/1", text)
        self.assertIn("Example: 15€ (In stock)", text)
        self.assertLess(text.index("100%"), text.index("CSV saved"))
        self.assertIn("\x1b[", output.getvalue())

    def test_failed_terminal_scan_ends_progress_line_and_preserves_csv(self) -> None:
        rows = [
            {"Game Name": "Example", "Steam Price": "20€", "Original Steam Price": ""}
        ]
        output = io.StringIO()
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(
                cli,
                "_console",
                return_value=Console(
                    file=output, force_terminal=True, width=120, legacy_windows=False
                ),
            ),
            patch.object(cli, "extract_wishlist_rows", return_value=rows),
            patch.object(cli, "get_offer", side_effect=requests.ConnectionError),
        ):
            path = Path(directory) / "prices.csv"
            path.write_text("existing\n", encoding="utf-8")
            with self.assertRaises(requests.ConnectionError):
                cli.scrape_prices("example", path)
            self.assertEqual(path.read_text(encoding="utf-8"), "existing\n")
        text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", output.getvalue())
        self.assertTrue(text.endswith("\n"))
        self.assertNotIn("100%", output.getvalue())

    def test_terminal_warning_stays_on_stderr_without_breaking_progress(self) -> None:
        output = io.StringIO()
        errors = io.StringIO()
        rows = [
            {"Game Name": "Example", "Steam Price": "20€", "Original Steam Price": ""}
        ]
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(
                cli,
                "_console",
                side_effect=[
                    Console(
                        file=output,
                        force_terminal=True,
                        width=120,
                        legacy_windows=False,
                    ),
                    Console(file=errors, width=120),
                ],
            ),
            patch.object(cli, "extract_wishlist_rows", return_value=rows),
            patch.object(
                cli, "get_offer", return_value=InstantGamingOffer("15€", "Unknown")
            ),
            patch.object(cli.time, "sleep"),
        ):
            cli.scrape_prices("example", Path(directory) / "prices.csv")
        self.assertEqual(errors.getvalue().count("Could not determine"), 1)
        self.assertNotIn("Could not determine", output.getvalue())
        self.assertIn("100%", output.getvalue())
        self.assertIn("CSV saved", output.getvalue())

    def test_product_page_failure_warns_and_exports_all_prices(self) -> None:
        def response(status: int, text: str) -> Mock:
            mocked = Mock(status_code=status, headers={}, encoding="utf-8")
            mocked.iter_content.return_value = [text.encode("utf-8")]
            return mocked

        rows = [
            {"Game Name": game, "Steam Price": "20€", "Original Steam Price": ""}
            for game in ("First", "Second")
        ]
        session = Mock()
        session.get.side_effect = [
            response(
                200,
                '<article class="item"><a href="/first-steam/"></a>'
                '<span class="title">First (Steam)</span>'
                '<div class="price">15€</div></article>',
            ),
            response(429, "rate limited"),
            response(
                200,
                '<article class="item"><a href="/second-steam/"></a>'
                '<span class="title">Second (Steam)</span>'
                '<div class="price">10€</div></article>',
            ),
            response(
                200,
                '<meta itemprop="availability" content="https://schema.org/InStock">',
            ),
        ]
        session_context = MagicMock()
        session_context.__enter__.return_value = session
        errors = io.StringIO()
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(cli, "extract_wishlist_rows", return_value=rows),
            patch.object(cli.requests, "Session", return_value=session_context),
            patch.object(cli.time, "sleep"),
            patch.object(cli.sys, "stderr", errors),
        ):
            path = Path(directory) / "prices.csv"
            cli.scrape_prices("example", path)
            with path.open(encoding="utf-8-sig", newline="") as handle:
                exported = list(csv.DictReader(handle))

        self.assertEqual(len(exported), 2)
        self.assertEqual(exported[0]["Instant Gaming Price"], "15€")
        self.assertEqual(exported[0]["Instant Gaming Availability"], "Unknown")
        self.assertEqual(exported[1]["Instant Gaming Price"], "10€")
        self.assertEqual(exported[1]["Instant Gaming Availability"], "In stock")
        self.assertIn(
            "Could not determine Instant Gaming availability for First",
            errors.getvalue(),
        )

    def test_summary_ranks_best_shop_percentage_and_excludes_unavailable_ig(
        self,
    ) -> None:
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            csv_export.write_prices_to_csv(
                [
                    ("Steam winner", "10€", "15€", "100€", "In stock"),
                    ("IG winner", "90€", "20€", "100€", "In stock"),
                    ("Steam only", "40€", "Not found", "100€", "Not found"),
                    ("Out of stock", "50€", "1€", "100€", "Out of stock"),
                    ("Unknown", "70€", "1€", "100€", "Unknown"),
                    ("Equal", "80€", "80€", "100€", "In stock"),
                    ("No discount", "100€", "100€", "100€", "In stock"),
                    ("Zero baseline", "Free", "5€", "Free", "In stock"),
                ],
                path,
            )
            with patch.object(
                cli, "_console", return_value=Console(file=output, width=150)
            ):
                cli.show_cli_summary(path)
        text = output.getvalue()
        self.assertIn("8 games scanned · 6 games with a discount", text)
        self.assertLess(text.index("Steam winner"), text.index("IG winner"))
        self.assertLess(text.index("IG winner"), text.index("Steam only"))
        steam_line = next(line for line in text.splitlines() if "Steam winner" in line)
        ig_line = next(line for line in text.splitlines() if "IG winner" in line)
        self.assertIn("90.0%", steam_line)
        self.assertIn("90.00€", steam_line)
        self.assertIn("Steam", steam_line)
        self.assertIn("80.0%", ig_line)
        self.assertIn("80.00€", ig_line)
        self.assertIn("Instant Gaming", ig_line)
        for game, expected in (
            ("Out of stock", "50.0%"),
            ("Unknown", "30.0%"),
            ("Equal", "20.0%"),
        ):
            line = next(line for line in text.splitlines() if game in line)
            self.assertIn(expected, line)
            self.assertIn("Steam", line)
        self.assertNotIn("No discount", text)
        self.assertNotIn("Zero baseline", text)
        self.assertNotIn("\x1b", text)

    def test_summary_limits_to_ten_games_and_preserves_literal_rich_markup(
        self,
    ) -> None:
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            csv_export.write_prices_to_csv(
                [
                    (f"Game {index:02}", f"{index + 1}€", "Not found", "100€")
                    for index in range(11)
                ]
                + [("[red]literal[/red]", "Free", "Not found", "100€")],
                path,
            )
            with patch.object(
                cli, "_console", return_value=Console(file=output, width=150)
            ):
                cli.show_cli_summary(path)
        text = output.getvalue()
        self.assertIn("12 games scanned · 12 games with a discount", text)
        self.assertIn("[red]literal[/red]", text)
        self.assertIn("100.0%", text)
        self.assertIn("Game 08", text)
        self.assertNotIn("Game 09", text)
        self.assertNotIn("Game 10", text)

    def test_summary_without_discounts_reports_empty_result_explicitly(self) -> None:
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            csv_export.write_prices_to_csv([("Missing", "20€", "Not found", "")], path)
            with patch.object(cli.sys, "stdout", output):
                cli.show_cli_summary(path)
        self.assertIn("1 games scanned · 0 games with a discount", output.getvalue())
        self.assertIn("No positive discounts", output.getvalue())
        self.assertNotIn("Top 10", output.getvalue())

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
            installed_module = (
                root / "site-packages" / "steam_deal_dashboard" / "csv_export.py"
            )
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
            patch.object(cli, "show_cli_summary") as summary,
        ):
            cli.main(["--profile", "https://steamcommunity.com/id/example/"])

        scrape.assert_called_once_with(
            "https://steamcommunity.com/id/example/",
            cli.DEFAULT_OUTPUT_PATH,
            country_code="DE",
            currency="EUR",
        )
        launch_dashboard.assert_called_once_with(output_path)
        summary.assert_not_called()

    def test_no_gui_scans_without_opening_dashboard(self) -> None:
        output_path = Path("prices.csv")
        with (
            patch.object(cli, "scrape_prices", return_value=output_path) as scrape,
            patch.object(cli, "launch_dashboard") as launch_dashboard,
            patch.object(cli, "show_cli_summary") as summary,
        ):
            cli.main(["--profile-url", "example", "--no-gui"])

        scrape.assert_called_once_with(
            "example", cli.DEFAULT_OUTPUT_PATH, country_code="DE", currency="EUR"
        )
        launch_dashboard.assert_not_called()
        summary.assert_called_once_with(output_path)

    def test_include_best_enables_both_exports_without_changing_dashboard(self) -> None:
        for no_gui in (False, True):
            with self.subTest(no_gui=no_gui):
                output_path = Path("prices.csv")
                with (
                    patch.object(
                        cli, "scrape_prices", return_value=output_path
                    ) as scrape,
                    patch.object(cli, "launch_dashboard") as launch,
                    patch.object(cli, "show_cli_summary") as summary,
                ):
                    args = ["--profile", "example", "--include-best"]
                    if no_gui:
                        args.append("--no-gui")
                    cli.main(args)
                scrape.assert_called_once_with(
                    "example",
                    cli.DEFAULT_OUTPUT_PATH,
                    country_code="DE",
                    currency="EUR",
                    include_best_price=True,
                    include_best_discount=True,
                )
                if no_gui:
                    launch.assert_not_called()
                    summary.assert_called_once_with(output_path)
                else:
                    launch.assert_called_once_with(output_path)
                    summary.assert_not_called()

    def test_rejects_replaced_include_best_price_option(self) -> None:
        with self.assertRaises(SystemExit) as exc:
            cli.main(["--profile", "example", "--include-best-price"])
        self.assertEqual(exc.exception.code, 2)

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
            cli.scrape_prices(
                "example",
                output_path,
                country_code="US",
                currency="USD",
                include_best_price=True,
                include_best_discount=True,
            )
            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))

        self.assertEqual(wishlist.call_args.kwargs["country_code"], "US")
        self.assertEqual(get_price.call_args.kwargs["currency"], "USD")
        self.assertEqual(row["Overall Savings"], "10.00 USD")
        self.assertEqual(row["Best Price"], "$15.00 · IG")
        self.assertEqual(row["Best Discount"], "40.00%")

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
            patch.object(cli.sys, "stderr", new=io.StringIO()) as errors,
            self.assertRaises(SystemExit),
        ):
            cli.main(["--profile-url", "https://steamcommunity.com/id/example/"])

        launch_dashboard.assert_not_called()
        self.assertNotIn("CSV was saved to:", errors.getvalue())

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
                requests.exceptions.SSLError(f"TLS failed: {url}"),
                "TLS connection or certificate error",
            ),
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
            patch("steam_deal_dashboard.wishlist.requests.Session") as session,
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
