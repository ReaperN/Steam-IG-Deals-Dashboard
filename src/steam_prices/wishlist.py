"""Steam profile normalization and public wishlist extraction helpers."""

import re
import time
from typing import cast
from urllib.parse import quote, unquote, urlsplit

import requests

REQUEST_DELAY_SECONDS = 5
MAX_RETRIES = 2
STEAM_WISHLIST_CALCULATOR_URL = "https://www.steamwishlistcalculator.com/wishlist"
STEAM_WISHLIST_CALCULATOR_API_URL = "https://www.steamwishlistcalculator.com/api"
REQUEST_TIMEOUT_SECONDS = 30
COUNTRY_CODE = "DE"


def wishlist_url_for_profile(profile_url: str) -> str:
    """Build a calculator URL from a Steam profile URL or bare identifier.

    Raises:
        ValueError: If the input is not a supported Steam profile identifier.
    """
    value = profile_url.strip()
    if not value:
        raise ValueError("Die Steam-Profil-URL darf nicht leer sein.")

    if re.fullmatch(r"[A-Za-z0-9_-]+", value):
        return f"{STEAM_WISHLIST_CALCULATOR_URL}/{quote(value, safe='')}"

    parsed = urlsplit(value)
    if not parsed.scheme and not parsed.netloc:
        parsed = urlsplit(f"https://{value}")

    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {
        "steamcommunity.com",
        "www.steamcommunity.com",
    }:
        raise ValueError(
            "Bitte eine Steam-Profil-URL oder eine Profilkennung wie NAME angeben."
        )

    segments = [unquote(segment) for segment in parsed.path.split("/") if segment]
    if len(segments) != 2 or segments[0].lower() not in {"id", "profiles"}:
        raise ValueError(
            "Die Profil-URL muss /id/NAME/ oder /profiles/STEAMID64/ enthalten."
        )

    profile_type, identifier = segments
    if profile_type.lower() == "profiles" and not re.fullmatch(r"\d{17}", identifier):
        raise ValueError("Die Steam-ID in /profiles/ muss aus 17 Ziffern bestehen.")
    if not identifier or "/" in identifier:
        raise ValueError("Die Steam-Profil-URL enthält keine gültige Profilkennung.")

    return f"{STEAM_WISHLIST_CALCULATOR_URL}/{quote(identifier, safe='')}"


def _profile_identifier_from_wishlist_url(url: str) -> str:
    """Extract a supported profile identifier from a calculator wishlist URL."""
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {
        "steamwishlistcalculator.com",
        "www.steamwishlistcalculator.com",
    }:
        raise ValueError("Die Wishlist-URL gehört nicht zu SteamWishlistCalculator.")

    segments = [unquote(segment) for segment in parsed.path.split("/") if segment]
    if len(segments) != 2 or segments[0].lower() != "wishlist":
        raise ValueError("Die Wishlist-URL enthält keine gültige Profilkennung.")

    identifier = segments[1]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", identifier):
        raise ValueError("Die Wishlist-URL enthält keine gültige Profilkennung.")
    return identifier


def _get_api_response(
    session: requests.Session,
    endpoint: str,
    params: dict[str, str] | None = None,
) -> requests.Response:
    """Retry transient failures and return client errors for caller handling."""
    url = f"{STEAM_WISHLIST_CALCULATOR_API_URL}/{endpoint}"
    for attempt in range(MAX_RETRIES):
        try:
            response = session.get(url, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
        except requests.RequestException:
            if attempt == MAX_RETRIES - 1:
                raise
        else:
            # HTTP 4xx responses are not transient and should not be retried.
            if response.status_code < 500 or attempt == MAX_RETRIES - 1:
                return response

        time.sleep(REQUEST_DELAY_SECONDS)

    raise RuntimeError("Die Wishlist-API konnte nicht erreicht werden.")


def _resolve_steam_id(session: requests.Session, identifier: str) -> str:
    """Return a numeric Steam ID, resolving vanity identifiers when needed."""
    if re.fullmatch(r"\d{17}", identifier):
        return identifier

    response = _get_api_response(
        session,
        "resolveVanityUrl",
        params={"vanityUrl": identifier},
    )
    response.raise_for_status()
    steam_id = response.text.strip()
    if not re.fullmatch(r"\d{17}", steam_id):
        raise ValueError(
            "Die Vanity-URL konnte nicht in eine Steam-ID aufgelöst werden."
        )
    return steam_id


def _rows_from_api_payload(payload: object) -> list[dict[str, str]]:
    """Validate API wishlist items and map them to the CSV input schema."""
    if not isinstance(payload, list):
        raise TypeError("Die Wishlist-API hat ein ungültiges Datenformat geliefert.")

    rows: list[dict[str, str]] = []
    seen_titles: set[str] = set()
    for raw_item in cast(list[object], payload):
        if not isinstance(raw_item, dict):
            raise TypeError("Die Wishlist-API hat einen ungültigen Eintrag geliefert.")

        item = cast(dict[str, object], raw_item)
        raw_store_item = item.get("storeItem")
        if raw_store_item is None:
            store_item: dict[str, object] = {}
        elif isinstance(raw_store_item, dict):
            store_item = cast(dict[str, object], raw_store_item)
        else:
            raise TypeError("Die Wishlist-API hat ungültige Spieldaten geliefert.")

        raw_purchase_option = store_item.get("bestPurchaseOption")
        if raw_purchase_option is None:
            purchase_option: dict[str, object] = {}
        elif isinstance(raw_purchase_option, dict):
            purchase_option = cast(dict[str, object], raw_purchase_option)
        else:
            raise TypeError("Die Wishlist-API hat ungültige Preisdaten geliefert.")

        raw_title = store_item.get("name")
        title = (
            raw_title.strip()
            if isinstance(raw_title, str) and raw_title.strip()
            else "Game Unlisted On Steam"
        )
        raw_price = purchase_option.get("formattedFinalPrice")
        steam_price = (
            "Free"
            if store_item.get("isFree") is True
            else raw_price.strip()
            if isinstance(raw_price, str)
            else ""
        )
        raw_original_price = purchase_option.get("formattedOriginalPrice")
        original_price = (
            raw_original_price.strip() if isinstance(raw_original_price, str) else ""
        )

        if title not in seen_titles:
            rows.append(
                {
                    "Game Name": title,
                    "Steam Price": steam_price,
                    "Original Steam Price": original_price,
                }
            )
            seen_titles.add(title)

    return rows


def extract_wishlist_rows(
    url: str, country_code: str = COUNTRY_CODE
) -> list[dict[str, str]]:
    """Load wishlist items from Steam Wishlist Calculator's JSON endpoint.

    Returns an empty list when the wishlist is empty or private.
    """
    identifier = _profile_identifier_from_wishlist_url(url)
    country_code = country_code.upper()
    if not re.fullmatch(r"[A-Z]{2}", country_code):
        raise ValueError("Der Ländercode muss aus zwei Buchstaben bestehen.")
    with requests.Session() as session:
        steam_id = _resolve_steam_id(session, identifier)
        response = _get_api_response(
            session,
            "wishlist",
            params={"steamId": steam_id, "countryCode": country_code},
        )

        if (
            response.status_code == 400
            and response.text.strip().lower() == "wishlist empty or private"
        ):
            print(
                "⚠️ Die Wishlist ist leer oder privat. Bitte eine öffentliche Wishlist "
                "mit einem gültigen Steam-Profil verwenden."
            )
            return []

        response.raise_for_status()
        try:
            payload = response.json()
        except ValueError as exc:
            raise ValueError(
                "Die Wishlist-API hat keine gültige JSON-Antwort geliefert."
            ) from exc
        return _rows_from_api_payload(payload)
