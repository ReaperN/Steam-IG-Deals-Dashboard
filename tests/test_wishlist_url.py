"""Tests for Steam profile identifier normalization."""

import unittest

from steam_deal_dashboard.wishlist import wishlist_url_for_profile


class WishlistUrlTests(unittest.TestCase):
    def test_builds_calculator_url_from_vanity_profile(self) -> None:
        self.assertEqual(
            wishlist_url_for_profile("https://steamcommunity.com/id/Example_User/"),
            "https://www.steamwishlistcalculator.com/wishlist/Example_User",
        )

    def test_builds_calculator_url_from_numeric_profile(self) -> None:
        self.assertEqual(
            wishlist_url_for_profile(
                "https://steamcommunity.com/profiles/76561198012345678/"
            ),
            "https://www.steamwishlistcalculator.com/wishlist/76561198012345678",
        )

    def test_rejects_non_steam_profile_urls(self) -> None:
        with self.assertRaises(ValueError):
            wishlist_url_for_profile("https://example.com/id/Example_User/")

    def test_accepts_profile_url_without_scheme(self) -> None:
        self.assertEqual(
            wishlist_url_for_profile("steamcommunity.com/id/Example_User"),
            "https://www.steamwishlistcalculator.com/wishlist/Example_User",
        )

    def test_accepts_bare_vanity_identifier(self) -> None:
        self.assertEqual(
            wishlist_url_for_profile("Example_User"),
            "https://www.steamwishlistcalculator.com/wishlist/Example_User",
        )

    def test_accepts_bare_numeric_steam_id(self) -> None:
        self.assertEqual(
            wishlist_url_for_profile("76561198012345678"),
            "https://www.steamwishlistcalculator.com/wishlist/76561198012345678",
        )

    def test_invalid_numeric_profile_reports_error_in_english(self) -> None:
        with self.assertRaisesRegex(ValueError, "must contain 17 digits"):
            wishlist_url_for_profile("https://steamcommunity.com/profiles/123/")


if __name__ == "__main__":
    unittest.main()
