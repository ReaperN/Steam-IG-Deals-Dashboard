"""Command-line workflow for scraping and exporting Steam wishlist prices."""

import argparse
import io
import os
import re
import sys
import time
from pathlib import Path
from typing import cast

import requests

from .csv_export import write_prices_to_csv
from .dashboard import launch_dashboard
from .pricing import CURRENCY_SYMBOLS, HttpSession, get_price, parse_price
from .wishlist import COUNTRY_CODE, extract_wishlist_rows, wishlist_url_for_profile

INSTANT_GAMING_REQUEST_DELAY_SECONDS = 0.2


def default_output_path() -> Path:
    """Return the CSV path beside the EXE or at the project root."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "steam_prices.csv"
    return Path(__file__).resolve().parents[2] / "steam_prices.csv"


DEFAULT_OUTPUT_PATH = default_output_path()


class CliArguments(argparse.Namespace):
    """Namespace containing the parsed scraper options."""

    profile_url: str | None = None
    output: Path = DEFAULT_OUTPUT_PATH
    country: str = COUNTRY_CODE
    currency: str = "EUR"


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
) -> Path:
    """Scrape a profile's wishlist, export its prices, and return the CSV path."""
    wishlist_url = wishlist_url_for_profile(profile_url)
    wishlist_rows = extract_wishlist_rows(wishlist_url, country_code=country_code)
    if not wishlist_rows:
        raise RuntimeError(
            "No games were loaded from the wishlist. Is the profile public?"
        )

    for row in wishlist_rows:
        parse_price(row["Steam Price"], currency, country_code=country_code)
        parse_price(row["Original Steam Price"], currency, country_code=country_code)

    print(f"📋 Scanning {len(wishlist_rows)} games from the Steam wishlist...")
    results: list[tuple[str, str, str, str]] = []
    with requests.Session() as session:
        http_session = cast(HttpSession, session)
        for row in wishlist_rows:
            game = row["Game Name"]
            steam_price = row["Steam Price"]
            original_steam_price = row["Original Steam Price"]
            instant_price = get_price(game, session=http_session, currency=currency)
            if instant_price:
                print(f"{game}: {instant_price}")
                results.append((game, steam_price, instant_price, original_steam_price))
            else:
                print(f"{game}: ❌ Not found")
                results.append((game, steam_price, "Not found", original_steam_price))
            # Space out sequential storefront lookups to avoid a request burst.
            time.sleep(INSTANT_GAMING_REQUEST_DELAY_SECONDS)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    saved_path = write_prices_to_csv(
        results, output_path, currency=currency, country_code=country_code
    )
    print(f"💾 CSV saved to: {saved_path}")
    return saved_path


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
        "--profile-url",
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
    args = parser.parse_args(argv, namespace=CliArguments())
    if not re.fullmatch(r"[A-Z]{2}", args.country):
        parser.error("--country must consist of two letters.")

    profile_url = args.profile_url
    if not profile_url:
        try:
            profile_url = input("Steam profile URL or identifier: ").strip()
        except EOFError:
            parser.error("Provide --profile-url when input is unavailable.")
    if not profile_url:
        parser.error("The Steam profile URL must not be empty.")

    try:
        output_path = scrape_prices(
            profile_url,
            args.output.resolve(),
            country_code=args.country,
            currency=args.currency,
        )
    except (
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
        requests.RequestException,
    ) as exc:
        print(f"❌ Run failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    launch_dashboard(output_path)


if __name__ == "__main__":
    main()
