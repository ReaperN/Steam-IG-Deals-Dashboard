"""Steam profile normalization and public wishlist extraction."""

import re
import time
from json import loads
from typing import cast
from urllib.parse import quote, unquote, urlsplit

import requests

from steam_deal_dashboard.http_utils import (
    HttpResponse,
    HttpSession,
    get_limited_response,
)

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
        raise ValueError("The Steam profile URL must not be empty.")

    if re.fullmatch(r"[A-Za-z0-9_-]+", value):
        return f"{STEAM_WISHLIST_CALCULATOR_URL}/{quote(value, safe='')}"

    parsed = urlsplit(value)
    if not parsed.scheme and not parsed.netloc:
        parsed = urlsplit(f"https://{value}")

    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {
        "steamcommunity.com",
        "www.steamcommunity.com",
    }:
        raise ValueError("Provide a Steam profile URL or an identifier such as NAME.")

    segments = [unquote(segment) for segment in parsed.path.split("/") if segment]
    if len(segments) != 2 or segments[0].lower() not in {"id", "profiles"}:
        raise ValueError(
            "The profile URL must contain /id/NAME/ or /profiles/STEAMID64/."
        )

    profile_type, identifier = segments
    if profile_type.lower() == "profiles" and not re.fullmatch(r"\d{17}", identifier):
        raise ValueError("The Steam ID in /profiles/ must contain 17 digits.")
    if not identifier or "/" in identifier:
        raise ValueError("The Steam profile URL does not contain a valid identifier.")

    return f"{STEAM_WISHLIST_CALCULATOR_URL}/{quote(identifier, safe='')}"


def _profile_identifier_from_wishlist_url(url: str) -> str:
    """Extract a supported profile identifier from a calculator wishlist URL."""
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {
        "steamwishlistcalculator.com",
        "www.steamwishlistcalculator.com",
    }:
        raise ValueError(
            "The wishlist URL does not belong to Steam Wishlist Calculator."
        )

    segments = [unquote(segment) for segment in parsed.path.split("/") if segment]
    if len(segments) != 2 or segments[0].lower() != "wishlist":
        raise ValueError("The wishlist URL does not contain a valid identifier.")

    identifier = segments[1]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", identifier):
        raise ValueError("The wishlist URL does not contain a valid identifier.")
    return identifier


def _get_api_response(
    session: HttpSession,
    endpoint: str,
    params: dict[str, str] | None = None,
) -> tuple[HttpResponse, str]:
    """Retry transient failures and return client errors for caller handling."""
    url = f"{STEAM_WISHLIST_CALCULATOR_API_URL}/{endpoint}"
    for attempt in range(MAX_RETRIES):
        try:
            response, body = get_limited_response(
                session,
                url,
                params=params,
                headers={},
                timeout=REQUEST_TIMEOUT_SECONDS,
                allowed_hosts=frozenset(
                    {"steamwishlistcalculator.com", "www.steamwishlistcalculator.com"}
                ),
            )
        except requests.RequestException:
            if attempt == MAX_RETRIES - 1:
                raise
        else:
            # HTTP 4xx responses are not transient and should not be retried.
            if response.status_code < 500 or attempt == MAX_RETRIES - 1:
                if response.status_code < 400 or (
                    response.status_code == 400 and endpoint == "wishlist"
                ):
                    return response, body
                return response, ""

        time.sleep(REQUEST_DELAY_SECONDS)

    raise RuntimeError("The wishlist API could not be reached.")


def _resolve_steam_id(session: HttpSession, identifier: str) -> str:
    """Return a numeric Steam ID, resolving vanity identifiers when needed."""
    if re.fullmatch(r"\d{17}", identifier):
        return identifier

    response, body = _get_api_response(
        session,
        "resolveVanityUrl",
        params={"vanityUrl": identifier},
    )
    response.raise_for_status()
    steam_id = body.strip()
    if not re.fullmatch(r"\d{17}", steam_id):
        raise ValueError("The vanity URL could not be resolved to a Steam ID.")
    return steam_id


def _rows_from_api_payload(payload: object) -> list[dict[str, str]]:
    """Validate API wishlist items and map them to the CSV input schema."""
    if not isinstance(payload, list):
        raise TypeError("The wishlist API returned an invalid data format.")

    rows: list[dict[str, str]] = []
    seen_appids: set[int] = set()
    for raw_item in cast(list[object], payload):
        if not isinstance(raw_item, dict):
            raise TypeError("The wishlist API returned an invalid item.")

        item = cast(dict[str, object], raw_item)
        raw_store_item = item.get("storeItem")
        if raw_store_item is None:
            store_item: dict[str, object] = {}
        elif isinstance(raw_store_item, dict):
            store_item = cast(dict[str, object], raw_store_item)
        else:
            raise TypeError("The wishlist API returned invalid game data.")

        raw_purchase_option = store_item.get("bestPurchaseOption")
        if raw_purchase_option is None:
            purchase_option: dict[str, object] = {}
        elif isinstance(raw_purchase_option, dict):
            purchase_option = cast(dict[str, object], raw_purchase_option)
        else:
            raise TypeError("The wishlist API returned invalid price data.")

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

        appid = item.get("appid")
        if isinstance(appid, int) and not isinstance(appid, bool) and appid > 0:
            if appid in seen_appids:
                continue
            seen_appids.add(appid)

        rows.append(
            {
                "Game Name": title,
                "Steam Price": steam_price,
                "Original Steam Price": original_price,
            }
        )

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
        raise ValueError("The country code must consist of two letters.")
    with requests.Session() as session:
        steam_id = _resolve_steam_id(session, identifier)
        response, body = _get_api_response(
            session,
            "wishlist",
            params={"steamId": steam_id, "countryCode": country_code},
        )

        if (
            response.status_code == 400
            and body.strip().lower() == "wishlist empty or private"
        ):
            print(
                "⚠️ The wishlist is empty or private. Use a public wishlist "
                "with a valid Steam profile."
            )
            return []

        response.raise_for_status()
        try:
            payload = loads(body)
        except ValueError as exc:
            raise ValueError("The wishlist API did not return valid JSON.") from exc
        return _rows_from_api_payload(payload)
