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
        input("Drücke Enter, um das Fenster zu schließen...")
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
            "Aus der Wishlist wurden keine Spiele geladen. Ist das Profil öffentlich?"
        )

    for row in wishlist_rows:
        parse_price(row["Steam Price"], currency, country_code=country_code)
        parse_price(row["Original Steam Price"], currency, country_code=country_code)

    print(f"📋 Scanne {len(wishlist_rows)} Titel aus der Steam-Wishlist...")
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
    print(f"💾 CSV gespeichert unter: {saved_path}")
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
        description="Steam-Wishlist-Preise mit Instant Gaming vergleichen."
    )
    parser.add_argument(
        "--profile-url",
        default=os.getenv("STEAM_PROFILE_URL"),
        help="Steam-Profil-URL oder reine Profilkennung (sonst interaktive Abfrage).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="Pfad für die Ergebnis-CSV.",
    )
    parser.add_argument(
        "--country",
        type=str.upper,
        default=COUNTRY_CODE,
        help="Steam-Ländercode (Standard: DE).",
    )
    parser.add_argument(
        "--currency",
        type=str.upper,
        choices=sorted(CURRENCY_SYMBOLS),
        default="EUR",
        help="Instant-Gaming-Währung (Standard: EUR).",
    )
    args = parser.parse_args(argv, namespace=CliArguments())
    if not re.fullmatch(r"[A-Z]{2}", args.country):
        parser.error("--country muss aus zwei Buchstaben bestehen.")

    profile_url = args.profile_url
    if not profile_url:
        try:
            profile_url = input("Steam-Profil-URL oder Profilkennung: ").strip()
        except EOFError:
            parser.error("Bitte --profile-url angeben, wenn keine Eingabe möglich ist.")
    if not profile_url:
        parser.error("Die Steam-Profil-URL darf nicht leer sein.")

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
        print(f"❌ Durchlauf fehlgeschlagen: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    launch_dashboard(output_path)


if __name__ == "__main__":
    main()
