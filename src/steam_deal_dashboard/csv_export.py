"""CSV serialization for Steam and Instant Gaming price comparisons."""

import csv
import re
import sys
import tempfile
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Literal, TypeAlias

from steam_deal_dashboard.pricing import (
    PRICE_NUMBER_PATTERN,
    parse_price,
    parse_price_number,
)

CsvRow: TypeAlias = Mapping[str, str] | tuple[str, ...]
BestPriceSource = Literal["ig", "steam", "tie", "none"]

FIELDNAMES = [
    "Game Name",
    "Steam Price",
    "Original Steam Price",
    "Instant Gaming Price",
    "Instant Gaming Availability",
    "IG better",
    "Overall Savings",
    "Overall Savings %",
    "Steam Savings",
    "Steam Savings %",
    "Instant Gaming Savings",
    "Instant Gaming Savings %",
]

FORMULA_PREFIXES = ("=", "+", "-", "@")


def _read_csv_with_encoding(path: Path, encoding: str) -> list[dict[str, str]]:
    with path.open("r", encoding=encoding, newline="") as handle:
        reader = csv.DictReader(handle)
        missing = set(FIELDNAMES) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(
                f"CSV is missing required columns: {', '.join(sorted(missing))}"
            )
        rows: list[dict[str, str]] = []
        for row in reader:
            cleaned_row: dict[str, str] = {}
            for key, value in row.items():
                if key is None:
                    continue
                cleaned_row[key] = value.strip() if isinstance(value, str) else ""
            rows.append(cleaned_row)
        return rows


def read_csv(path: Path) -> list[dict[str, str]]:
    """Read CSV rows, trying common Windows and UTF-8 encodings."""
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return _read_csv_with_encoding(path, encoding)
        except UnicodeDecodeError:
            continue
    return _read_csv_with_encoding(path, "latin-1")


def parse_number(value: str) -> float | None:
    """Parse localized currency or percentage text into a numeric value."""
    value = value.strip().replace("\xa0", "").replace(" ", "")
    if value.casefold() in {"free", "freetoplay", "kostenlos"}:
        return 0.0
    if not value:
        return None
    match = re.search(rf"-?{PRICE_NUMBER_PATTERN}", value)
    if match is None:
        return None
    return parse_price_number(match.group())


def best_price_details(
    steam_price: str, instant_price: str, availability: str
) -> tuple[str, BestPriceSource, float | None]:
    """Return the lowest available current price, its source, and numeric value."""
    steam_value = parse_number(steam_price)
    instant_value = (
        parse_number(instant_price) if availability.strip() == "In stock" else None
    )

    if instant_value is not None and (
        steam_value is None or instant_value < steam_value
    ):
        return f"{instant_price.strip()} · IG", "ig", instant_value
    if steam_value is not None and (
        instant_value is None or steam_value < instant_value
    ):
        return f"{steam_price.strip()} · Steam", "steam", steam_value
    if steam_value is not None and instant_value is not None:
        return f"{steam_price.strip()} · Steam + IG", "tie", steam_value
    return "—", "none", None


def best_discount_details(
    original_steam_price: str, steam_price: str, instant_price: str, availability: str
) -> tuple[str, float | None]:
    """Calculate the best current price's discount against the original Steam price."""
    original = parse_number(original_steam_price)
    _, _, best_price = best_price_details(steam_price, instant_price, availability)
    if original is None or original <= 0 or best_price is None:
        return "", None
    percentage = (original - best_price) / original * 100
    return f"{percentage:.2f}%", percentage


def default_csv_path() -> Path:
    """Choose a shared default path for source, installed and frozen runs."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "steam_prices.csv"
    module_dir = Path(__file__).resolve().parent
    project_dir = module_dir.parent.parent
    if module_dir.parent.name == "src" and (project_dir / "pyproject.toml").is_file():
        return project_dir / "steam_prices.csv"
    return Path.cwd() / "steam_prices.csv"


def sanitize_csv_text(value: str) -> str:
    """Prefix spreadsheet formula markers, including after leading whitespace."""
    if value.lstrip().startswith(FORMULA_PREFIXES):
        return f"'{value}"
    return value


def _calculate_savings(
    base_value: float | None, compare_value: float | None, currency: str
) -> tuple[str, str]:
    """Return the absolute and relative savings against a base price."""
    if base_value is None or compare_value is None:
        return "", ""
    difference = base_value - compare_value
    percentage = difference / base_value * 100 if base_value else None
    return (
        f"{difference:.2f}€" if currency == "EUR" else f"{difference:.2f} {currency}",
        f"{percentage:.2f}%" if percentage is not None else "",
    )


def write_prices_to_csv(
    rows: Iterable[CsvRow],
    output_path: Path,
    currency: str = "EUR",
    country_code: str = "DE",
    include_best_price: bool = False,
    include_best_discount: bool = False,
) -> Path:
    """Write comparison rows using the dashboard schema and return the path."""
    with tempfile.NamedTemporaryFile(
        dir=output_path.parent,
        prefix=f".{output_path.name}.",
        suffix=".tmp",
        delete=False,
    ) as temporary:
        temporary_path = Path(temporary.name)

    try:
        _write_prices_to_csv(
            rows,
            temporary_path,
            currency.upper(),
            country_code.upper(),
            include_best_price=include_best_price,
            include_best_discount=include_best_discount,
        )
        temporary_path.replace(output_path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return output_path


def _write_prices_to_csv(
    rows: Iterable[CsvRow],
    output_path: Path,
    currency: str,
    country_code: str,
    *,
    include_best_price: bool = False,
    include_best_discount: bool = False,
) -> None:
    """Write all rows to a temporary file before replacing the output."""
    with output_path.open("w", encoding="utf-8-sig", newline="") as handle:
        fieldnames = list(FIELDNAMES)
        if include_best_price:
            fieldnames.append("Best Price")
        if include_best_discount:
            fieldnames.append("Best Discount")
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            if isinstance(row, tuple):
                if len(row) >= 4:
                    game_name, steam_price, instant_price, original_steam_price = (
                        row[0],
                        row[1],
                        row[2],
                        row[3],
                    )
                elif len(row) == 3:
                    game_name, steam_price, instant_price = row
                    original_steam_price = ""
                else:
                    raise ValueError("CSV result tuples must contain at least 3 values")
                availability = row[4] if len(row) >= 5 else "Unknown"
            else:
                game_name = row.get("Game Name", "")
                steam_price = row.get("Steam Price", "")
                instant_price = row.get("Instant Gaming Price", "")
                original_steam_price = row.get("Original Steam Price", "")
                availability = row.get("Instant Gaming Availability", "Unknown")

            steam_value = parse_price(steam_price, currency, country_code=country_code)
            original_value = parse_price(
                original_steam_price, currency, country_code=country_code
            )
            parsed_instant = parse_price(instant_price, currency, source="instant")
            instant_value = parsed_instant if availability == "In stock" else None
            ig_better = (
                instant_value < steam_value
                if steam_value is not None and instant_value is not None
                else ""
            )

            base_value = original_value if original_value is not None else steam_value
            # Overall savings compare the list price with the best current price.
            current_values = [
                value for value in (steam_value, instant_value) if value is not None
            ]
            lowest_value = (
                min((*current_values, original_value))
                if current_values and original_value is not None
                else min(current_values, default=None)
            )
            absolute_savings, absolute_percentage = _calculate_savings(
                base_value, lowest_value, currency
            )
            steam_savings, steam_percentage = _calculate_savings(
                base_value, steam_value, currency
            )
            instant_savings, instant_percentage = _calculate_savings(
                base_value, instant_value, currency
            )

            output_row = {
                "Game Name": sanitize_csv_text(game_name),
                "Steam Price": sanitize_csv_text(steam_price),
                "Original Steam Price": sanitize_csv_text(original_steam_price),
                "Instant Gaming Price": sanitize_csv_text(instant_price),
                "Instant Gaming Availability": sanitize_csv_text(availability),
                "IG better": ig_better,
                "Overall Savings": absolute_savings,
                "Overall Savings %": absolute_percentage,
                "Steam Savings": steam_savings,
                "Steam Savings %": steam_percentage,
                "Instant Gaming Savings": instant_savings,
                "Instant Gaming Savings %": instant_percentage,
            }
            if include_best_price:
                best_price, _, _ = best_price_details(
                    steam_price, instant_price, availability
                )
                output_row["Best Price"] = sanitize_csv_text(best_price)
            if include_best_discount:
                discount, _ = best_discount_details(
                    original_steam_price, steam_price, instant_price, availability
                )
                output_row["Best Discount"] = discount
            writer.writerow(output_row)
