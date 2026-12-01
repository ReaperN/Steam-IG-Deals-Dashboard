"""Instant Gaming price lookup and price-string parsing."""

import html
import re
import unicodedata
from collections.abc import Mapping
from typing import Literal, Protocol, cast
from urllib.parse import urlsplit

import requests

EDITION_SUFFIX_WORDS = frozenset(
    {
        "anniversary",
        "bundle",
        "collector",
        "collectors",
        "complete",
        "definitive",
        "deluxe",
        "digital",
        "edition",
        "enhanced",
        "gold",
        "goty",
        "of",
        "premium",
        "remaster",
        "remastered",
        "standard",
        "the",
        "ultimate",
        "year",
    }
)
ROMAN_NUMERALS: dict[str, str] = {
    "i": "1",
    "ii": "2",
    "iii": "3",
    "iv": "4",
    "v": "5",
    "vi": "6",
    "vii": "7",
    "viii": "8",
    "ix": "9",
    "x": "10",
}

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

CURRENCY_SYMBOLS: dict[str, tuple[str, ...]] = {
    "EUR": ("€",),
    "USD": ("$", "US$"),
    "GBP": ("£",),
    "DKK": ("kr.",),
    "CHF": ("CHF",),
    "BRL": ("R$",),
    "CAD": ("$",),
    "RSD": ("RSD",),
    "CZK": ("Kč",),
    "AUD": ("$",),
    "SEK": ("kr",),
    "PLN": ("zł",),
    "NOK": ("kr",),
    "AED": ("AED",),
}
STEAM_CURRENCY_SYMBOLS = {
    "CAD": ("C$", "CA$", "CDN$"),
    "AUD": ("A$", "AU$"),
    "DKK": ("kr", "kr."),
}
KRONER_COUNTRIES = {"DKK": "DK", "SEK": "SE", "NOK": "NO"}
PRICE_NUMBER_PATTERN = (
    r"(?:\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?"
    r"|\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
)


class HttpResponse(Protocol):
    """Minimal response interface needed by the price lookup."""

    status_code: int
    text: str


class HttpSession(Protocol):
    """Minimal session interface used for reusable HTTP requests."""

    def get(
        self,
        url: str,
        *,
        params: Mapping[str, str | int],
        headers: Mapping[str, str],
        timeout: int,
    ) -> HttpResponse: ...


def extract_price_from_html(
    html_text: str, game: str, currency: str = "EUR"
) -> str | None:
    """Return the best matching Steam product price, or None if none matches."""
    if not html_text:
        return None

    result_items = re.findall(
        r'<article\b[^>]*class="item[^"\\]*(?:"[^"]*)?"[^>]*>.*?</article>',
        html_text,
        re.DOTALL,
    )
    best_price: str | None = None
    best_score = -1.0
    for item in result_items:
        title_match = re.search(
            r'<span[^>]*class="title"[^>]*title="([^"]+)"', item, re.DOTALL
        )
        if not title_match:
            title_match = re.search(
                r'<span[^>]*class="title"[^>]*>(.*?)</span>', item, re.DOTALL
            )
        if not title_match:
            title_match = re.search(r'<a[^>]*title="([^"]+)"', item, re.DOTALL)
        if not title_match:
            continue

        title_text = html.unescape(re.sub(r"<[^>]+>", "", title_match.group(1))).strip()
        href_match = re.search(r'<a\b[^>]*href="([^"]+)"', item, re.DOTALL)
        href = html.unescape(href_match.group(1)) if href_match else ""
        # Keep a local guard in case the site's Steam filter is ignored or changes.
        if not _is_steam_result(title_text, href):
            continue

        score = _title_match_score(game, title_text)
        if score is None or score <= best_score:
            continue

        price_match = re.search(
            r'<div[^>]*class="price"[^>]*>(.*?)</div>', item, re.DOTALL
        )
        if price_match:
            price_text = html.unescape(re.sub(r"<[^>]+>", "", price_match.group(1)))
            price_text = price_text.replace("\xa0", "").strip()
            if (
                price_text
                and parse_price(price_text, currency, source="instant") is not None
            ):
                best_price = price_text
                best_score = score

    return best_price


def _is_steam_result(title: str, href: str) -> bool:
    """Require an explicit Steam marker in the result title or product URL."""
    if re.search(r"(?<![a-z0-9])steam(?![a-z0-9])", title, re.IGNORECASE):
        return True
    path = urlsplit(href).path
    return bool(re.search(r"(?:^|[-/])steam(?:[-/]|$)", path, re.IGNORECASE))


def _normalized_title(value: str) -> str:
    """Normalize title text and remove the Steam platform suffix."""
    value = re.sub(
        r"\s*(?:[-–—]\s*)?(?:PC(?:\s*&\s*Mac)?\s*)?"
        r"(?:\(\s*Steam\s*\)|Steam)\s*$",
        "",
        value,
        flags=re.IGNORECASE,
    )
    value = re.sub(r"[®™©]", "", value)
    value = unicodedata.normalize("NFKC", value).casefold()
    tokens = re.findall(r"[^\W_]+", value)
    if tokens and tokens[0] == "the":
        tokens.pop(0)
    return " ".join(ROMAN_NUMERALS.get(token) or token for token in tokens)


def _title_match_score(game: str, result_title: str) -> float | None:
    """Score exact and conservative title variants, rejecting sequels."""
    query = _normalized_title(game)
    candidate = _normalized_title(result_title)
    if not query or not candidate:
        return None
    if query == candidate:
        return 1.0

    query_tokens = query.split()
    candidate_tokens = candidate.split()
    if candidate_tokens[: len(query_tokens)] == query_tokens:
        suffix = candidate_tokens[len(query_tokens) :]
        if suffix and all(token in EDITION_SUFFIX_WORDS for token in suffix):
            # Edition variants are fallbacks; exact base-game matches rank higher.
            return 0.9 - len(suffix) / 100

    return None


def get_price(
    game: str, session: HttpSession | None = None, currency: str = "EUR"
) -> str | None:
    """Fetch a game's Instant Gaming price, reusing a supplied session."""
    if session is None:
        with requests.Session() as default_session:
            return _get_price_with_session(
                game, cast(HttpSession, default_session), currency
            )
    return _get_price_with_session(game, session, currency)


def _get_price_with_session(
    game: str, session: HttpSession, currency: str
) -> str | None:
    """Request the Steam-filtered search results and parse the best title match."""
    url = "https://www.instant-gaming.com/en/search/"
    currency = currency.upper()
    if currency not in CURRENCY_SYMBOLS:
        raise ValueError(f"Unsupported currency: {currency}")
    params: dict[str, str | int] = {
        "q": game,
        "ajax": 1,
        "type[]": "Steam",
        "currency": currency,
    }
    response = session.get(url, params=params, headers=HEADERS, timeout=20)
    if response.status_code != 200:
        raise requests.HTTPError(
            f"Instant Gaming returned HTTP {response.status_code} for {game!r}."
        )
    return extract_price_from_html(response.text, game, currency)


def parse_price(
    value: object,
    currency: str = "EUR",
    *,
    source: Literal["steam", "instant"] = "steam",
    country_code: str | None = None,
) -> float | None:
    """Parse a price only when its marker matches the selected currency."""
    currency = currency.upper()
    if currency not in CURRENCY_SYMBOLS:
        raise ValueError(f"Unsupported currency: {currency}")
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or value.lower() == "not found":
        return None
    if value.casefold() in {"free", "free to play", "kostenlos"}:
        return 0.0
    if value.lstrip().startswith(("=", "+", "-", "@")):
        return None

    symbols = (
        STEAM_CURRENCY_SYMBOLS.get(currency, CURRENCY_SYMBOLS[currency])
        if source == "steam"
        else CURRENCY_SYMBOLS[currency]
    )
    markers = sorted(set((*symbols, currency)), key=len, reverse=True)
    currency_pattern = "|".join(re.escape(marker) for marker in markers)
    match = re.fullmatch(
        rf"(?P<prefix>{currency_pattern})\s*(?P<leading>{PRICE_NUMBER_PATTERN})"
        rf"|(?P<trailing>{PRICE_NUMBER_PATTERN})\s*(?P<suffix>{currency_pattern})",
        value,
        flags=re.IGNORECASE,
    )
    if not match:
        if not any(char.isdigit() for char in value):
            return None
        raise ValueError(f"Unknown currency or invalid price: {value!r}")

    marker = match.group("prefix") or match.group("suffix")
    if (
        source == "steam"
        and currency in KRONER_COUNTRIES
        and marker.casefold().rstrip(".") == "kr"
        and (country_code or "").upper() != KRONER_COUNTRIES[currency]
    ):
        raise ValueError(f"Ambiguous currency in Steam price: {value!r}")

    number = match.group("leading") or match.group("trailing")
    return parse_price_number(number)


def parse_price_number(number: str) -> float:
    """Convert a validated localized numeric price component."""
    if "," in number and "." in number:
        decimal = "," if number.rfind(",") > number.rfind(".") else "."
        grouping = "." if decimal == "," else ","
        number = number.replace(grouping, "").replace(decimal, ".")
    elif "," in number or "." in number:
        separator = "," if "," in number else "."
        parts = number.split(separator)
        if len(parts[-1]) == 3:
            number = "".join(parts)
        else:
            number = "".join(parts[:-1]) + "." + parts[-1]
    return float(number)
