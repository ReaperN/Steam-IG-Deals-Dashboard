"""Tkinter dashboard for exploring exported wishlist price comparisons."""

import csv
import ctypes
import logging
import sys
import tkinter as tk
from collections.abc import Mapping, Sequence
from ctypes import wintypes
from pathlib import Path
from tkinter import filedialog, font, messagebox, ttk
from typing import ClassVar, Protocol, cast

from steam_deal_dashboard.csv_export import FIELDNAMES as FIELDNAMES
from steam_deal_dashboard.csv_export import (
    best_discount_details,
    best_price_details,
    default_csv_path,
    parse_number,
    read_csv,
)

DEFAULT_CSV = default_csv_path()

BACKGROUND = "#11151B"
PANEL = "#191F28"
PANEL_HIGHLIGHT = "#202834"
TEXT = "#E8EDF4"
MUTED = "#93A0B1"
ACCENT = "#8798F7"
GREEN = "#48D6A0"
RED = "#F17D83"
SELECTION = "#303A4A"
SCROLLBAR_THUMB = "#465569"

DEFAULT_WINDOW_WIDTH = 1710


def initial_window_width(screen_width: int) -> int:
    """Choose a wide default without extending past the available screen."""
    return min(DEFAULT_WINDOW_WIDTH, screen_width)


def _set_dark_titlebar(window_id: int) -> None:
    if sys.platform != "win32":
        return
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        get_parent = user32.GetParent
        get_parent.argtypes = [wintypes.HWND]
        get_parent.restype = wintypes.HWND
        hwnd = get_parent(window_id)
        if not hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        dwm = ctypes.WinDLL("dwmapi", use_last_error=True)
        set_attribute = dwm.DwmSetWindowAttribute
        set_attribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        set_attribute.restype = ctypes.c_long
        enabled = wintypes.BOOL(True)
        for attribute in (20, 19):
            if (
                set_attribute(
                    hwnd, attribute, ctypes.byref(enabled), ctypes.sizeof(enabled)
                )
                == 0
            ):
                return
        logging.getLogger(__name__).warning(
            "Windows could not enable the dark dashboard title bar."
        )
    except OSError as exc:
        logging.getLogger(__name__).warning(
            "Windows could not enable the dark dashboard title bar: %s", exc
        )


class ScrollableTree(Protocol):
    """Tree-view operations required by the dashboard scrollbars."""

    def yview(self, *args: str) -> None: ...

    def xview(self, *args: str) -> None: ...


def normalize(value: str | None) -> str:
    """Replace missing or whitespace-only cell values with a display dash."""
    if value is None:
        return "—"
    value = value.strip()
    if not value:
        return "—"
    return value


def comparison_display(
    ig_price: str, steam_price: str, cheaper: bool
) -> tuple[str, str]:
    """Display an unknown comparison when either price is unavailable."""
    ig_value = parse_number(ig_price)
    steam_value = parse_number(steam_price)
    if ig_value is None:
        return "—", "not_found"
    if steam_value is None:
        return "—", ""
    if cheaper:
        return "Yes", "cheaper"
    return "No", "higher" if ig_value > steam_value else ""


def _is_ig_better(value: str) -> bool:
    """Normalize supported CSV boolean spellings."""
    return value.strip().casefold() in {"true", "1", "yes", "ja"}


def _ig_available(row: Mapping[str, str]) -> bool:
    return row.get("Instant Gaming Availability", "").strip() == "In stock"


def best_price_display(row: Mapping[str, str]) -> tuple[str, str, float | None]:
    """Return the lowest available price, its source tag, and numeric value."""
    display, source, value = best_price_details(
        row.get("Steam Price", ""),
        row.get("Instant Gaming Price", ""),
        row.get("Instant Gaming Availability", ""),
    )
    tag = f"best_{source}" if source != "none" else "not_found"
    return display, tag, value


def best_discount_display(row: Mapping[str, str]) -> tuple[str, float | None]:
    """Return the best available price's discount for a dashboard row."""
    display, value = best_discount_details(
        row.get("Original Steam Price", ""),
        row.get("Steam Price", ""),
        row.get("Instant Gaming Price", ""),
        row.get("Instant Gaming Availability", ""),
    )
    return normalize(display), value


def horizontal_scrollbar_needed(
    column_widths: Sequence[int], viewport_width: int
) -> bool:
    """Return whether the columns overflow a usable viewport."""
    return viewport_width > 1 and sum(column_widths) > viewport_width


def calculate_metrics(rows: Sequence[Mapping[str, str]]) -> dict[str, tuple[str, str]]:
    """Calculate the summary-card values displayed above the results table."""
    ig_savings = [
        (row, amount)
        for row in rows
        if _ig_available(row)
        and (amount := parse_number(row.get("Instant Gaming Savings %", "")))
        is not None
    ]
    cheaper_count = sum(
        _ig_available(row) and _is_ig_better(row.get("IG better", "")) for row in rows
    )
    average_savings = (
        sum(amount for _, amount in ig_savings) / len(ig_savings)
        if ig_savings
        else None
    )
    best_deal = max(
        (entry for entry in ig_savings if entry[1] > 0),
        key=lambda entry: entry[1],
        default=None,
    )

    return {
        "games": (str(len(rows)), "Games in your wishlist"),
        "cheaper": (str(cheaper_count), "Cheaper on Instant Gaming"),
        "average": (
            f"{average_savings:.1f}%" if average_savings is not None else "—",
            "Average Instant Gaming savings",
        ),
        "best": (
            f"{best_deal[1]:.1f}%" if best_deal is not None else "—",
            best_deal[0].get("Game Name", "") if best_deal else "No IG offer",
        ),
    }


class PriceDashboard(tk.Tk):
    """Interactive dashboard for filtering and sorting exported price rows."""

    columns: ClassVar[tuple[str, ...]] = (
        "Game Name",
        "Best Price",
        "Best Discount",
        "Steam Price",
        "Original Steam Price",
        "Steam Savings %",
        "Instant Gaming Price",
        "Instant Gaming Availability",
        "IG better",
        "Overall Savings",
        "Instant Gaming Savings %",
    )
    labels: ClassVar[dict[str, str]] = {
        "Game Name": "Game",
        "Best Price": "Best Price",
        "Best Discount": "Best Discount",
        "Steam Price": "Steam current",
        "Original Steam Price": "Steam original",
        "Steam Savings %": "Steam discount",
        "Instant Gaming Price": "Instant Gaming",
        "Instant Gaming Availability": "IG availability",
        "IG better": "IG cheaper",
        "Overall Savings": "Savings",
        "Instant Gaming Savings %": "IG discount",
    }
    numeric_columns: ClassVar[frozenset[str]] = frozenset(
        {
            "Best Price",
            "Best Discount",
            "Steam Price",
            "Original Steam Price",
            "Steam Savings %",
            "Instant Gaming Price",
            "Overall Savings",
            "Instant Gaming Savings %",
        }
    )

    def __init__(self, csv_path: Path) -> None:
        super().__init__()
        self.csv_path = csv_path
        self.rows: list[dict[str, str]] = []
        self.sort_column: str | None = None
        self.sort_reverse = False
        self.horizontal_scrollbar_visible = False
        self.horizontal_update_id: str | None = None
        self.metric_values: dict[str, tk.Label] = {}
        self.metric_details: dict[str, tk.Label] = {}
        self.fonts = {
            (family, size): font.Font(root=self, family=family, size=size)
            for family, size in (
                ("Segoe UI", 9),
                ("Segoe UI", 10),
                ("Segoe UI Semibold", 8),
                ("Segoe UI Semibold", 9),
                ("Segoe UI Semibold", 21),
                ("Segoe UI Semibold", 23),
            )
        }
        self.combobox_font = font.nametofont("TkTextFont", root=self).copy()
        self.combobox_font_size = self.combobox_font.actual("size")
        for option, value in (
            ("font", str(self.combobox_font)),
            ("background", PANEL_HIGHLIGHT),
            ("foreground", TEXT),
            ("selectBackground", SELECTION),
            ("selectForeground", TEXT),
            ("highlightBackground", PANEL_HIGHLIGHT),
            ("highlightColor", ACCENT),
        ):
            self.tk.call("option", "add", f"*TCombobox*Listbox.{option}", value)
        self.font_size_var = tk.StringVar(value="Standard")
        self.font_size_var.trace_add("write", self._on_font_size_change)

        self.title("Steam Price Dashboard")
        window_width = initial_window_width(self.winfo_screenwidth())
        self.geometry(f"{window_width}x760")
        self.minsize(min(850, window_width), 580)
        self.configure(bg=BACKGROUND)
        self._configure_styles()
        self._build_ui()
        self.update_idletasks()
        _set_dark_titlebar(self.winfo_id())
        self._load_csv(csv_path)

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Treeview",
            background=PANEL,
            fieldbackground=PANEL,
            foreground=TEXT,
            rowheight=34,
            borderwidth=0,
            bordercolor=PANEL,
            lightcolor=PANEL,
            darkcolor=PANEL,
            font=self.fonts[("Segoe UI", 10)],
        )
        style.configure(
            "Treeview.Heading",
            background=PANEL_HIGHLIGHT,
            foreground=MUTED,
            font=self.fonts[("Segoe UI Semibold", 9)],
            borderwidth=0,
            padding=(10, 10),
        )
        style.map(
            "Treeview",
            background=[("selected", SELECTION)],
            foreground=[("selected", TEXT)],
        )
        style.configure(
            "TCombobox",
            fieldbackground=PANEL_HIGHLIGHT,
            background=PANEL_HIGHLIGHT,
            foreground=TEXT,
            arrowcolor=TEXT,
            bordercolor=PANEL_HIGHLIGHT,
            lightcolor=PANEL_HIGHLIGHT,
            darkcolor=PANEL_HIGHLIGHT,
            padding=8,
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", PANEL_HIGHLIGHT)],
            foreground=[("readonly", TEXT)],
            background=[("active", SELECTION), ("pressed", SELECTION)],
            bordercolor=[("focus", ACCENT)],
        )
        style.configure(
            "TButton",
            background=PANEL_HIGHLIGHT,
            foreground=TEXT,
            padding=(14, 9),
            borderwidth=0,
            font=self.fonts[("Segoe UI Semibold", 9)],
        )
        style.map("TButton", background=[("active", SELECTION)])
        for orientation in ("Vertical", "Horizontal"):
            scrollbar_style = f"{orientation}.TScrollbar"
            style.configure(
                scrollbar_style,
                background=SCROLLBAR_THUMB,
                troughcolor=PANEL,
                bordercolor=PANEL,
                lightcolor=SCROLLBAR_THUMB,
                darkcolor=SCROLLBAR_THUMB,
                arrowcolor=TEXT,
                borderwidth=0,
                arrowsize=12,
                gripcount=0,
            )
            style.map(
                scrollbar_style,
                background=[("pressed", ACCENT), ("active", "#5A6B80")],
            )

    def _build_ui(self) -> None:
        content = tk.Frame(self, bg=BACKGROUND)
        content.pack(fill="both", expand=True, padx=28, pady=24)
        content.grid_columnconfigure(0, weight=1)
        content.grid_rowconfigure(3, weight=1)

        header = tk.Frame(content, bg=BACKGROUND)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 22))
        header.grid_columnconfigure(0, weight=1)
        tk.Label(
            header,
            text="Steam Deal Dashboard",
            bg=BACKGROUND,
            fg=TEXT,
            font=self.fonts[("Segoe UI Semibold", 23)],
        ).grid(row=0, column=0, sticky="w")
        tk.Label(
            header,
            text="Your wishlist prices and savings at a glance",
            bg=BACKGROUND,
            fg=MUTED,
            font=self.fonts[("Segoe UI", 10)],
        ).grid(row=1, column=0, sticky="w", pady=(4, 0))
        ttk.Button(header, text="Open CSV", command=self._choose_csv).grid(
            row=0, column=1, rowspan=2, sticky="e"
        )

        cards = tk.Frame(content, bg=BACKGROUND)
        cards.grid(row=1, column=0, sticky="ew", pady=(0, 20))
        for column in range(4):
            cards.grid_columnconfigure(column, weight=1, uniform="metric")
        for column, (key, title) in enumerate(
            (
                ("games", "WISHLIST"),
                ("cheaper", "IG CHEAPER"),
                ("average", "AVG. SAVINGS"),
                ("best", "BEST DEAL"),
            )
        ):
            self._create_metric_card(cards, column, key, title)

        toolbar = tk.Frame(content, bg=BACKGROUND)
        toolbar.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        toolbar.grid_columnconfigure(0, weight=1)
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", self._on_filter_change)
        self.search = tk.Entry(
            toolbar,
            textvariable=self.search_var,
            bg=PANEL_HIGHLIGHT,
            fg=TEXT,
            insertbackground=TEXT,
            relief="flat",
            font=self.fonts[("Segoe UI", 10)],
        )
        self.search.grid(row=0, column=0, sticky="ew", ipady=9, padx=(0, 12))
        self.bind("<Button-1>", self.clear_empty_search_focus, add="+")
        self.filter_var = tk.StringVar(value="All games")
        self.filter_var.trace_add("write", self._on_filter_change)
        ttk.Combobox(
            toolbar,
            textvariable=self.filter_var,
            state="readonly",
            font=self.combobox_font,
            values=("All games", "IG cheaper", "IG price available", "Steam cheaper"),
            width=22,
        ).grid(row=0, column=1, sticky="e")
        tk.Label(
            toolbar,
            text="Text size",
            bg=BACKGROUND,
            fg=MUTED,
            font=self.fonts[("Segoe UI", 9)],
        ).grid(row=0, column=2, padx=(12, 6))
        ttk.Combobox(
            toolbar,
            textvariable=self.font_size_var,
            state="readonly",
            font=self.combobox_font,
            values=("Small", "Standard", "Large"),
            width=10,
        ).grid(row=0, column=3, sticky="e")

        table_panel = tk.Frame(content, bg=PANEL, highlightthickness=1)
        table_panel.configure(highlightbackground="#252D38")
        table_panel.grid(row=3, column=0, sticky="nsew")
        table_panel.grid_rowconfigure(0, weight=1)
        table_panel.grid_columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            table_panel,
            columns=self.columns,
            show="headings",
            selectmode="browse",
        )
        for column in self.columns:
            self.tree.heading(
                column,
                text=self.labels[column],
                command=lambda selected=column: self._sort_by(selected),
            )
            self.tree.column(
                column,
                width=(
                    240
                    if column == "Game Name"
                    else 180
                    if column == "Best Price"
                    else 135
                ),
                minwidth=110,
                anchor="w" if column == "Game Name" else "center",
                stretch=column == "Game Name",
            )
        self.tree.tag_configure("cheaper", foreground=GREEN)
        self.tree.tag_configure("higher", foreground=RED)
        self.tree.tag_configure("not_found", foreground=MUTED)
        self.tree.tag_configure("best_ig", background="#19372E")
        self.tree.tag_configure("best_steam", background="#262B43")
        scrollable_tree = cast(ScrollableTree, self.tree)
        vertical = ttk.Scrollbar(
            table_panel,
            orient="vertical",
            command=scrollable_tree.yview,
        )
        self.horizontal_scrollbar = ttk.Scrollbar(
            table_panel,
            orient="horizontal",
            command=scrollable_tree.xview,
        )
        self.tree.configure(
            yscrollcommand=vertical.set,
            xscrollcommand=self.horizontal_scrollbar.set,
        )
        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        self.tree.bind("<Configure>", self._schedule_horizontal_scrollbar_update)
        self._schedule_horizontal_scrollbar_update()

        self.status_label = tk.Label(
            content,
            text="",
            bg=BACKGROUND,
            fg=MUTED,
            anchor="w",
            font=self.fonts[("Segoe UI", 9)],
        )
        self.status_label.grid(row=4, column=0, sticky="ew", pady=(12, 0))

    def clear_empty_search_focus(self, event: "tk.Event[tk.Misc]") -> None:
        if (
            event.widget is not self.search
            and not self.search_var.get()
            and self.focus_get() is self.search
        ):
            self.focus_set()

    def _create_metric_card(
        self, parent: tk.Frame, column: int, key: str, title: str
    ) -> None:
        card = tk.Frame(parent, bg=PANEL, padx=16, pady=15)
        card.grid(
            row=0, column=column, sticky="nsew", padx=(0 if column == 0 else 8, 8)
        )
        tk.Label(
            card,
            text=title,
            bg=PANEL,
            fg=MUTED,
            font=self.fonts[("Segoe UI Semibold", 8)],
        ).pack(anchor="w")
        value = tk.Label(
            card,
            text="—",
            bg=PANEL,
            fg=ACCENT if key == "best" else TEXT,
            font=self.fonts[("Segoe UI Semibold", 21)],
        )
        value.pack(anchor="w", pady=(8, 3))
        detail = tk.Label(
            card,
            text="",
            bg=PANEL,
            fg=MUTED,
            font=self.fonts[("Segoe UI", 9)],
            anchor="w",
            justify="left",
        )
        detail.pack(anchor="w")
        self.metric_values[key] = value
        self.metric_details[key] = detail

    def _choose_csv(self) -> None:
        selected = filedialog.askopenfilename(
            title="Select price data",
            initialdir=self.csv_path.parent,
            filetypes=(("CSV files", "*.csv"), ("All files", "*.*")),
        )
        if selected:
            self._load_csv(Path(selected))

    def _load_csv(self, path: Path) -> None:
        try:
            rows = read_csv(path)
        except (OSError, csv.Error, ValueError) as exc:
            messagebox.showerror("Could not load CSV", str(exc), parent=self)
            self.status_label.configure(text=f"Error opening {path.name}")
            return

        self.csv_path = path
        self.rows = rows
        self.sort_column = None
        self._render()
        self.status_label.configure(text=f"{len(rows)} games · {path.name}", fg=MUTED)

    def _render(self) -> None:
        for key, (value, detail) in calculate_metrics(self.rows).items():
            self.metric_values[key].configure(text=value)
            self.metric_details[key].configure(text=detail)
        self._render_table()

    def _render_table(self) -> None:
        query = self.search_var.get().strip().casefold()
        selected_filter = self.filter_var.get()
        visible_rows = [
            row
            for row in self.rows
            if query in row.get("Game Name", "").casefold()
            and (
                selected_filter != "IG cheaper"
                or (_ig_available(row) and _is_ig_better(row.get("IG better", "")))
            )
            and (
                selected_filter != "IG price available"
                or (
                    _ig_available(row)
                    and parse_number(row.get("Instant Gaming Price", "")) is not None
                )
            )
            and (
                selected_filter != "Steam cheaper"
                or (
                    _ig_available(row)
                    and (steam := parse_number(row.get("Steam Price", ""))) is not None
                    and (ig := parse_number(row.get("Instant Gaming Price", "")))
                    is not None
                    and steam < ig
                )
            )
        ]
        if self.sort_column is not None:
            column = self.sort_column
            if column in self.numeric_columns:
                numeric_rows: list[tuple[float, dict[str, str]]] = []
                missing_rows: list[dict[str, str]] = []
                for row in visible_rows:
                    value = (
                        best_price_display(row)[2]
                        if column == "Best Price"
                        else best_discount_display(row)[1]
                        if column == "Best Discount"
                        else (
                            None
                            if column
                            in {"Instant Gaming Price", "Instant Gaming Savings %"}
                            and not _ig_available(row)
                            else parse_number(row.get(column, ""))
                        )
                    )
                    if value is None:
                        missing_rows.append(row)
                    else:
                        numeric_rows.append((value, row))
                numeric_rows.sort(key=lambda item: item[0], reverse=self.sort_reverse)
                visible_rows = [row for _, row in numeric_rows] + missing_rows
            else:
                visible_rows.sort(
                    key=lambda row: row.get(column, "").casefold(),
                    reverse=self.sort_reverse,
                )

        self.tree.delete(*self.tree.get_children())
        for index, row in enumerate(visible_rows):
            ig_price = row.get("Instant Gaming Price", "")
            cheaper = _is_ig_better(row.get("IG better", ""))
            comparison, tag = comparison_display(
                ig_price if _ig_available(row) else "",
                row.get("Steam Price", ""),
                cheaper,
            )
            best_price, best_tag, _ = best_price_display(row)
            values = (
                normalize(row.get("Game Name", "")),
                best_price,
                best_discount_display(row)[0],
                normalize(row.get("Steam Price", "")),
                normalize(row.get("Original Steam Price", "")),
                normalize(row.get("Steam Savings %", "")),
                normalize(ig_price),
                normalize(row.get("Instant Gaming Availability", "")),
                comparison,
                normalize(row.get("Overall Savings", "")),
                normalize(row.get("Instant Gaming Savings %", "")),
            )
            tags = (tag,) if tag == best_tag else (tag, best_tag)
            self.tree.insert("", "end", iid=str(index), values=values, tags=tags)

        self.status_label.configure(
            text=(
                f"{len(visible_rows)} of {len(self.rows)} games · {self.csv_path.name}"
            )
        )
        self._schedule_horizontal_scrollbar_update()

    def _schedule_horizontal_scrollbar_update(self, _: object | None = None) -> None:
        if self.horizontal_update_id is None:
            self.horizontal_update_id = self.after_idle(
                self._update_horizontal_scrollbar
            )

    def destroy(self) -> None:
        if self.horizontal_update_id is not None:
            self.after_cancel(self.horizontal_update_id)
            self.horizontal_update_id = None
        super().destroy()

    def _update_horizontal_scrollbar(self) -> None:
        self.horizontal_update_id = None
        available_width = self.tree.winfo_width()
        if available_width <= 1:
            return

        needs_scrollbar = horizontal_scrollbar_needed(
            [int(self.tree.column(column, "width")) for column in self.columns],
            available_width,
        )
        if needs_scrollbar == self.horizontal_scrollbar_visible:
            return

        if needs_scrollbar:
            self.horizontal_scrollbar.grid(row=1, column=0, sticky="ew")
        else:
            self.horizontal_scrollbar.grid_remove()
        self.horizontal_scrollbar_visible = needs_scrollbar

    def _sort_by(self, column: str) -> None:
        if self.sort_column == column:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_column = column
            self.sort_reverse = False
        self._render_table()

    def _on_filter_change(self, *_: str) -> None:
        self._render_table()

    def _on_font_size_change(self, *_: str) -> None:
        delta = {"Small": -1, "Standard": 0, "Large": 2}[self.font_size_var.get()]
        for (_family, size), selected_font in self.fonts.items():
            selected_font.configure(size=size + delta)
        self.combobox_font.configure(size=self.combobox_font_size + delta)
        style = ttk.Style(self)
        style.configure("Treeview", rowheight=34 + delta * 3)
        style.configure("Treeview.Heading", padding=(10 + delta, 10 + delta))
        style.configure("TCombobox", padding=8 + delta)
        style.configure("TButton", padding=(14 + delta, 9 + delta))
        self.search.grid_configure(ipady=9 + delta)
        for column in self.columns:
            self.tree.column(
                column,
                width=round(
                    (240 if column == "Game Name" else 135) * (10 + delta) / 10
                ),
                minwidth=round(110 * (10 + delta) / 10),
            )
        self._schedule_horizontal_scrollbar_update()


def launch_dashboard(csv_path: Path) -> None:
    """Create the dashboard and run its Tk event loop."""
    dashboard = PriceDashboard(csv_path)
    if _should_detach_console():
        # Allow Tk to paint the window before detaching the launcher console.
        dashboard.after(250, _detach_console)
    dashboard.mainloop()


def _should_detach_console() -> bool:
    """Return whether this Windows launch should detach its console after startup."""
    return sys.platform == "win32" and getattr(sys, "frozen", False)


def _detach_console() -> None:
    """Detach a packaged Windows launch from its console after the GUI appears."""
    if sys.platform != "win32" or not _should_detach_console():
        return

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_console_window = kernel32.GetConsoleWindow
    get_console_window.restype = ctypes.c_void_p
    free_console = kernel32.FreeConsole
    free_console.restype = ctypes.c_int

    if not get_console_window():
        return

    sys.stdout.flush()
    sys.stderr.flush()
    if not free_console():
        raise ctypes.WinError(ctypes.get_last_error())


def main() -> None:
    """Open the dashboard for the supplied CSV or the default output file."""
    csv_path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_CSV
    launch_dashboard(csv_path)


if __name__ == "__main__":
    main()
