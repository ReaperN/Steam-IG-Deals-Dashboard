"""Tests for Instant Gaming Steam product matching and price parsing."""

import unittest
from unittest.mock import Mock

import requests

from steam_prices.pricing import extract_price_from_html, get_price, parse_price


def result(title: str, url: str, price: str) -> str:
    """Build a minimal Instant Gaming search result."""
    return (
        f'<article class="item">'
        f'<a class="cover" href="{url}"></a>'
        f'<span class="title" title="{title}">{title}</span>'
        f'<div class="price">{price}</div>'
        f"</article>"
    )


class InstantGamingMatchingTests(unittest.TestCase):
    def test_requests_only_steam_results(self) -> None:
        response = Mock(
            status_code=200,
            text=result(
                "Hades - PC (Steam)",
                "https://www.instant-gaming.com/1-buy-hades-pc-steam/",
                "19.30&nbsp;€",
            ),
        )
        session = Mock()
        session.get.return_value = response

        self.assertEqual(get_price("Hades", session), "19.30€")
        self.assertEqual(
            session.get.call_args.kwargs["params"],
            {"q": "Hades", "ajax": 1, "type[]": "Steam", "currency": "EUR"},
        )
        self.assertEqual(
            session.get.call_args.kwargs["headers"]["Accept-Language"], "en-US,en;q=0.9"
        )

    def test_http_failure_is_not_reported_as_missing_offer(self) -> None:
        session = Mock()
        session.get.return_value = Mock(status_code=429)

        with self.assertRaisesRegex(requests.HTTPError, "429"):
            get_price("Hades", session)

    def test_rejects_non_euro_price_even_when_euro_was_requested(self) -> None:
        item = result(
            "Hades - PC (Steam)",
            "https://www.instant-gaming.com/1-buy-hades-pc-steam/",
            "$19.99",
        )
        with self.assertRaisesRegex(ValueError, "currency"):
            extract_price_from_html(item, "Hades")

    def test_selects_exact_steam_title_over_other_platforms_and_editions(self) -> None:
        html = "".join(
            (
                result(
                    "Elden Ring Shadow of the Erdtree Edition",
                    "https://www.instant-gaming.com/1-buy-elden-ring-shadow-of-the-erdtree-edition-pc-steam/",
                    "62.59&nbsp;€",
                ),
                result(
                    "Elden Ring - XBOX One",
                    "https://www.instant-gaming.com/2-buy-elden-ring-xbox/",
                    "49.59&nbsp;€",
                ),
                result(
                    "Elden Ring - PC (Steam)",
                    "https://www.instant-gaming.com/3-buy-elden-ring-pc-steam/",
                    "39.29&nbsp;€",
                ),
            )
        )

        self.assertEqual(extract_price_from_html(html, "Elden Ring"), "39.29€")

    def test_ignores_non_steam_products_even_when_the_title_matches(self) -> None:
        html = "".join(
            (
                result(
                    "Cyberpunk 2077 - XBOX One",
                    "https://www.instant-gaming.com/1-buy-cyberpunk-xbox/",
                    "18.09&nbsp;€",
                ),
                result(
                    "Cyberpunk 2077 - PC (GOG.com)",
                    "https://www.instant-gaming.com/2-buy-cyberpunk-pc-gog-com/",
                    "31.39&nbsp;€",
                ),
            )
        )

        self.assertIsNone(extract_price_from_html(html, "Cyberpunk 2077"))

    def test_allows_an_edition_suffix_when_it_is_the_only_steam_match(self) -> None:
        html = result(
            "Hades Deluxe Edition - PC (Steam)",
            "https://www.instant-gaming.com/1-buy-hades-deluxe-edition-pc-steam/",
            "24.99&nbsp;€",
        )

        self.assertEqual(extract_price_from_html(html, "Hades"), "24.99€")

    def test_does_not_match_a_sequel_by_title_prefix(self) -> None:
        html = result(
            "Doom Eternal - PC (Steam)",
            "https://www.instant-gaming.com/1-buy-doom-eternal-pc-steam/",
            "19.99&nbsp;€",
        )

        self.assertIsNone(extract_price_from_html(html, "Doom"))

    def test_does_not_match_similar_multitoken_sequel(self) -> None:
        item = result(
            "Batman Arkham City - PC (Steam)",
            "https://www.instant-gaming.com/1-buy-batman-arkham-city-pc-steam/",
            "19.99&nbsp;€",
        )
        self.assertIsNone(extract_price_from_html(item, "Batman Arkham"))

    def test_matches_non_latin_title(self) -> None:
        item = result(
            "東京 - PC (Steam)",
            "https://www.instant-gaming.com/1-buy-game-pc-steam/",
            "19.99&nbsp;€",
        )
        self.assertEqual(extract_price_from_html(item, "東京"), "19.99€")

    def test_ignores_trademark_symbols_in_title(self) -> None:
        item = result(
            "LEGO Batman: Legacy of the Dark Knight - PC (Steam)",
            "https://www.instant-gaming.com/1-buy-lego-batman-pc-steam/",
            "36.59&nbsp;€",
        )
        self.assertEqual(
            extract_price_from_html(item, "LEGO® Batman™: Legacy of the Dark Knight"),
            "36.59€",
        )

    def test_requests_and_parses_selected_currency(self) -> None:
        session = Mock()
        session.get.return_value = Mock(
            status_code=200,
            text=result("Hades - PC (Steam)", "/hades-pc-steam/", "$21.02"),
        )
        self.assertEqual(get_price("Hades", session, currency="USD"), "$21.02")
        self.assertEqual(session.get.call_args.kwargs["params"]["currency"], "USD")

    def test_accepts_steam_marker_in_title_without_platform_suffix_format(self) -> None:
        html = result(
            "Hades (Steam)",
            "https://www.instant-gaming.com/1-buy-hades/",
            "19.30&nbsp;€",
        )

        self.assertEqual(extract_price_from_html(html, "Hades"), "19.30€")


class PriceParsingTests(unittest.TestCase):
    def test_euro_prices_and_free_games(self) -> None:
        for text, expected in (
            ("19,99€", 19.99),
            ("€19.99", 19.99),
            ("1.299,99 €", 1299.99),
            ("1,299.99 EUR", 1299.99),
            ("Free", 0.0),
        ):
            with self.subTest(text=text):
                self.assertEqual(parse_price(text), expected)

    def test_rejects_non_euro_or_ambiguous_prices(self) -> None:
        for text in ("$19.99", "19.99 USD", "19.99"):
            with (
                self.subTest(text=text),
                self.assertRaisesRegex(ValueError, "currency"),
            ):
                parse_price(text)

    def test_distinguishes_steam_dollar_currencies(self) -> None:
        self.assertEqual(parse_price("C$ 79.99", currency="CAD"), 79.99)
        self.assertEqual(parse_price("$29.99", currency="CAD", source="instant"), 29.99)
        with self.assertRaisesRegex(ValueError, "currency"):
            parse_price("$59.99", currency="CAD")

    def test_rejects_mismatched_currencies(self) -> None:
        with self.assertRaisesRegex(ValueError, "currency"):
            parse_price("19.99€", currency="USD")

    def test_ambiguous_kroner_requires_matching_steam_region(self) -> None:
        self.assertEqual(
            parse_price("100,00 kr", currency="NOK", country_code="NO"), 100.0
        )
        with self.assertRaisesRegex(ValueError, "currency"):
            parse_price("100,00 kr", currency="NOK", country_code="SE")


if __name__ == "__main__":
    unittest.main()
