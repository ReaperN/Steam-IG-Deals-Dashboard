"""Tests for Instant Gaming Steam product matching and price parsing."""

import unittest
from pathlib import Path
from typing import cast
from unittest.mock import Mock, patch

import requests

from steam_deal_dashboard.pricing import (
    SearchHtmlInspection,
    extract_price_from_html,
    get_offer,
    get_price,
    inspect_search_html,
    parse_price,
)


def mock_response_text(response: object) -> str:
    return cast(requests.Response, response).text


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
    def setUp(self) -> None:
        patcher = patch(
            "steam_deal_dashboard.http_utils.read_response_text",
            side_effect=mock_response_text,
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_offer_reads_stock_from_the_selected_product_page(self) -> None:
        search = result(
            "Orwell: Keeping an Eye On You - PC (Steam)",
            "https://www.instant-gaming.com/en/2917-buy-orwell-steam/",
            "0.99€",
        )
        session = Mock()
        session.get.side_effect = [
            Mock(status_code=200, text=search),
            Mock(
                status_code=200,
                text='<meta itemprop="availability" '
                'content="http://schema.org/OutOfStock" />',
            ),
        ]

        offer = get_offer("Orwell: Keeping an Eye On You", session)

        self.assertEqual((offer.price, offer.availability), ("0.99€", "Out of stock"))
        self.assertEqual(session.get.call_count, 2)
        self.assertTrue(session.get.call_args.kwargs["stream"])

    def test_offer_marks_unrecognized_stock_as_unknown(self) -> None:
        session = Mock()
        session.get.side_effect = [
            Mock(status_code=200, text=result("Hades (Steam)", "/hades-steam/", "1€")),
            Mock(status_code=200, text="<html></html>"),
        ]
        offer = get_offer("Hades", session)
        self.assertEqual((offer.price, offer.availability), ("1€", "Unknown"))

    def test_product_page_network_failures_preserve_price(self) -> None:
        for failure in (
            Mock(status_code=429),
            Mock(status_code=500),
            requests.Timeout("timed out"),
            requests.ConnectionError("connection failed"),
        ):
            with self.subTest(failure=failure):
                session = Mock()
                session.get.side_effect = [
                    Mock(
                        status_code=200,
                        text=result("Hades (Steam)", "/hades-steam/", "1€"),
                    ),
                    failure,
                ]
                offer = get_offer("Hades", session)
                self.assertEqual((offer.price, offer.availability), ("1€", "Unknown"))

    def test_product_page_security_errors_still_abort(self) -> None:
        for failure in (
            ValueError("untrusted URL"),
            ValueError("HTTP response exceeded the size limit"),
            requests.TooManyRedirects("too many redirects"),
            requests.exceptions.SSLError("certificate verify failed"),
        ):
            with self.subTest(failure=failure):
                session = Mock()
                session.get.side_effect = [
                    Mock(
                        status_code=200,
                        text=result("Hades (Steam)", "/hades-steam/", "1€"),
                    ),
                    failure,
                ]
                with self.assertRaises(type(failure)):
                    get_offer("Hades", session)

    def test_search_network_failures_still_abort(self) -> None:
        session = Mock()
        session.get.side_effect = requests.Timeout("timed out")
        with self.assertRaises(requests.Timeout):
            get_offer("Hades", session)

    def test_offer_rejects_external_product_links(self) -> None:
        session = Mock()
        session.get.return_value = Mock(
            status_code=200,
            text=result("Hades (Steam)", "https://example.com/hades-steam/", "1€"),
        )
        with self.assertRaisesRegex(ValueError, "invalid product URL"):
            get_offer("Hades", session)
        self.assertEqual(session.get.call_count, 1)

    def test_offer_checks_the_exact_best_match_and_available_stock(self) -> None:
        session = Mock()
        session.get.side_effect = [
            Mock(
                status_code=200,
                text=result("Hades Deluxe Edition (Steam)", "/deluxe-steam/", "2€")
                + result("Hades (Steam)", "/hades-steam/", "3€"),
            ),
            Mock(
                status_code=200,
                text='<meta content="https://schema.org/InStock" '
                'itemprop="availability">',
            ),
        ]
        offer = get_offer("Hades", session)
        self.assertEqual((offer.price, offer.availability), ("3€", "In stock"))
        self.assertEqual(
            session.get.call_args.args[0], "https://www.instant-gaming.com/hades-steam/"
        )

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
        self.assertTrue(session.get.call_args.kwargs["stream"])

    def test_get_price_reports_search_structure_to_callback(self) -> None:
        session = Mock()
        session.get.return_value = Mock(
            status_code=200,
            text=result("Hades - PC (Steam)", "/hades-pc-steam/", "19.30€"),
        )
        inspections: list[SearchHtmlInspection] = []

        price = get_price("Hades", session, inspection_callback=inspections.append)

        self.assertEqual(price, "19.30€")
        self.assertEqual(
            inspections,
            [SearchHtmlInspection("19.30€", 1, 1, 1, 1, "/hades-pc-steam/")],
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

    def test_ignores_lower_scoring_invalid_price_after_exact_match(self) -> None:
        html = "".join(
            (
                result("Hades - PC (Steam)", "/hades-pc-steam/", "19.30€"),
                result(
                    "Hades Deluxe Edition - PC (Steam)",
                    "/hades-deluxe-steam/",
                    "$24.99",
                ),
            )
        )

        self.assertEqual(extract_price_from_html(html, "Hades"), "19.30€")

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

    def test_parses_result_attributes_independent_of_order_and_quote_style(
        self,
    ) -> None:
        html = (
            "<article data-id='1' class='result item'>"
            "<a href='/1-buy-hades-pc-steam/' class='cover'></a>"
            "<span title='Hades - PC (Steam)' data-kind='game' class='title'>"
            "Hades</span>"
            "<div data-currency='EUR' class='price'>19.30&nbsp;€</div>"
            "</article>"
        )

        self.assertEqual(extract_price_from_html(html, "Hades"), "19.30€")

    def test_parses_price_when_container_has_nested_divs(self) -> None:
        html = (
            '<article class="item">'
            '<a href="/hades-pc-steam/"></a>'
            '<span class="title">Hades - PC (Steam)</span>'
            '<div class="price"><div class="currency-icon"></div>'
            "19.30&nbsp;€</div>"
            "</article>"
        )

        self.assertEqual(extract_price_from_html(html, "Hades"), "19.30€")

    def test_selects_first_parseable_price_element(self) -> None:
        html = (
            '<article class="item">'
            '<a href="/hades-pc-steam/"></a>'
            '<span class="title">Hades - PC (Steam)</span>'
            '<div class="price">Bonus</div>'
            '<div class="price">19.30&nbsp;€</div>'
            "</article>"
        )

        inspection = inspect_search_html(html, "Hades")

        self.assertEqual(inspection.price, "19.30€")
        self.assertEqual(inspection.price_elements, 2)

    def test_parses_multiline_tag_with_greater_than_in_attribute(self) -> None:
        html = (
            '<article\n data-note="value > marker"\n class="item">'
            '<a href="/hades-pc-steam/"></a>'
            '<span class="title">Hades - PC (Steam)</span>'
            '<div class="price">19.30&nbsp;€</div>'
            "</article>"
        )

        self.assertEqual(extract_price_from_html(html, "Hades"), "19.30€")

    def test_keeps_outer_result_active_across_nested_articles(self) -> None:
        html = (
            '<article class="item">'
            '<a href="/hades-pc-steam/"></a>'
            '<span class="title">Hades - PC (Steam)</span>'
            '<article class="recommendation">Related games</article>'
            '<div class="price">19.30&nbsp;€</div>'
            "</article>"
        )

        self.assertEqual(extract_price_from_html(html, "Hades"), "19.30€")

    def test_parses_recorded_instant_gaming_fixture(self) -> None:
        fixture_path = (
            Path(__file__).parent / "fixtures" / "instant_gaming_search_hades.html"
        )
        inspection = inspect_search_html(
            fixture_path.read_text(encoding="utf-8"), "Hades"
        )

        self.assertEqual(inspection.price, "19.30€")
        self.assertEqual(
            (
                inspection.result_blocks,
                inspection.title_elements,
                inspection.title_matches,
                inspection.price_elements,
            ),
            (1, 1, 1, 1),
        )

    def test_inspection_distinguishes_empty_results_from_missing_price_markup(
        self,
    ) -> None:
        no_results = inspect_search_html(
            "<html><body>No results</body></html>", "Hades"
        )
        no_match = inspect_search_html(
            result(
                "Doom Eternal - PC (Steam)",
                "/doom-eternal-pc-steam/",
                "19.99€",
            ),
            "Hades",
        )
        missing_price = inspect_search_html(
            '<article class="item"><a href="/hades-pc-steam/"></a>'
            '<span class="title" title="Hades - PC (Steam)">Hades</span></article>',
            "Hades",
        )

        self.assertEqual(
            (
                no_results.result_blocks,
                no_results.title_elements,
                no_results.title_matches,
                no_results.price_elements,
            ),
            (0, 0, 0, 0),
        )
        self.assertEqual(
            (
                no_match.result_blocks,
                no_match.title_elements,
                no_match.title_matches,
                no_match.price_elements,
            ),
            (1, 1, 0, 0),
        )
        self.assertEqual(
            (
                missing_price.result_blocks,
                missing_price.title_elements,
                missing_price.title_matches,
                missing_price.price_elements,
            ),
            (1, 1, 1, 0),
        )


class ProductStreamTests(unittest.TestCase):
    def test_broken_product_stream_preserves_price_and_closes_response(self) -> None:
        for error in (
            requests.exceptions.ChunkedEncodingError("incomplete body"),
            requests.exceptions.ContentDecodingError("invalid encoding"),
        ):
            with self.subTest(error=error):
                search = result("Hades (Steam)", "/hades-steam/", "1€")
                search_response = Mock(status_code=200, headers={}, encoding="utf-8")
                search_response.iter_content.return_value = [search.encode("utf-8")]
                product_response = Mock(status_code=200, headers={}, encoding="utf-8")
                product_response.iter_content.side_effect = error
                session = Mock()
                session.get.side_effect = [search_response, product_response]

                with patch("steam_deal_dashboard.pricing.time.sleep"):
                    offer = get_offer("Hades", session)

                self.assertEqual((offer.price, offer.availability), ("1€", "Unknown"))
                product_response.close.assert_called_once_with()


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
