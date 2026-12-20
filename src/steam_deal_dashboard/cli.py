"""Command-line workflow for scraping and exporting Steam wishlist prices."""

import argparse
import csv
import io
import os
import re
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import cast

import requests
from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.table import Table
from rich.text import Text

from steam_deal_dashboard.csv_export import (
    default_csv_path,
    parse_number,
    read_csv,
    write_prices_to_csv,
)
from steam_deal_dashboard.pricing import (
    CURRENCY_SYMBOLS,
    INSTANT_GAMING_REQUEST_DELAY_SECONDS,
    HttpSession,
    SearchHtmlInspection,
    get_offer,
    parse_price,
)
from steam_deal_dashboard.wishlist import (
    COUNTRY_CODE,
    extract_wishlist_rows,
    wishlist_url_for_profile,
)


def default_output_path() -> Path:
    """Return the shared default CSV path."""
    return default_csv_path()


def launch_dashboard(csv_path: Path) -> None:
    """Load Tk only when the dashboard is requested."""
    try:
        from tkinter import TclError

        from steam_deal_dashboard.dashboard import launch_dashboard as open_dashboard
    except ImportError as exc:
        if exc.name not in {"tkinter", "_tkinter"}:
            raise
        raise RuntimeError(
            "The dashboard requires a Python installation with Tkinter. "
            "Use --no-gui to run without it."
        ) from exc
    try:
        open_dashboard(csv_path)
    except TclError as exc:
        raise RuntimeError(
            "The dashboard could not start. Check the graphical display "
            "or use --no-gui."
        ) from exc


DEFAULT_OUTPUT_PATH = default_output_path()


class ScrapeCancelled(RuntimeError):
    """Raised when an in-progress scrape is deliberately cancelled."""


class CliArguments(argparse.Namespace):
    """Namespace containing the parsed scraper options."""

    profile_url: str | None = None
    output: Path = DEFAULT_OUTPUT_PATH
    country: str = COUNTRY_CODE
    currency: str = "EUR"
    no_gui: bool = False
    include_best: bool = False


def _console(*, stderr: bool = False) -> Console:
    return Console(
        file=sys.stderr if stderr else sys.stdout,
        markup=False,
        highlight=False,
    )


def _terminal_text(value: str) -> str:
    """Make terminal and bidirectional controls visible in external text."""
    result: list[str] = []
    for char in value:
        code = ord(char)
        if code < 32 or 127 <= code <= 159:
            result.append(f"\\x{code:02x}")
        elif code in (0x061C, 0x200E, 0x200F) or (
            0x202A <= code <= 0x202E or 0x2066 <= code <= 0x2069
        ):
            result.append(f"\\u{code:04x}")
        else:
            result.append(char)
    return "".join(result)


def _print_error(message: str, *, style: str = "red") -> None:
    _console(stderr=True).print(_terminal_text(message), style=style, soft_wrap=True)


def _wait_for_error_acknowledgement() -> None:
    """Keep a packaged console open so its error message can be read."""
    if not getattr(sys, "frozen", False):
        return
    try:
        input("Press Enter to close the window...")
    except EOFError:
        pass


def scrape_prices(
    profile_url: str,
    output_path: Path,
    country_code: str = COUNTRY_CODE,
    currency: str = "EUR",
    *,
    cancellation_callback: Callable[[], bool] | None = None,
    include_best_price: bool = False,
    include_best_discount: bool = False,
) -> Path:
    """Scrape a profile's wishlist, export its prices, and return the CSV path."""

    def cancellation_requested() -> bool:
        return cancellation_callback is not None and cancellation_callback()

    if cancellation_requested():
        raise ScrapeCancelled("The wishlist scan was cancelled.")

    wishlist_url = wishlist_url_for_profile(profile_url)
    wishlist_rows = extract_wishlist_rows(wishlist_url, country_code=country_code)
    if not wishlist_rows:
        raise RuntimeError(
            "No games were loaded from the wishlist. Is the profile public?"
        )

    if cancellation_requested():
        raise ScrapeCancelled("The wishlist scan was cancelled.")

    for row in wishlist_rows:
        parse_price(row["Steam Price"], currency, country_code=country_code)
        parse_price(row["Original Steam Price"], currency, country_code=country_code)

    console = _console()
    interactive = console.is_terminal and not console.is_dumb_terminal
    console.print(
        f"📋 Scanning {len(wishlist_rows)} games from the Steam wishlist...",
        style="bold cyan",
    )
    started_at = time.monotonic()
    results: list[tuple[str, str, str, str, str]] = []
    inspections: list[SearchHtmlInspection] = []
    with (
        requests.Session() as session,
        Progress(
            SpinnerColumn(),
            TextColumn("{task.description}", markup=False),
            BarColumn(),
            MofNCompleteColumn(),
            TaskProgressColumn(),
            TimeElapsedColumn(),
            TimeRemainingColumn(),
            console=console,
            disable=not interactive,
            redirect_stdout=False,
            redirect_stderr=False,
        ) as progress,
    ):
        http_session = cast(HttpSession, session)
        task = progress.add_task("Scanning wishlist", total=len(wishlist_rows))
        for index, row in enumerate(wishlist_rows, start=1):
            if cancellation_requested():
                raise ScrapeCancelled("The wishlist scan was cancelled.")
            game = row["Game Name"]
            steam_price = row["Steam Price"]
            original_steam_price = row["Original Steam Price"]
            progress.update(task, description=_terminal_text(game), refresh=True)
            offer = get_offer(
                game,
                session=http_session,
                currency=currency,
                inspection_callback=inspections.append,
            )
            detail = (
                f"{game}: {offer.price} ({offer.availability})"
                if offer.price
                else f"{game}: ❌ Not found"
            )
            detail = _terminal_text(detail)
            progress.update(task, advance=1)
            if interactive:
                console.print(
                    detail,
                    style=(
                        "green"
                        if offer.availability == "In stock"
                        else "yellow"
                        if offer.price
                        else "dim"
                    ),
                )
            else:
                percent = index * 100 // len(wishlist_rows)
                elapsed = int(time.monotonic() - started_at)
                console.print(
                    f"{index}/{len(wishlist_rows)} games | {percent}% | "
                    f"{elapsed}s | {detail}",
                    soft_wrap=True,
                )
            if offer.price and offer.availability == "Unknown":
                # Preserve stderr and suspend the live display while printing there.
                progress.stop()
                _print_error(
                    f"⁉️ Could not determine Instant Gaming availability for {game}.",
                    style="yellow",
                )
                progress.start()
            results.append(
                (
                    game,
                    steam_price,
                    offer.price or "Not found",
                    original_steam_price,
                    offer.availability,
                )
            )
            # Space out sequential storefront lookups to avoid a request burst.
            if cancellation_requested():
                raise ScrapeCancelled("The wishlist scan was cancelled.")
            time.sleep(INSTANT_GAMING_REQUEST_DELAY_SECONDS)

    if cancellation_requested():
        raise ScrapeCancelled("The wishlist scan was cancelled.")
    _warn_if_search_markup_may_have_changed(inspections)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    saved_path = write_prices_to_csv(
        results,
        output_path,
        currency=currency,
        country_code=country_code,
        include_best_price=include_best_price,
        include_best_discount=include_best_discount,
    )
    console.print(
        f"💾 CSV saved to: {_terminal_text(str(saved_path))}", style="bold green"
    )
    return saved_path


def show_cli_summary(csv_path: Path) -> None:
    """Rank games by their best available Steam or Instant Gaming discount."""
    rows = read_csv(csv_path)
    deals: list[tuple[float, str, dict[str, str]]] = []
    for row in rows:
        steam_discount = parse_number(row["Steam Savings %"])
        ig_discount = (
            parse_number(row["Instant Gaming Savings %"])
            if row["Instant Gaming Availability"].strip() == "In stock"
            else None
        )
        candidates = [
            (percentage, store)
            for percentage, store in (
                (steam_discount, "Steam"),
                (ig_discount, "Instant Gaming"),
            )
            if percentage is not None and percentage > 0
        ]
        if candidates:
            percentage, store = max(candidates, key=lambda candidate: candidate[0])
            deals.append((percentage, store, row))
    deals.sort(key=lambda deal: (-deal[0], deal[2]["Game Name"].casefold()))

    console = _console()
    console.print(
        f"{len(rows)} games scanned · {len(deals)} games with a discount",
        style="bold cyan",
    )
    if deals:
        table = Table(title="Top 10 discounts · best of Steam and Instant Gaming")
        table.add_column("Game", overflow="fold")
        table.add_column("Steam", justify="right", no_wrap=True)
        table.add_column("IG", justify="right", no_wrap=True)
        table.add_column("Best at")
        table.add_column("Saved", justify="right", no_wrap=True)
        table.add_column("Saved %", justify="right", style="green", no_wrap=True)
        for percentage, store, row in deals[:10]:
            table.add_row(
                Text(_terminal_text(row["Game Name"])),
                Text(_terminal_text(row["Steam Price"])),
                Text(_terminal_text(row["Instant Gaming Price"])),
                store,
                Text(
                    _terminal_text(
                        row["Steam Savings"]
                        if store == "Steam"
                        else row["Instant Gaming Savings"]
                    )
                ),
                f"{percentage:.1f}%",
            )
        console.print(table)
    else:
        console.print("No positive discounts with available prices found.", style="dim")
    console.print(f"CSV: {_terminal_text(str(csv_path))}")


def _warn_if_search_markup_may_have_changed(
    inspections: list[SearchHtmlInspection],
) -> None:
    """Warn once when most successful search responses lack expected markup."""
    minimum_samples = 3
    warning_fraction = 0.8
    if len(inspections) >= minimum_samples:
        missing_result_blocks = sum(
            inspection.result_blocks == 0 for inspection in inspections
        )
        if missing_result_blocks / len(inspections) >= warning_fraction:
            _print_error(
                "⚠️ Most Instant Gaming searches had no recognizable product cards. "
                "The search page markup may have changed.",
                style="yellow",
            )
            return

    result_blocks = sum(inspection.result_blocks for inspection in inspections)
    if result_blocks >= minimum_samples:
        missing_titles = sum(
            inspection.result_blocks - inspection.title_elements
            for inspection in inspections
        )
        if missing_titles / result_blocks >= warning_fraction:
            _print_error(
                "⚠️ Most Instant Gaming product cards had no recognizable title. "
                "The search page markup may have changed.",
                style="yellow",
            )
            return

    title_matches = [
        inspection for inspection in inspections if inspection.title_matches > 0
    ]
    if (
        len(title_matches) >= minimum_samples
        and sum(inspection.price_elements == 0 for inspection in title_matches)
        / len(title_matches)
        >= warning_fraction
    ):
        _print_error(
            "⚠️ Most matching Instant Gaming products had no recognizable price "
            "element. The search page markup may have changed.",
            style="yellow",
        )
        return

    products_with_price_elements = [
        inspection for inspection in title_matches if inspection.price_elements > 0
    ]
    if (
        len(products_with_price_elements) >= minimum_samples
        and sum(inspection.price is None for inspection in products_with_price_elements)
        / len(products_with_price_elements)
        >= warning_fraction
    ):
        _print_error(
            "⚠️ Most matching Instant Gaming products had price elements but no "
            "parseable prices. Offers may be unavailable or the price format may "
            "have changed.",
            style="yellow",
        )


def main(argv: list[str] | None = None) -> None:
    """Run the CLI and preserve frozen-build error messages for the user."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper) and stream.errors in {
            "strict",
            "surrogateescape",
        }:
            stream.reconfigure(errors="backslashreplace")
    try:
        _run(argv)
    except KeyboardInterrupt:
        _print_error(
            "⚠️ Interrupted. The CSV may already have been saved.",
            style="yellow",
        )
        _wait_for_error_acknowledgement()
        raise SystemExit(130)
    except SystemExit as exc:
        if exc.code not in (None, 0):
            _wait_for_error_acknowledgement()
        raise


def _run(argv: list[str] | None = None) -> None:
    """Parse CLI options and perform the scrape-and-dashboard workflow."""
    parser = argparse.ArgumentParser(
        description="Compare Steam wishlist prices with Instant Gaming."
    )
    parser.add_argument(
        "--profile",
        "--profile-url",
        dest="profile_url",
        default=os.getenv("STEAM_PROFILE_URL"),
        help="Steam profile URL or identifier (prompted if omitted).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="Path to the output CSV.",
    )
    parser.add_argument(
        "--country",
        type=str.upper,
        default=COUNTRY_CODE,
        help="Steam country code (default: DE).",
    )
    parser.add_argument(
        "--currency",
        type=str.upper,
        choices=sorted(CURRENCY_SYMBOLS),
        default="EUR",
        help="Instant Gaming currency (default: EUR).",
    )
    parser.add_argument(
        "--no-gui",
        action="store_true",
        help="Save the CSV and show the top 10 discounts instead of the dashboard.",
    )
    parser.add_argument(
        "--include-best",
        action="store_true",
        help="Add the dashboard's Best Price and Best Discount columns to the CSV.",
    )
    args = parser.parse_args(argv, namespace=CliArguments())
    if not re.fullmatch(r"[A-Z]{2}", args.country):
        parser.error("--country must consist of two letters.")

    profile_url = args.profile_url
    if not profile_url:
        try:
            profile_url = input("Steam profile URL or identifier: ").strip()
        except EOFError:
            parser.error("Provide --profile when input is unavailable.")
    if not profile_url:
        parser.error("The Steam profile URL must not be empty.")

    try:
        if args.include_best:
            output_path = scrape_prices(
                profile_url,
                args.output.resolve(),
                country_code=args.country,
                currency=args.currency,
                include_best_price=True,
                include_best_discount=True,
            )
        else:
            output_path = scrape_prices(
                profile_url,
                args.output.resolve(),
                country_code=args.country,
                currency=args.currency,
            )
        if args.no_gui:
            show_cli_summary(output_path)
        else:
            try:
                launch_dashboard(output_path)
            except (
                requests.RequestException,
                OSError,
                csv.Error,
                RuntimeError,
                TypeError,
                ValueError,
            ):
                _print_error(f"CSV was saved to: {output_path}", style="yellow")
                raise
    except ScrapeCancelled as exc:
        _print_error(
            f"⚠️ Scan cancelled: {exc}. No CSV was written or replaced.",
            style="yellow",
        )
        raise SystemExit(130)
    except requests.RequestException as exc:
        if isinstance(exc, requests.HTTPError) and exc.response is not None:
            message = f"HTTP {exc.response.status_code}"
        elif isinstance(exc, requests.exceptions.SSLError):
            message = "TLS connection or certificate error"
        elif isinstance(exc, requests.Timeout):
            message = "request timed out"
        elif isinstance(exc, requests.ConnectionError):
            message = "connection failed"
        else:
            message = "request failed"
        _print_error(f"❌ Run failed: network error ({message}).")
        raise SystemExit(1) from None
    except (
        OSError,
        csv.Error,
        RuntimeError,
        TypeError,
        ValueError,
    ) as exc:
        _print_error(f"❌ Run failed: {exc}")
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
