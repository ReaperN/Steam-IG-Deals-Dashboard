"""Tests for Steam Wishlist Calculator API responses."""

import json
import unittest
from unittest.mock import MagicMock, patch

import requests

from steam_deal_dashboard.wishlist import (
    extract_wishlist_rows,
    wishlist_url_for_profile,
)


def make_response(
    status_code: int,
    text: str = "",
    payload: object | None = None,
) -> MagicMock:
    response = MagicMock()
    response.status_code = status_code
    if payload is not None:
        text = json.dumps(payload, ensure_ascii=False)
    response.text = text
    response.encoding = "utf-8"
    response.headers = {"Content-Length": str(len(text.encode("utf-8")))}
    response.iter_content.return_value = [text.encode("utf-8")]
    if status_code >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(text)
    return response


class WishlistApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.session = MagicMock()
        self.session.__enter__.return_value = self.session

    def test_resolves_vanity_url_and_maps_pricing_fields(self) -> None:
        self.session.get.side_effect = [
            make_response(200, "76561198012345678"),
            make_response(
                200,
                payload=[
                    {
                        "appid": 10,
                        "storeItem": {
                            "name": "Example Game",
                            "bestPurchaseOption": {
                                "formattedFinalPrice": "9,99€",
                                "formattedOriginalPrice": "19,99€",
                            },
                        },
                    },
                    {
                        "appid": 20,
                        "storeItem": {
                            "name": "Free Game",
                            "isFree": True,
                        },
                    },
                ],
            ),
        ]

        with patch(
            "steam_deal_dashboard.wishlist.requests.Session", return_value=self.session
        ):
            rows = extract_wishlist_rows(
                wishlist_url_for_profile("https://steamcommunity.com/id/example/")
            )

        self.assertEqual(
            rows,
            [
                {
                    "Game Name": "Example Game",
                    "Steam Price": "9,99€",
                    "Original Steam Price": "19,99€",
                },
                {
                    "Game Name": "Free Game",
                    "Steam Price": "Free",
                    "Original Steam Price": "",
                },
            ],
        )
        self.assertEqual(
            self.session.get.call_args_list[0].kwargs["params"],
            {"vanityUrl": "example"},
        )
        self.assertTrue(self.session.get.call_args_list[0].kwargs["stream"])
        self.assertEqual(
            self.session.get.call_args_list[1].kwargs["params"],
            {"steamId": "76561198012345678", "countryCode": "DE"},
        )

    def test_uses_german_prices_and_handles_private_wishlist(self) -> None:
        self.session.get.side_effect = [
            make_response(400, "Wishlist Empty or Private"),
        ]

        with (
            patch(
                "steam_deal_dashboard.wishlist.requests.Session",
                return_value=self.session,
            ),
            patch("builtins.print"),
        ):
            rows = extract_wishlist_rows(
                wishlist_url_for_profile(
                    "https://steamcommunity.com/profiles/76561198012345678/"
                )
            )

        self.assertEqual(rows, [])
        self.assertEqual(self.session.get.call_count, 1)
        self.assertEqual(
            self.session.get.call_args_list[0].kwargs["params"],
            {"steamId": "76561198012345678", "countryCode": "DE"},
        )

    def test_rejects_non_calculator_wishlist_urls(self) -> None:
        with self.assertRaises(ValueError):
            extract_wishlist_rows("https://example.com/wishlist/example")

    def test_passes_selected_country_to_wishlist_api(self) -> None:
        self.session.get.return_value = make_response(200, payload=[])
        with patch(
            "steam_deal_dashboard.wishlist.requests.Session", return_value=self.session
        ):
            extract_wishlist_rows(
                wishlist_url_for_profile("76561198012345678"), country_code="US"
            )
        self.assertEqual(
            self.session.get.call_args.kwargs["params"],
            {"steamId": "76561198012345678", "countryCode": "US"},
        )

    def test_rejects_unexpected_api_response_shape(self) -> None:
        self.session.get.side_effect = [
            make_response(200, payload={"unexpected": []}),
        ]

        with (
            patch(
                "steam_deal_dashboard.wishlist.requests.Session",
                return_value=self.session,
            ),
            self.assertRaisesRegex(TypeError, "invalid data format"),
        ):
            extract_wishlist_rows(
                wishlist_url_for_profile(
                    "https://steamcommunity.com/profiles/76561198012345678/"
                )
            )

    def test_rejects_invalid_country_and_vanity_resolution_payload(self) -> None:
        with self.assertRaisesRegex(ValueError, "two letters"):
            extract_wishlist_rows(
                wishlist_url_for_profile("76561198012345678"), country_code="D"
            )

        self.session.get.return_value = make_response(200, "not-a-steam-id")
        with (
            patch(
                "steam_deal_dashboard.wishlist.requests.Session",
                return_value=self.session,
            ),
            self.assertRaisesRegex(ValueError, "vanity URL"),
        ):
            extract_wishlist_rows(wishlist_url_for_profile("example"))

    def test_retries_transient_failures_and_sleeps_between_attempts(self) -> None:
        self.session.get.side_effect = [
            make_response(500, "temporary"),
            make_response(200, payload=[]),
        ]
        with (
            patch(
                "steam_deal_dashboard.wishlist.requests.Session",
                return_value=self.session,
            ),
            patch("steam_deal_dashboard.wishlist.time.sleep") as sleep,
        ):
            rows = extract_wishlist_rows(wishlist_url_for_profile("76561198012345678"))

        self.assertEqual(rows, [])
        sleep.assert_called_once()

    def test_retries_network_errors_until_the_final_attempt(self) -> None:
        self.session.get.side_effect = [
            requests.ConnectionError("temporary"),
            requests.ConnectionError("final"),
        ]
        with (
            patch(
                "steam_deal_dashboard.wishlist.requests.Session",
                return_value=self.session,
            ),
            patch("steam_deal_dashboard.wishlist.time.sleep"),
            self.assertRaises(requests.ConnectionError),
        ):
            extract_wishlist_rows(wishlist_url_for_profile("76561198012345678"))

    def test_rejects_invalid_item_store_and_purchase_shapes(self) -> None:
        for payload in (
            ["not-an-object"],
            [{"storeItem": "invalid"}],
            [{"storeItem": {"bestPurchaseOption": "invalid"}}],
        ):
            with self.subTest(payload=payload):
                self.session.get.return_value = make_response(200, payload=payload)
                with (
                    patch(
                        "steam_deal_dashboard.wishlist.requests.Session",
                        return_value=self.session,
                    ),
                    self.assertRaises(TypeError),
                ):
                    extract_wishlist_rows(wishlist_url_for_profile("76561198012345678"))

    def test_rejects_invalid_json_and_deduplicates_appids(self) -> None:
        self.session.get.return_value = make_response(200, "{invalid")
        with (
            patch(
                "steam_deal_dashboard.wishlist.requests.Session",
                return_value=self.session,
            ),
            self.assertRaisesRegex(ValueError, "valid JSON"),
        ):
            extract_wishlist_rows(wishlist_url_for_profile("76561198012345678"))

        self.session.get.return_value = make_response(
            200,
            payload=[
                {"appid": 1, "storeItem": {"name": "Duplicate"}},
                {"appid": 1, "storeItem": {"name": "Duplicate"}},
                {"appid": 2, "storeItem": {"name": "Duplicate"}},
                {"appid": 3, "storeItem": {"name": " "}},
                {"appid": 4},
                {"storeItem": {"name": "Duplicate"}},
                {"storeItem": {"name": "Duplicate"}},
            ],
        )
        with patch(
            "steam_deal_dashboard.wishlist.requests.Session", return_value=self.session
        ):
            rows = extract_wishlist_rows(wishlist_url_for_profile("76561198012345678"))
        self.assertEqual(
            rows,
            [
                {
                    "Game Name": "Duplicate",
                    "Steam Price": "",
                    "Original Steam Price": "",
                },
                {
                    "Game Name": "Duplicate",
                    "Steam Price": "",
                    "Original Steam Price": "",
                },
                {
                    "Game Name": "Game Unlisted On Steam",
                    "Steam Price": "",
                    "Original Steam Price": "",
                },
                {
                    "Game Name": "Game Unlisted On Steam",
                    "Steam Price": "",
                    "Original Steam Price": "",
                },
                {
                    "Game Name": "Duplicate",
                    "Steam Price": "",
                    "Original Steam Price": "",
                },
                {
                    "Game Name": "Duplicate",
                    "Steam Price": "",
                    "Original Steam Price": "",
                },
            ],
        )


if __name__ == "__main__":
    unittest.main()
