"""Tests for dashboard startup and frozen-console detachment."""

import csv
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from tkinter import Event, Misc
from unittest.mock import Mock, patch

import dashboard
from csv_export import FIELDNAMES, write_prices_to_csv


class DashboardTests(unittest.TestCase):
    def test_default_window_width_fits_columns_without_exceeding_screen(self) -> None:
        for screen_width, expected in (
            (1920, dashboard.DEFAULT_WINDOW_WIDTH),
            (1024, 1024),
        ):
            with self.subTest(screen_width=screen_width):
                self.assertEqual(dashboard.initial_window_width(screen_width), expected)

        columns_width = 240 + (len(dashboard.PriceDashboard.columns) - 1) * 135
        self.assertLessEqual(columns_width + 56 + 18, dashboard.DEFAULT_WINDOW_WIDTH)

    def test_clicking_outside_empty_search_clears_its_focus(self) -> None:
        window = Mock(spec=dashboard.PriceDashboard)
        search = Mock()
        window.search = search
        window.search_var = Mock()
        window.search_var.get.return_value = ""
        window.focus_get.return_value = search
        event: Event[Misc] = Event()
        event.widget = Mock()

        dashboard.PriceDashboard.clear_empty_search_focus(window, event)

        window.focus_set.assert_called_once_with()

    def test_search_focus_is_preserved_when_clicking_inside_or_search_is_nonempty(
        self,
    ) -> None:
        window = Mock(spec=dashboard.PriceDashboard)
        search = Mock()
        window.search = search
        window.search_var = Mock()
        window.focus_get.return_value = search
        event: Event[Misc] = Event()

        for widget, text in ((search, ""), (Mock(), "Pragmata")):
            with self.subTest(text=text):
                event.widget = widget
                window.search_var.get.return_value = text
                dashboard.PriceDashboard.clear_empty_search_focus(window, event)
                window.focus_set.assert_not_called()

    def test_click_does_not_override_focus_on_another_control(self) -> None:
        window = Mock(spec=dashboard.PriceDashboard)
        window.search = Mock()
        window.search_var = Mock()
        window.search_var.get.return_value = ""
        window.focus_get.return_value = Mock()
        event: Event[Misc] = Event()
        event.widget = Mock()

        dashboard.PriceDashboard.clear_empty_search_focus(window, event)

        window.focus_set.assert_not_called()

    def test_comparison_distinguishes_missing_equal_and_higher_prices(self) -> None:
        self.assertEqual(dashboard.comparison_display("20.00€", "", False), ("—", ""))
        self.assertEqual(
            dashboard.comparison_display("Not found", "20.00€", False),
            ("—", "not_found"),
        )
        self.assertEqual(dashboard.comparison_display("20€", "20€", False), ("No", ""))
        self.assertEqual(
            dashboard.comparison_display("21€", "20€", False), ("No", "higher")
        )
        self.assertEqual(
            dashboard.comparison_display("19€", "20€", True), ("Yes", "cheaper")
        )

    def test_reads_exported_english_schema_and_calculates_savings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            write_prices_to_csv([("Example", "20€", "15€", "25€", "In stock")], path)
            rows = dashboard.read_csv(path)

        self.assertEqual(rows[0]["Overall Savings"], "10.00€")
        self.assertEqual(rows[0]["Instant Gaming Savings %"], "40.00%")
        window = Mock(spec=dashboard.PriceDashboard)
        window.rows = rows
        window.search_var = Mock()
        window.search_var.get.return_value = ""
        window.filter_var = Mock()
        window.filter_var.get.return_value = "All games"
        window.sort_column = None
        window.tree = Mock()
        window.tree.get_children.return_value = ()
        window.status_label = Mock()
        window.csv_path = path

        dashboard.PriceDashboard._render_table(window)  # pyright: ignore[reportPrivateUsage]

        self.assertEqual(
            window.tree.insert.call_args.kwargs["values"],
            (
                "Example",
                "20€",
                "25€",
                "20.00%",
                "15€",
                "In stock",
                "Yes",
                "10.00€",
                "40.00%",
            ),
        )
        metrics = dashboard.calculate_metrics(rows)
        self.assertEqual(metrics["cheaper"][0], "1")
        self.assertEqual(metrics["average"][0], "40.0%")
        self.assertEqual(metrics["best"], ("40.0%", "Example"))

    def test_rejects_csv_with_missing_columns(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "old.csv"
            path.write_text(
                "Game Name,Ersparnis absolut\nExample,10.00€\n", encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, "missing required columns"):
                dashboard.read_csv(path)

    def test_old_csv_without_availability_requires_new_scan(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "old.csv"
            with path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(
                    [
                        field
                        for field in FIELDNAMES
                        if field != "Instant Gaming Availability"
                    ]
                )
            with self.assertRaisesRegex(ValueError, "Instant Gaming Availability"):
                dashboard.read_csv(path)

    def test_english_filters_and_search_select_expected_rows(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            write_prices_to_csv(
                [
                    ("Cheaper", "20€", "15€", "", "In stock"),
                    ("Higher", "20€", "25€", "", "In stock"),
                    ("Missing", "20€", "Not found", ""),
                ],
                path,
            )
            rows = dashboard.read_csv(path)

        for selected, query, expected in (
            ("All games", "", ["Cheaper", "Higher", "Missing"]),
            ("IG cheaper", "", ["Cheaper"]),
            ("IG price available", "", ["Cheaper", "Higher"]),
            ("All games", "high", ["Higher"]),
        ):
            with self.subTest(selected=selected, query=query):
                window = Mock(spec=dashboard.PriceDashboard)
                window.rows = rows
                window.search_var = Mock()
                window.search_var.get.return_value = query
                window.filter_var = Mock()
                window.filter_var.get.return_value = selected
                window.sort_column = None
                window.tree = Mock()
                window.tree.get_children.return_value = ()
                window.status_label = Mock()
                window.csv_path = path

                dashboard.PriceDashboard._render_table(window)  # pyright: ignore[reportPrivateUsage]

                self.assertEqual(
                    [
                        call.kwargs["values"][0]
                        for call in window.tree.insert.call_args_list
                    ],
                    expected,
                )

    def test_ig_cheaper_filter_uses_the_same_normalization_as_metrics(self) -> None:
        rows = [
            {
                "Game Name": name,
                "IG better": value,
                "Instant Gaming Availability": "In stock",
            }
            for name, value in (
                ("True", " TRUE "),
                ("Yes", "yes"),
                ("One", "1"),
                ("Ja", " Ja "),
                ("No", "false"),
            )
        ]
        self.assertEqual(dashboard.calculate_metrics(rows)["cheaper"][0], "4")

        window = Mock(spec=dashboard.PriceDashboard)
        window.rows = rows
        window.search_var = Mock()
        window.search_var.get.return_value = ""
        window.filter_var = Mock()
        window.filter_var.get.return_value = "IG cheaper"
        window.sort_column = None
        window.tree = Mock()
        window.tree.get_children.return_value = ()
        window.status_label = Mock()
        window.csv_path = Path("prices.csv")

        dashboard.PriceDashboard._render_table(window)  # pyright: ignore[reportPrivateUsage]

        self.assertEqual(
            [call.kwargs["values"][0] for call in window.tree.insert.call_args_list],
            ["True", "Yes", "One", "Ja"],
        )

    def test_free_price_is_recognized_as_zero(self) -> None:
        self.assertEqual(dashboard.parse_number("Free"), 0.0)

    def test_localized_thousands_and_decimal_prices_are_parsed_consistently(
        self,
    ) -> None:
        for value, expected in (
            ("1.299€", 1299.0),
            ("$1,299", 1299.0),
            ("1.299,50€", 1299.5),
            ("$1,299.50", 1299.5),
            ("19,99€", 19.99),
            ("-10.50%", -10.5),
            ("Not found", None),
        ):
            with self.subTest(value=value):
                self.assertEqual(dashboard.parse_number(value), expected)

        self.assertEqual(
            dashboard.comparison_display("$1,299", "$200", False), ("No", "higher")
        )

    def test_sorting_prices_with_thousands_separators(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            write_prices_to_csv(
                [
                    ("High", "$1,299", "$1,400", "", "In stock"),
                    ("Low", "$200", "$100", "", "In stock"),
                ],
                path,
                currency="USD",
            )
            rows = dashboard.read_csv(path)

        for reverse, expected in ((False, ["Low", "High"]), (True, ["High", "Low"])):
            with self.subTest(reverse=reverse):
                window = Mock(spec=dashboard.PriceDashboard)
                window.rows = rows
                window.search_var = Mock()
                window.search_var.get.return_value = ""
                window.filter_var = Mock()
                window.filter_var.get.return_value = "All games"
                window.sort_column = "Steam Price"
                window.sort_reverse = reverse
                window.numeric_columns = dashboard.PriceDashboard.numeric_columns
                window.tree = Mock()
                window.tree.get_children.return_value = ()
                window.status_label = Mock()
                window.csv_path = path

                dashboard.PriceDashboard._render_table(window)  # pyright: ignore[reportPrivateUsage]

                self.assertEqual(
                    [
                        call.kwargs["values"][0]
                        for call in window.tree.insert.call_args_list
                    ],
                    expected,
                )

    def test_sorting_discounts_keeps_missing_values_last_in_both_directions(
        self,
    ) -> None:
        rows = [
            {
                "Game Name": "Low",
                "Instant Gaming Savings %": "10%",
                "Instant Gaming Availability": "In stock",
            },
            {"Game Name": "Missing", "Instant Gaming Savings %": ""},
            {
                "Game Name": "High",
                "Instant Gaming Savings %": "50%",
                "Instant Gaming Availability": "In stock",
            },
        ]

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            for reverse, expected in (
                (False, ["Low", "High", "Missing"]),
                (True, ["High", "Low", "Missing"]),
            ):
                with self.subTest(reverse=reverse):
                    window = Mock(spec=dashboard.PriceDashboard)
                    window.rows = rows
                    window.search_var = Mock()
                    window.search_var.get.return_value = ""
                    window.filter_var = Mock()
                    window.filter_var.get.return_value = "All games"
                    window.sort_column = "Instant Gaming Savings %"
                    window.sort_reverse = reverse
                    window.numeric_columns = dashboard.PriceDashboard.numeric_columns
                    window.tree = Mock()
                    window.tree.get_children.return_value = ()
                    window.status_label = Mock()
                    window.csv_path = path

                    dashboard.PriceDashboard._render_table(window)  # pyright: ignore[reportPrivateUsage]

                    self.assertEqual(
                        [
                            call.kwargs["values"][0]
                            for call in window.tree.insert.call_args_list
                        ],
                        expected,
                    )

    def test_out_of_stock_excluded_from_deals_filters_and_sorting(self) -> None:
        rows = [
            {
                "Game Name": "Sold out",
                "Instant Gaming Price": "1€",
                "Instant Gaming Availability": "Out of stock",
                "IG better": "True",
                "Instant Gaming Savings %": "90%",
            },
            {
                "Game Name": "Available",
                "Instant Gaming Price": "5€",
                "Instant Gaming Availability": "In stock",
                "IG better": "True",
                "Instant Gaming Savings %": "50%",
            },
        ]
        metrics = dashboard.calculate_metrics(rows)
        self.assertEqual(metrics["cheaper"][0], "1")
        self.assertEqual(metrics["best"], ("50.0%", "Available"))
        for selected, reverse, expected in (
            ("All games", False, ["Available", "Sold out"]),
            ("All games", True, ["Available", "Sold out"]),
            ("IG cheaper", False, ["Available"]),
            ("IG price available", False, ["Available"]),
        ):
            with self.subTest(selected=selected, reverse=reverse):
                window = Mock(spec=dashboard.PriceDashboard)
                window.rows = rows
                window.search_var = Mock()
                window.search_var.get.return_value = ""
                window.filter_var = Mock()
                window.filter_var.get.return_value = selected
                window.sort_column = "Instant Gaming Price"
                window.sort_reverse = reverse
                window.numeric_columns = dashboard.PriceDashboard.numeric_columns
                window.tree = Mock()
                window.tree.get_children.return_value = ()
                window.status_label = Mock()
                window.csv_path = Path("prices.csv")
                dashboard.PriceDashboard._render_table(window)  # pyright: ignore[reportPrivateUsage]
                self.assertEqual(
                    [
                        call.kwargs["values"][0]
                        for call in window.tree.insert.call_args_list
                    ],
                    expected,
                )
                if selected == "All games":
                    sold_out = window.tree.insert.call_args_list[-1].kwargs["values"]
                    self.assertEqual(sold_out[4:7], ("1€", "Out of stock", "—"))

    def test_detaches_console_after_frozen_dashboard_is_created(self) -> None:
        kernel32 = Mock()

        def detach_after_window_is_ready(
            _delay: int, callback: Callable[[], None]
        ) -> None:
            self.assertEqual(_delay, 250)
            callback()

        with (
            patch.object(dashboard.sys, "frozen", True, create=True),
            patch.object(dashboard.sys, "platform", "win32"),
            patch.object(dashboard, "PriceDashboard") as dashboard_class,
            patch.object(
                dashboard.ctypes, "WinDLL", return_value=kernel32
            ) as load_library,
        ):
            kernel32.GetConsoleWindow.return_value = 1
            kernel32.FreeConsole.return_value = 1
            dashboard_class.return_value.after.side_effect = (
                detach_after_window_is_ready
            )
            dashboard.launch_dashboard(Path("steam_prices.csv"))

        dashboard_class.return_value.after.assert_called_once()
        self.assertEqual(dashboard_class.return_value.after.call_args.args[0], 250)
        load_library.assert_called_once_with("kernel32", use_last_error=True)
        kernel32.FreeConsole.assert_called_once_with()
        dashboard_class.return_value.mainloop.assert_called_once()


if __name__ == "__main__":
    unittest.main()
