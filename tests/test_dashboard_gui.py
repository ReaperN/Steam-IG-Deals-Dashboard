"""Opt-in integration tests using real Tkinter widgets and temporary CSV data."""

import os
import tempfile
import unittest
from pathlib import Path
from tkinter import ttk

from csv_export import write_prices_to_csv
from dashboard import PriceDashboard


@unittest.skipUnless(
    os.environ.get("DASHBOARD_GUI_TESTS") == "1",
    "Set DASHBOARD_GUI_TESTS=1 to run the Tkinter integration tests",
)
class DashboardGuiTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "prices.csv"
        write_prices_to_csv(
            [
                ("Cheaper", "20€", "15€", "", "In stock"),
                ("Higher", "30€", "35€", "", "In stock"),
                ("Missing", "10€", "Not found", ""),
            ],
            path,
        )
        self.window = PriceDashboard(path)
        self.addCleanup(self.window.destroy)
        self.window.withdraw()
        self.window.update_idletasks()

    def visible_games(self) -> list[str]:
        return [
            str(self.window.tree.set(item, "Game Name"))
            for item in self.window.tree.get_children()
        ]

    def test_search_and_filter_update_real_widgets(self) -> None:
        self.assertEqual(self.visible_games(), ["Cheaper", "Higher", "Missing"])
        self.assertEqual(self.window.metric_values["cheaper"].cget("text"), "1")

        self.window.search.insert(0, "higher")
        self.assertEqual(self.visible_games(), ["Higher"])

        filter_widget = next(
            widget
            for widget in self.window.search.master.winfo_children()
            if isinstance(widget, ttk.Combobox)
        )
        filter_widget.current(1)
        self.assertEqual(self.visible_games(), [])

        self.window.search.delete(0, "end")
        self.assertEqual(self.visible_games(), ["Cheaper"])
        item = self.window.tree.get_children()[0]
        self.assertEqual(self.window.tree.set(item, "IG better"), "Yes")
        self.assertEqual(
            self.window.status_label.cget("text"), "1 of 3 games · prices.csv"
        )

        filter_widget.current(2)
        self.assertEqual(self.visible_games(), ["Cheaper", "Higher"])

    def test_price_heading_sorts_in_both_directions(self) -> None:
        command = str(self.window.tree.heading("Steam Price", "command"))
        self.window.tk.call(command)
        self.assertEqual(self.visible_games(), ["Missing", "Cheaper", "Higher"])

        self.window.tk.call(command)
        self.assertEqual(self.visible_games(), ["Higher", "Cheaper", "Missing"])
