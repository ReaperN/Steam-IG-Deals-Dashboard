"""Tests for dashboard startup and frozen-console detachment."""

import csv
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from tkinter import Event, Misc
from unittest.mock import Mock, patch

from steam_deal_dashboard import dashboard
from steam_deal_dashboard.csv_export import FIELDNAMES, write_prices_to_csv


class DashboardTests(unittest.TestCase):
    def test_dark_titlebar_uses_legacy_attribute_when_needed(self) -> None:
        user32 = Mock()
        user32.GetParent.return_value = 123
        dwm = Mock()
        dwm.DwmSetWindowAttribute.side_effect = [-1, 0]
        with (
            patch.object(dashboard.sys, "platform", "win32"),
            patch.object(
                dashboard.ctypes,
                "WinDLL",
                side_effect=[user32, dwm],
                create=True,
            ),
        ):
            dashboard._set_dark_titlebar(456)  # pyright: ignore[reportPrivateUsage]
        self.assertEqual(
            [call.args[1] for call in dwm.DwmSetWindowAttribute.call_args_list],
            [20, 19],
        )

    def test_dark_titlebar_reports_unsupported_windows(self) -> None:
        user32 = Mock()
        user32.GetParent.return_value = 123
        dwm = Mock()
        dwm.DwmSetWindowAttribute.return_value = -1
        with (
            patch.object(dashboard.sys, "platform", "win32"),
            patch.object(
                dashboard.ctypes,
                "WinDLL",
                side_effect=[user32, dwm],
                create=True,
            ),
            self.assertLogs("steam_deal_dashboard.dashboard", level="WARNING") as logs,
        ):
            dashboard._set_dark_titlebar(456)  # pyright: ignore[reportPrivateUsage]
        self.assertIn("could not enable", logs.output[0])

    def test_normalize_handles_missing_blank_and_regular_values(self) -> None:
        self.assertEqual(dashboard.normalize(None), "—")
        self.assertEqual(dashboard.normalize("  "), "—")
        self.assertEqual(dashboard.normalize("  Hades  "), "Hades")

    def test_read_csv_supports_utf8_cp1252_and_latin1(self) -> None:
        header = ",".join(dashboard.FIELDNAMES)
        for encoding, game in (
            ("utf-8-sig", "Über"),
            ("cp1252", "Été"),
        ):
            with self.subTest(encoding=encoding):
                with tempfile.TemporaryDirectory() as directory:
                    path = Path(directory) / "prices.csv"
                    line = ",".join(
                        game if index == 0 else ""
                        for index in range(len(dashboard.FIELDNAMES))
                    )
                    path.write_text(f"{header}\n{line}\n", encoding=encoding)
                    rows = dashboard.read_csv(path)
                self.assertEqual(rows[0]["Game Name"], game)

    def test_read_csv_accepts_extra_columns(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            path.write_text(
                ",".join((*dashboard.FIELDNAMES, "Extra"))
                + "\n"
                + ",".join(["Example"] + [""] * len(dashboard.FIELDNAMES))
                + "\n",
                encoding="utf-8",
            )
            rows = dashboard.read_csv(path)
        self.assertEqual(rows[0]["Game Name"], "Example")

    def test_read_csv_uses_latin1_after_utf8_and_cp1252_fail(self) -> None:
        header = ",".join(dashboard.FIELDNAMES).encode("ascii")
        row = b"\x81" + b"," * (len(dashboard.FIELDNAMES) - 1)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            path.write_bytes(header + b"\n" + row + b"\n")
            rows = dashboard.read_csv(path)
        self.assertEqual(rows[0]["Game Name"], "\x81")

    def test_default_window_width_fits_columns_without_exceeding_screen(self) -> None:
        for screen_width, expected in (
            (1920, dashboard.DEFAULT_WINDOW_WIDTH),
            (1024, 1024),
        ):
            with self.subTest(screen_width=screen_width):
                self.assertEqual(dashboard.initial_window_width(screen_width), expected)

        columns_width = 240 + 180 + (len(dashboard.PriceDashboard.columns) - 2) * 135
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

    def test_best_price_uses_the_lowest_available_source(self) -> None:
        for row, expected in (
            (
                {
                    "Steam Price": "20€",
                    "Instant Gaming Price": "15€",
                    "Instant Gaming Availability": "In stock",
                },
                ("15€ · IG", "best_ig", 15),
            ),
            (
                {
                    "Steam Price": "15€",
                    "Instant Gaming Price": "20€",
                    "Instant Gaming Availability": "In stock",
                },
                ("15€ · Steam", "best_steam", 15),
            ),
            (
                {
                    "Steam Price": "15€",
                    "Instant Gaming Price": "15€",
                    "Instant Gaming Availability": "In stock",
                },
                ("15€ · Steam + IG", "best_tie", 15),
            ),
            (
                {
                    "Steam Price": "20€",
                    "Instant Gaming Price": "1€",
                    "Instant Gaming Availability": "Out of stock",
                },
                ("20€ · Steam", "best_steam", 20),
            ),
            (
                {
                    "Steam Price": "",
                    "Instant Gaming Price": "15€",
                    "Instant Gaming Availability": "In stock",
                },
                ("15€ · IG", "best_ig", 15),
            ),
            ({}, ("—", "not_found", None)),
        ):
            with self.subTest(row=row):
                self.assertEqual(dashboard.best_price_display(row), expected)

    def test_reads_exported_english_schema_and_calculates_savings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            write_prices_to_csv([("Example", "20€", "15€", "25€", "In stock")], path)
            rows = dashboard.read_csv(path)

        self.assertEqual(rows[0]["Overall Savings"], "10.00€")
        self.assertEqual(rows[0]["Instant Gaming Savings %"], "40.00%")
        window = Mock(spec=dashboard.PriceDashboard)
        window.rows = rows
        window.columns = dashboard.PriceDashboard.columns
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
                "15€ · IG",
                "40.00%",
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
        self.assertEqual(
            window.tree.insert.call_args.kwargs["tags"], ("cheaper", "best_ig")
        )
        metrics = dashboard.calculate_metrics(rows)
        self.assertEqual(metrics["cheaper"][0], "1")
        self.assertEqual(metrics["average"][0], "40.0%")
        self.assertEqual(metrics["best"], ("40.0%", "Example"))

    def test_best_price_sort_uses_only_available_ig_prices(self) -> None:
        rows = [
            {
                "Game Name": "Steam low",
                "Steam Price": "4€",
                "Instant Gaming Price": "1€",
                "Instant Gaming Availability": "Out of stock",
            },
            {
                "Game Name": "IG low",
                "Steam Price": "20€",
                "Instant Gaming Price": "10€",
                "Instant Gaming Availability": "In stock",
            },
            {"Game Name": "Steam only", "Steam Price": "25€"},
            {
                "Game Name": "No price",
                "Instant Gaming Price": "2€",
                "Instant Gaming Availability": "Unknown",
            },
        ]
        for reverse, expected in (
            (False, ["Steam low", "IG low", "Steam only", "No price"]),
            (True, ["Steam only", "IG low", "Steam low", "No price"]),
        ):
            with self.subTest(reverse=reverse):
                window = Mock(spec=dashboard.PriceDashboard)
                window.rows = rows
                window.columns = dashboard.PriceDashboard.columns
                window.search_var = Mock()
                window.search_var.get.return_value = ""
                window.filter_var = Mock()
                window.filter_var.get.return_value = "All games"
                window.sort_column = "Best Price"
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

    def test_best_discount_renders_and_sorts_with_missing_values_last(self) -> None:
        rows = [
            {"Game Name": "Low", "Steam Price": "90€", "Original Steam Price": "100€"},
            {"Game Name": "Missing", "Steam Price": "10€"},
            {
                "Game Name": "High",
                "Steam Price": "80€",
                "Original Steam Price": "100€",
                "Instant Gaming Price": "30€",
                "Instant Gaming Availability": "In stock",
            },
        ]
        for reverse, expected in (
            (False, [("Low", "10.00%"), ("High", "70.00%"), ("Missing", "—")]),
            (True, [("High", "70.00%"), ("Low", "10.00%"), ("Missing", "—")]),
        ):
            with self.subTest(reverse=reverse):
                window = Mock(spec=dashboard.PriceDashboard)
                window.rows = rows
                window.search_var = Mock()
                window.search_var.get.return_value = ""
                window.filter_var = Mock()
                window.filter_var.get.return_value = "All games"
                window.sort_column = "Best Discount"
                window.sort_reverse = reverse
                window.numeric_columns = dashboard.PriceDashboard.numeric_columns
                window.tree = Mock()
                window.tree.get_children.return_value = ()
                window.status_label = Mock()
                window.csv_path = Path("prices.csv")
                dashboard.PriceDashboard._render_table(window)  # pyright: ignore[reportPrivateUsage]
                self.assertEqual(
                    [
                        (call.kwargs["values"][0], call.kwargs["values"][2])
                        for call in window.tree.insert.call_args_list
                    ],
                    expected,
                )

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
            ("Steam cheaper", "", ["Higher"]),
            ("All games", "high", ["Higher"]),
        ):
            with self.subTest(selected=selected, query=query):
                window = Mock(spec=dashboard.PriceDashboard)
                window.rows = rows
                window.columns = dashboard.PriceDashboard.columns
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

    def test_steam_cheaper_filter_requires_comparable_in_stock_prices(self) -> None:
        rows = [
            {
                "Game Name": name,
                "Steam Price": steam,
                "Instant Gaming Price": ig,
                "Instant Gaming Availability": availability,
            }
            for name, steam, ig, availability in (
                ("Steam deal", "19,99€", "25€", "In stock"),
                ("Free deal", "Free", "5€", "In stock"),
                ("IG deal", "25€", "20€", "In stock"),
                ("Equal", "20€", "20€", "In stock"),
                ("Missing IG", "20€", "Not found", "In stock"),
                ("Missing Steam", "", "25€", "In stock"),
                ("Out of stock", "20€", "25€", "Out of stock"),
                ("Unknown", "20€", "25€", "Unknown"),
            )
        ]
        for query, expected in (
            ("", ["Steam deal", "Free deal"]),
            ("FREE", ["Free deal"]),
        ):
            with self.subTest(query=query):
                window = Mock(spec=dashboard.PriceDashboard)
                window.rows = rows
                window.columns = dashboard.PriceDashboard.columns
                window.search_var = Mock()
                window.search_var.get.return_value = query
                window.filter_var = Mock()
                window.filter_var.get.return_value = "Steam cheaper"
                window.sort_column = "Steam Price"
                window.sort_reverse = True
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

    def test_ig_cheaper_filter_uses_the_same_normalization_as_metrics(self) -> None:
        rows = [
            {
                "Game Name": name,
                "IG better": value,
                "Instant Gaming Availability": "In stock",
                "Steam Price": "10€",
                "Instant Gaming Price": "5€",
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
        window.columns = dashboard.PriceDashboard.columns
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
        self.assertEqual(
            [call.kwargs["values"][8] for call in window.tree.insert.call_args_list],
            ["Yes"] * 4,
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
                window.columns = dashboard.PriceDashboard.columns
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
                    window.columns = dashboard.PriceDashboard.columns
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
                window.columns = dashboard.PriceDashboard.columns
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
                    self.assertEqual(sold_out[6:9], ("1€", "Out of stock", "—"))

    def test_horizontal_scrollbar_uses_column_width_threshold(self) -> None:
        self.assertFalse(dashboard.horizontal_scrollbar_needed([100, 100], 201))
        self.assertTrue(dashboard.horizontal_scrollbar_needed([100, 100], 199))
        self.assertFalse(dashboard.horizontal_scrollbar_needed([100, 100], 1))

    def test_sort_toggle_changes_column_and_direction(self) -> None:
        window = Mock(spec=dashboard.PriceDashboard)
        window.sort_column = None
        window.sort_reverse = False

        dashboard.PriceDashboard._sort_by(window, "Steam Price")  # pyright: ignore[reportPrivateUsage]
        window._render_table.assert_called_once_with()
        self.assertEqual(window.sort_column, "Steam Price")
        self.assertFalse(window.sort_reverse)

        window.reset_mock()
        dashboard.PriceDashboard._sort_by(window, "Steam Price")  # pyright: ignore[reportPrivateUsage]
        window._render_table.assert_called_once_with()
        self.assertTrue(window.sort_reverse)

        window.reset_mock()
        dashboard.PriceDashboard._sort_by(window, "Game Name")  # pyright: ignore[reportPrivateUsage]
        window._render_table.assert_called_once_with()
        self.assertEqual(window.sort_column, "Game Name")
        self.assertFalse(window.sort_reverse)

    def test_filter_and_render_callbacks_forward_to_table(self) -> None:
        window = Mock(spec=dashboard.PriceDashboard)
        dashboard.PriceDashboard._on_filter_change(window)  # pyright: ignore[reportPrivateUsage]
        window._render_table.assert_called_once_with()

    def test_load_csv_reports_missing_file_and_keeps_previous_state(self) -> None:
        window = Mock(spec=dashboard.PriceDashboard)
        window.rows = [{"Game Name": "Existing"}]
        window.status_label = Mock()
        missing = Path("missing.csv")

        with patch.object(dashboard.messagebox, "showerror") as showerror:
            dashboard.PriceDashboard._load_csv(window, missing)  # pyright: ignore[reportPrivateUsage]

        showerror.assert_called_once()
        window.status_label.configure.assert_called_once()
        window._render.assert_not_called()
        self.assertEqual(window.rows, [{"Game Name": "Existing"}])

    def test_load_csv_loads_rows_and_updates_status(self) -> None:
        window = Mock(spec=dashboard.PriceDashboard)
        window.status_label = Mock()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            write_prices_to_csv([("Example", "20€", "15€", "", "In stock")], path)
            dashboard.PriceDashboard._load_csv(window, path)  # pyright: ignore[reportPrivateUsage]

        self.assertEqual(window.csv_path, path)
        self.assertEqual(len(window.rows), 1)
        window._render.assert_called_once_with()
        window.status_label.configure.assert_called_once()

    def test_horizontal_scrollbar_scheduling_and_updates(self) -> None:
        window = Mock(spec=dashboard.PriceDashboard)
        window.horizontal_update_id = None
        window.after_idle.return_value = "update-id"

        dashboard.PriceDashboard._schedule_horizontal_scrollbar_update(window)  # pyright: ignore[reportPrivateUsage]
        window.after_idle.assert_called_once_with(window._update_horizontal_scrollbar)
        self.assertEqual(window.horizontal_update_id, "update-id")

        window.reset_mock()
        window.horizontal_update_id = None
        window.horizontal_scrollbar_visible = False
        window.columns = dashboard.PriceDashboard.columns
        window.tree = Mock()
        window.tree.winfo_width.return_value = 250

        def column_width(_column: str, name: str) -> int:
            return 200 if name == "width" else 0

        window.tree.column.side_effect = column_width
        window.horizontal_scrollbar = Mock()

        dashboard.PriceDashboard._update_horizontal_scrollbar(window)  # pyright: ignore[reportPrivateUsage]

        window.horizontal_scrollbar.grid.assert_called_once_with(
            row=1, column=0, sticky="ew"
        )
        self.assertTrue(window.horizontal_scrollbar_visible)

    def test_horizontal_scrollbar_does_nothing_before_layout_is_ready(self) -> None:
        window = Mock(spec=dashboard.PriceDashboard)
        window.horizontal_update_id = "pending"
        window.tree = Mock()
        window.tree.winfo_width.return_value = 0

        dashboard.PriceDashboard._update_horizontal_scrollbar(window)  # pyright: ignore[reportPrivateUsage]

        self.assertIsNone(window.horizontal_update_id)

    def test_choose_csv_loads_selected_path(self) -> None:
        window = Mock(spec=dashboard.PriceDashboard)
        window.csv_path = Path("existing.csv")
        with patch.object(
            dashboard.filedialog,
            "askopenfilename",
            return_value=r"C:\prices.csv",
        ):
            dashboard.PriceDashboard._choose_csv(window)  # pyright: ignore[reportPrivateUsage]

        window._load_csv.assert_called_once_with(Path(r"C:\prices.csv"))

    def test_choose_csv_ignores_cancelled_dialog(self) -> None:
        window = Mock(spec=dashboard.PriceDashboard)
        window.csv_path = Path("existing.csv")
        with patch.object(dashboard.filedialog, "askopenfilename", return_value=""):
            dashboard.PriceDashboard._choose_csv(window)  # pyright: ignore[reportPrivateUsage]

        window._load_csv.assert_not_called()

    def test_console_detach_helpers_respect_platform_and_console_state(self) -> None:
        with (
            patch.object(dashboard.sys, "platform", "linux"),
            patch.object(dashboard.sys, "frozen", True, create=True),
        ):
            self.assertFalse(dashboard._should_detach_console())  # pyright: ignore[reportPrivateUsage]

        with (
            patch.object(dashboard.sys, "platform", "win32"),
            patch.object(dashboard.sys, "frozen", False, create=True),
        ):
            self.assertFalse(dashboard._should_detach_console())  # pyright: ignore[reportPrivateUsage]

        with (
            patch.object(dashboard, "_should_detach_console", return_value=False),
            patch.object(dashboard.ctypes, "WinDLL", create=True) as load_library,
        ):
            dashboard._detach_console()  # pyright: ignore[reportPrivateUsage]
        load_library.assert_not_called()

    def test_detach_console_ignores_windows_process_without_console(self) -> None:
        kernel32 = Mock()
        kernel32.GetConsoleWindow.return_value = 0
        with (
            patch.object(dashboard.sys, "platform", "win32"),
            patch.object(dashboard, "_should_detach_console", return_value=True),
            patch.object(
                dashboard.ctypes, "WinDLL", return_value=kernel32, create=True
            ),
        ):
            dashboard._detach_console()  # pyright: ignore[reportPrivateUsage]
        kernel32.FreeConsole.assert_not_called()

    def test_main_uses_supplied_csv_or_default(self) -> None:
        with (
            patch.object(dashboard.sys, "argv", ["dashboard.py"]),
            patch.object(dashboard, "launch_dashboard") as launch,
        ):
            dashboard.main()
        launch.assert_called_once_with(dashboard.DEFAULT_CSV)

        with (
            patch.object(dashboard.sys, "argv", ["dashboard.py", "prices.csv"]),
            patch.object(dashboard, "launch_dashboard") as launch,
        ):
            dashboard.main()
        launch.assert_called_once_with(Path("prices.csv").resolve())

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
                dashboard.ctypes, "WinDLL", return_value=kernel32, create=True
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
