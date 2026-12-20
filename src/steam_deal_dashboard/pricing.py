"""Instant Gaming price lookup and price-string parsing."""

import re
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Literal, cast
from urllib.parse import urljoin, urlsplit

import requests

from steam_deal_dashboard.http_utils import HttpSession, get_limited_response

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
INSTANT_GAMING_REQUEST_DELAY_SECONDS = 0.2
Availability = Literal["In stock", "Out of stock", "Unknown", "Not found"]


@dataclass(frozen=True)
class InstantGamingOffer:
    price: str | None
    availability: Availability


@dataclass(frozen=True)
class SearchHtmlInspection:
    """Parsed price and structural signals from one search response."""

    price: str | None
    result_blocks: int
    title_elements: int
    title_matches: int
    price_elements: int
    product_url: str | None = None


@dataclass
class _ParsedSearchResult:
    price_texts: list[str]
    title: str | None = None
    anchor_title: str | None = None
    href: str | None = None
    price_elements: int = 0


class _SearchResultsParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.results: list[_ParsedSearchResult] = []
        self._article_stack: list[_ParsedSearchResult | None] = []
        self._capture_tag: str | None = None
        self._capture_kind: Literal["title", "price"] | None = None
        self._capture_result: _ParsedSearchResult | None = None
        self._capture_depth = 0
        self._capture_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "article":
            class_value = attributes.get("class") or ""
            result = (
                _ParsedSearchResult(price_texts=[])
                if any(token.startswith("item") for token in class_value.split())
                else None
            )
            if result is not None:
                self.results.append(result)
            self._article_stack.append(result)
            return

        if self._capture_tag is not None:
            if tag == self._capture_tag:
                self._capture_depth += 1
            return

        result = self._active_result()
        if result is None:
            return

        class_tokens = (attributes.get("class") or "").split()
        if tag == "a":
            if result.href is None:
                result.href = attributes.get("href")
            anchor_title = attributes.get("title")
            if result.anchor_title is None and anchor_title:
                result.anchor_title = anchor_title.strip()
        elif tag == "span" and "title" in class_tokens:
            title = attributes.get("title")
            if title:
                result.title = result.title or title.strip()
            else:
                self._start_capture("span", "title", result)
        elif tag == "div" and "price" in class_tokens:
            result.price_elements += 1
            self._start_capture("div", "price", result)

    def handle_endtag(self, tag: str) -> None:
        if tag == "article":
            if self._article_stack:
                self._article_stack.pop()
            return

        if tag != self._capture_tag:
            return
        self._capture_depth -= 1
        if self._capture_depth:
            return

        text = "".join(self._capture_text).strip()
        if self._capture_result is not None:
            if self._capture_kind == "title" and text:
                self._capture_result.title = self._capture_result.title or text
            elif self._capture_kind == "price":
                self._capture_result.price_texts.append(text)
        self._capture_tag = None
        self._capture_kind = None
        self._capture_result = None
        self._capture_text.clear()

    def handle_data(self, data: str) -> None:
        if self._capture_tag is not None:
            self._capture_text.append(data)

    def _active_result(self) -> _ParsedSearchResult | None:
        return next(
            (result for result in reversed(self._article_stack) if result is not None),
            None,
        )

    def _start_capture(
        self,
        tag: str,
        kind: Literal["title", "price"],
        result: _ParsedSearchResult,
    ) -> None:
        self._capture_tag = tag
        self._capture_kind = kind
        self._capture_result = result
        self._capture_depth = 1
        self._capture_text.clear()


def extract_price_from_html(
    html_text: str, game: str, currency: str = "EUR"
) -> str | None:
    """Return the best matching Steam product price, or None if none matches."""
    return inspect_search_html(html_text, game, currency).price


def inspect_search_html(
    html_text: str, game: str, currency: str = "EUR"
) -> SearchHtmlInspection:
    """Return a matching price and counts useful for detecting markup changes."""
    if not html_text:
        return SearchHtmlInspection(None, 0, 0, 0, 0)

    parser = _SearchResultsParser()
    parser.feed(html_text)
    parser.close()

    best_price: str | None = None
    best_score = -1.0
    best_url: str | None = None
    title_elements = 0
    title_matches = 0
    price_elements = 0
    for item in parser.results:
        title_text = item.title or item.anchor_title
        if not title_text:
            continue
        title_elements += 1

        # Keep a local guard in case the site's Steam filter is ignored or changes.
        if not _is_steam_result(title_text, item.href or ""):
            continue

        score = _title_match_score(game, title_text)
        if score is None:
            continue
        title_matches += 1

        price_elements += item.price_elements
        if score <= best_score:
            continue
        for raw_price_text in item.price_texts:
            price_text = raw_price_text.replace("\xa0", "").strip()
            if (
                price_text
                and parse_price(price_text, currency, source="instant") is not None
            ):
                best_price = price_text
                best_score = score
                best_url = item.href
                break

    return SearchHtmlInspection(
        best_price,
        len(parser.results),
        title_elements,
        title_matches,
        price_elements,
        best_url,
    )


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
    game: str,
    session: HttpSession | None = None,
    currency: str = "EUR",
    *,
    inspection_callback: Callable[[SearchHtmlInspection], None] | None = None,
) -> str | None:
    """Fetch a game's Instant Gaming price, reusing a supplied session."""
    if session is None:
        with requests.Session() as default_session:
            return _get_price_with_session(
                game,
                cast(HttpSession, default_session),
                currency,
                inspection_callback,
            )
    return _get_price_with_session(game, session, currency, inspection_callback)


class _AvailabilityParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.values: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "meta" and attributes.get("itemprop") == "availability":
            self.values.append(attributes.get("content") or "")


def get_offer(
    game: str,
    session: HttpSession,
    currency: str = "EUR",
    *,
    inspection_callback: Callable[[SearchHtmlInspection], None] | None = None,
) -> InstantGamingOffer:
    """Fetch the matching price and verify its stock on the product page."""
    inspections: list[SearchHtmlInspection] = []
    price = _get_price_with_session(game, session, currency, inspections.append)
    inspection = inspections[0]
    if inspection_callback is not None:
        inspection_callback(inspection)
    if price is None:
        return InstantGamingOffer(None, "Not found")
    if not inspection.product_url:
        return InstantGamingOffer(price, "Unknown")

    url = urljoin("https://www.instant-gaming.com/", inspection.product_url)
    parsed_url = urlsplit(url)
    if parsed_url.scheme != "https" or parsed_url.netloc != "www.instant-gaming.com":
        raise ValueError("Instant Gaming search returned an invalid product URL.")
    time.sleep(INSTANT_GAMING_REQUEST_DELAY_SECONDS)
    try:
        response, response_text = get_limited_response(
            session,
            url,
            params={},
            headers=HEADERS,
            timeout=20,
            allowed_hosts=frozenset({"www.instant-gaming.com", "instant-gaming.com"}),
        )
    except requests.exceptions.SSLError:
        raise
    except (
        requests.Timeout,
        requests.ConnectionError,
        requests.exceptions.ChunkedEncodingError,
        requests.exceptions.ContentDecodingError,
    ):
        return InstantGamingOffer(price, "Unknown")
    if response.status_code != 200:
        return InstantGamingOffer(price, "Unknown")
    parser = _AvailabilityParser()
    parser.feed(response_text)
    parser.close()
    if len(parser.values) == 1:
        if parser.values[0] in {
            "http://schema.org/InStock",
            "https://schema.org/InStock",
        }:
            return InstantGamingOffer(price, "In stock")
        if parser.values[0] in {
            "http://schema.org/OutOfStock",
            "https://schema.org/OutOfStock",
        }:
            return InstantGamingOffer(price, "Out of stock")
    return InstantGamingOffer(price, "Unknown")


def _get_price_with_session(
    game: str,
    session: HttpSession,
    currency: str,
    inspection_callback: Callable[[SearchHtmlInspection], None] | None = None,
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
    response, response_text = get_limited_response(
        session,
        url,
        params=params,
        headers=HEADERS,
        timeout=20,
        allowed_hosts=frozenset({"www.instant-gaming.com", "instant-gaming.com"}),
    )
    if response.status_code != 200:
        response.close()
        raise requests.HTTPError(
            f"Instant Gaming returned HTTP {response.status_code} for {game!r}."
        )
    inspection = inspect_search_html(response_text, game, currency)
    if inspection_callback is not None:
        inspection_callback(inspection)
    return inspection.price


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
