"""Tests for CSV price-comparison output."""

import csv
import tempfile
import unittest
from pathlib import Path

from steam_prices.csv_export import write_prices_to_csv


class CsvExportTests(unittest.TestCase):
    def test_writes_comparison_fields(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "prices.csv"
            write_prices_to_csv(
                [("Example Game", "20.00€", "15.00€", "25.00€")], output_path
            )

            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))

        self.assertEqual(row["Game Name"], "Example Game")
        self.assertEqual(row["IG better"], "True")
        self.assertEqual(row["Ersparnis absolut"], "10.00€")
        self.assertEqual(row["Ersparnis absolut %"], "40.00%")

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
            write_prices_to_csv([("Game", "Free", "1.00€", "")], output_path)
            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))

        self.assertEqual(row["IG better"], "False")
        self.assertEqual(row["Ersparnis absolut"], "0.00€")

    def test_missing_prices_leave_comparison_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "prices.csv"
            write_prices_to_csv([("Example", "20.00€", "Not found", "")], output_path)
            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))
        self.assertEqual(row["IG better"], "")

    def test_currency_error_does_not_overwrite_existing_csv(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "prices.csv"
            output_path.write_text("existing", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Währung"):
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
                [("Example", "$20.00", "$15.00", "$25.00")],
                output_path,
                currency="USD",
                country_code="US",
            )
            with output_path.open(encoding="utf-8-sig", newline="") as handle:
                row = next(csv.DictReader(handle))
        self.assertEqual(row["IG better"], "True")
        self.assertEqual(row["Ersparnis absolut"], "10.00 USD")


if __name__ == "__main__":
    unittest.main()
