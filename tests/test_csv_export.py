"""Tests for CSV price-comparison output."""

import csv
import tempfile
import unittest
from pathlib import Path

from steam_deal_dashboard.csv_export import write_prices_to_csv


class CsvExportTests(unittest.TestCase):
    def test_rejects_non_tuple_and_short_tuple_csv_rows(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            with self.assertRaisesRegex(ValueError, "at least 3 values"):
                write_prices_to_csv([("Only", "20€")], path)
            with self.assertRaisesRegex(ValueError, "at least 3 values"):
                write_prices_to_csv([("Only",)], path)

    def test_writes_three_value_tuple_with_default_availability(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            write_prices_to_csv([("Game", "20€", "15€")], path)
            with path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))
        self.assertEqual(row["Instant Gaming Availability"], "Unknown")
        self.assertEqual(row["Instant Gaming Savings"], "")

    def test_writes_comparison_fields(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "prices.csv"
            write_prices_to_csv(
                [("Example Game", "20.00€", "15.00€", "25.00€", "In stock")],
                output_path,
            )

            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))

        self.assertEqual(row["Game Name"], "Example Game")
        self.assertEqual(row["IG better"], "True")
        self.assertEqual(row["Overall Savings"], "10.00€")
        self.assertEqual(row["Overall Savings %"], "40.00%")
        self.assertNotIn("Best Price", row)
        self.assertNotIn("Best Discount", row)

    def test_best_columns_use_available_price_and_original_steam_baseline(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            write_prices_to_csv(
                [
                    ("IG", "20€", "15€", "25€", "In stock"),
                    ("Steam", "15€", "1€", "25€", "Out of stock"),
                    ("Tie", "15€", "15€", "25€", "In stock"),
                    ("Missing baseline", "20€", "15€", "", "In stock"),
                    ("Zero baseline", "Free", "1€", "0€", "In stock"),
                    ("Missing price", "", "1€", "25€", "Unknown"),
                ],
                path,
                include_best_price=True,
                include_best_discount=True,
            )
            with path.open(encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                self.assertEqual(
                    (reader.fieldnames or [])[-2:], ["Best Price", "Best Discount"]
                )
                rows = list(reader)
        self.assertEqual(
            [(row["Best Price"], row["Best Discount"]) for row in rows],
            [
                ("15€ · IG", "40.00%"),
                ("15€ · Steam", "40.00%"),
                ("15€ · Steam + IG", "40.00%"),
                ("15€ · IG", ""),
                ("Free · Steam", ""),
                ("—", ""),
            ],
        )

    def test_best_price_column_is_opt_in_and_uses_dashboard_calculation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "prices.csv"
            write_prices_to_csv(
                [
                    ("IG lower", "20€", "15€", "25€", "In stock"),
                    ("Steam lower", "15€", "1€", "25€", "Out of stock"),
                    ("No price", "", "1€", "", "Unknown"),
                ],
                output_path,
                include_best_price=True,
            )

            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                if reader.fieldnames is None:
                    self.fail("CSV output is missing its header")
                self.assertEqual(reader.fieldnames[-1], "Best Price")
                rows = list(reader)

        self.assertEqual(
            [row["Best Price"] for row in rows],
            ["15€ · IG", "15€ · Steam", "—"],
        )

    def test_sanitizes_formula_like_external_fields(self) -> None:
        unsafe_values = ("=1+1", "+1+1", "-1+1", "@SUM(A1:A2)", " \t=1+1")
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "prices.csv"
            write_prices_to_csv(
                [(value, value, value, value) for value in unsafe_values], output_path
            )

            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))

        external_fields = (
            "Game Name",
            "Steam Price",
            "Original Steam Price",
            "Instant Gaming Price",
        )
        for row, original in zip(rows, unsafe_values, strict=True):
            for field in external_fields:
                self.assertEqual(row[field], f"'{original}")

    def test_free_steam_game_has_zero_savings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "prices.csv"
            write_prices_to_csv(
                [("Game", "Free", "1.00€", "", "In stock")], output_path
            )
            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))

        self.assertEqual(row["IG better"], "False")
        self.assertEqual(row["Overall Savings"], "0.00€")

    def test_missing_prices_leave_comparison_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "prices.csv"
            write_prices_to_csv([("Example", "20.00€", "Not found", "")], output_path)
            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))
        self.assertEqual(row["IG better"], "")

    def test_overall_savings_require_an_available_current_price(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            write_prices_to_csv(
                [
                    ("Missing", "", "Not found", "40€", "Not found"),
                    ("Unavailable", "", "25€", "40€", "Unknown"),
                    ("Available", "", "25€", "40€", "In stock"),
                ],
                path,
            )
            with path.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
        self.assertEqual(
            [(row["Overall Savings"], row["Overall Savings %"]) for row in rows],
            [("", ""), ("", ""), ("15.00€", "37.50%")],
        )

    def test_currency_error_does_not_overwrite_existing_csv(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "prices.csv"
            output_path.write_text("existing", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "currency"):
                write_prices_to_csv(
                    [("Valid", "20.00€", "15.00€", ""), ("Bad", "$19.99", "15€", "")],
                    output_path,
                )
            self.assertEqual(output_path.read_text(encoding="utf-8"), "existing")
            self.assertEqual(list(Path(directory).iterdir()), [output_path])

    def test_calculates_savings_in_selected_currency(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "prices.csv"
            write_prices_to_csv(
                [("Example", "$20.00", "$15.00", "$25.00", "In stock")],
                output_path,
                currency="USD",
                country_code="US",
            )
            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))
        self.assertEqual(row["IG better"], "True")
        self.assertEqual(row["Overall Savings"], "10.00 USD")

    def test_unavailable_prices_are_retained_but_not_compared(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prices.csv"
            write_prices_to_csv(
                [
                    ("Sold out", "8€", "1€", "10€", "Out of stock"),
                    ("Unknown", "8€", "1€", "10€", "Unknown"),
                ],
                path,
            )
            with path.open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
        for row, status in zip(rows, ("Out of stock", "Unknown"), strict=True):
            self.assertEqual(row["Instant Gaming Price"], "1€")
            self.assertEqual(row["Instant Gaming Availability"], status)
            self.assertEqual(row["IG better"], "")
            self.assertEqual(row["Instant Gaming Savings"], "")
            self.assertEqual(row["Instant Gaming Savings %"], "")
            self.assertEqual(row["Overall Savings"], "2.00€")


if __name__ == "__main__":
    unittest.main()
