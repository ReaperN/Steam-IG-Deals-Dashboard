"""Opt-in smoke test for the live Instant Gaming search."""

import os
import unittest

from steam_deal_dashboard.pricing import get_price


@unittest.skipUnless(
    os.environ.get("LIVE_SMOKE_TESTS") == "1",
    "Set LIVE_SMOKE_TESTS=1 to test the live Instant Gaming search",
)
class LiveSmokeTests(unittest.TestCase):
    def test_instant_gaming_search_finds_a_steam_price(self) -> None:
        self.assertIsNotNone(
            get_price("Hades", currency="EUR"),
            "No matching Steam price found; the offer or search markup "
            "may have changed.",
        )
