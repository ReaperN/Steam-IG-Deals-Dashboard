"""Tests for dashboard startup and frozen-console detachment."""

import unittest
from collections.abc import Callable
from pathlib import Path
from tkinter import Event, Misc
from unittest.mock import Mock, patch

from steam_prices import dashboard


class DashboardTests(unittest.TestCase):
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
        self.assertEqual(
            dashboard.comparison_display("20€", "20€", False), ("Nein", "")
        )
        self.assertEqual(
            dashboard.comparison_display("21€", "20€", False), ("Nein", "higher")
        )
        self.assertEqual(
            dashboard.comparison_display("19€", "20€", True), ("Ja", "cheaper")
        )

    def test_free_price_is_recognized_as_zero(self) -> None:
        self.assertEqual(dashboard.parse_number("Free"), 0.0)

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
