"""Opt-in integration tests using real Tkinter widgets and temporary CSV data."""

import ctypes
import os
import sys
import tempfile
import unittest
from ctypes import wintypes
from pathlib import Path
from tkinter import font, ttk

from scripts.package_release import _tk_patch_version  # pyright: ignore[reportPrivateUsage]
from steam_deal_dashboard.csv_export import write_prices_to_csv
from steam_deal_dashboard.dashboard import (
    ACCENT,
    PANEL,
    PANEL_HIGHLIGHT,
    SCROLLBAR_THUMB,
    SELECTION,
    TEXT,
    PriceDashboard,
)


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

    def test_best_discount_is_shown_by_default_next_to_best_price(self) -> None:
        write_prices_to_csv(
            [("Example", "20€", "15€", "25€", "In stock")],
            self.window.csv_path,
        )
        window = PriceDashboard(self.window.csv_path)
        try:
            window.withdraw()
            window.update_idletasks()
            self.assertEqual(window.columns[1:3], ("Best Price", "Best Discount"))
            items = window.tree.get_children()
            self.assertTrue(items)
            self.assertEqual(window.tree.set(items[0], "Best Discount"), "40.00%")
        finally:
            window.destroy()

    @unittest.skipIf(
        sys.platform == "darwin", "Tk package metadata is used for Windows releases"
    )
    def test_tk_package_metadata_matches_running_tk_patch_version(self) -> None:
        import tkinter

        self.assertEqual(
            _tk_patch_version(tkinter.Tcl()),
            str(self.window.tk.call("set", "tk_patchLevel")),
        )

    def test_destroy_cancels_pending_scrollbar_update(self) -> None:
        window = PriceDashboard(self.window.csv_path)
        try:
            window._schedule_horizontal_scrollbar_update()  # pyright: ignore[reportPrivateUsage]
            pending = window.horizontal_update_id
            self.assertIsNotNone(pending)
            self.assertIn(pending, window.tk.call("after", "info"))
        finally:
            window.destroy()
        self.assertNotIn(pending, window.tk.call("after", "info"))

    def test_dropdown_popups_and_scrollbars_use_dark_colors(self) -> None:
        style = ttk.Style(self.window)
        comboboxes = [
            widget
            for widget in self.window.search.master.winfo_children()
            if isinstance(widget, ttk.Combobox)
        ]
        self.assertEqual(len(comboboxes), 2)
        for combobox in comboboxes:
            with self.subTest(combobox=str(combobox)):
                popup = self.window.tk.call(
                    "ttk::combobox::PopdownWindow", str(combobox)
                )
                listbox = f"{popup}.f.l"
                for option, expected in (
                    ("background", PANEL_HIGHLIGHT),
                    ("foreground", TEXT),
                    ("selectbackground", SELECTION),
                    ("selectforeground", TEXT),
                ):
                    self.assertEqual(
                        self.window.tk.call(listbox, "cget", f"-{option}"),
                        expected,
                    )
                self.assertEqual(
                    style.lookup("TCombobox", "fieldbackground", ("readonly",)),
                    PANEL_HIGHLIGHT,
                )
                self.assertEqual(
                    style.lookup("TCombobox", "background", ("active",)), SELECTION
                )
        for orientation in ("Vertical", "Horizontal"):
            scrollbar_style = f"{orientation}.TScrollbar"
            with self.subTest(scrollbar=scrollbar_style):
                self.assertEqual(
                    style.lookup(scrollbar_style, "background"), SCROLLBAR_THUMB
                )
                self.assertEqual(style.lookup(scrollbar_style, "troughcolor"), PANEL)
                self.assertEqual(style.lookup(scrollbar_style, "arrowcolor"), TEXT)
                self.assertEqual(
                    style.lookup(scrollbar_style, "background", ("pressed",)), ACCENT
                )

        vertical = next(
            widget
            for widget in self.window.tree.master.winfo_children()
            if isinstance(widget, ttk.Scrollbar)
            and str(widget.cget("orient")) == "vertical"
        )
        for index in range(50):
            self.window.tree.insert("", "end", values=(str(index),))
        self.window.deiconify()
        self.window.update()
        self.window.tk.call(vertical.cget("command"), "moveto", 1)
        self.window.update()
        first, _last = self.window.tk.call(self.window.tree, "yview")
        self.assertGreater(float(first), 0)

    def test_windows_titlebar_uses_dark_mode(self) -> None:
        if sys.platform != "win32":
            self.skipTest("Windows DWM is required")
        get_parent = ctypes.WinDLL("user32").GetParent
        get_parent.argtypes = [wintypes.HWND]
        get_parent.restype = wintypes.HWND
        hwnd = get_parent(self.window.winfo_id())
        self.assertTrue(hwnd)
        get_attribute = ctypes.WinDLL("dwmapi").DwmGetWindowAttribute
        get_attribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        get_attribute.restype = ctypes.c_long
        enabled = wintypes.BOOL()
        result = get_attribute(hwnd, 20, ctypes.byref(enabled), ctypes.sizeof(enabled))
        if result != 0:
            result = get_attribute(
                hwnd, 19, ctypes.byref(enabled), ctypes.sizeof(enabled)
            )
        if result != 0:
            self.skipTest("This Windows version does not expose dark title bars")
        self.assertTrue(enabled.value)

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

        filter_widget.current(3)
        self.assertEqual(self.visible_games(), ["Higher"])
        self.assertEqual(self.window.metric_values["cheaper"].cget("text"), "1")

    def test_text_size_updates_widgets_without_changing_search_filter_or_sort(
        self,
    ) -> None:
        size_widget = next(
            widget
            for widget in self.window.search.master.winfo_children()
            if isinstance(widget, ttk.Combobox)
            and str(widget.cget("textvariable")) == str(self.window.font_size_var)
        )
        self.window.search.insert(0, "higher")
        self.window.filter_var.set("Steam cheaper")
        command = str(self.window.tree.heading("Steam Price", "command"))
        self.window.tk.call(command)
        style = ttk.Style(self.window)
        for selection, size, rowheight in (
            (2, 12, 40),
            (0, 9, 31),
            (1, 10, 34),
        ):
            with self.subTest(size=size):
                size_widget.current(selection)
                self.window.update_idletasks()
                self.assertEqual(
                    self.window.fonts[("Segoe UI", 10)].actual("size"), size
                )
                self.assertEqual(int(style.lookup("Treeview", "rowheight")), rowheight)
                self.assertEqual(
                    self.window.fonts[("Segoe UI", 9)].actual("size"), size - 1
                )
                self.assertEqual(int(self.window.search.grid_info()["ipady"]), size - 1)
                self.assertEqual(
                    font.Font(root=self.window, font=size_widget.cget("font")).actual(
                        "size"
                    ),
                    self.window.combobox_font_size + size - 10,
                )
                self.assertEqual(self.visible_games(), ["Higher"])
                self.assertEqual(self.window.search_var.get(), "higher")
                self.assertEqual(self.window.filter_var.get(), "Steam cheaper")
                self.assertEqual(self.window.sort_column, "Steam Price")

    def test_large_text_controls_fit_minimum_window_and_remain_static_on_resize(
        self,
    ) -> None:
        self.window.geometry("850x580")
        self.window.font_size_var.set("Large")
        self.window.deiconify()
        self.window.update()
        toolbar = self.window.search.master
        self.assertGreater(self.window.search.winfo_width(), 100)
        for widget in toolbar.winfo_children():
            self.assertLessEqual(
                widget.winfo_x() + widget.winfo_width(), toolbar.winfo_width()
            )
        self.window.geometry("1415x760")
        self.window.update()
        self.assertEqual(self.window.fonts[("Segoe UI", 10)].actual("size"), 12)

    def test_price_heading_sorts_in_both_directions(self) -> None:
        command = str(self.window.tree.heading("Steam Price", "command"))
        self.window.tk.call(command)
        self.assertEqual(self.visible_games(), ["Missing", "Cheaper", "Higher"])

        self.window.tk.call(command)
        self.assertEqual(self.visible_games(), ["Higher", "Cheaper", "Missing"])
