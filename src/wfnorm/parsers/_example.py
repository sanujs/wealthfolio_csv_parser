"""Example parser for a made-up broker. Copy this file to start a real one.

The leading underscore keeps the registry from loading it, so it never shows
up in the broker list or claims a file during auto-detect. Your copy, named
after the broker without an underscore, is picked up automatically.

The format it reads is in tests/fixtures/example/input.csv, which the tests
use to exercise the shared parsing code.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence

from wfnorm.cleaning import parse_date, parse_decimal
from wfnorm.model import CASH_SYMBOL, Holding, RowIssue
from wfnorm.parsers.base import TableParser
from wfnorm.reader import SourceRow


class ExampleBroker(TableParser):
    name = "Example Broker"
    required_columns = ("Symbol", "Quantity", "Average Cost", "Market Value")

    def snapshot_date(self, rows: Sequence[SourceRow]) -> dt.date | None:
        # This broker prints "As of 01/31/2025" above the table.
        for row in rows[:5]:
            if row.cells[0].startswith("As of "):
                return parse_date(row.cells[0].removeprefix("As of "), ["%m/%d/%Y"])
        return None

    def parse_row(self, row: dict[str, str]) -> Holding | RowIssue:
        if row["Symbol"] == "Total":
            return self.skip("totals row")

        if row["Symbol"] == "Cash":
            # Wealthfolio wants cash as $CASH with the balance as the quantity.
            return Holding(
                symbol=CASH_SYMBOL,
                quantity=parse_decimal(row["Market Value"]),
                currency=row["Currency"],
            )

        return Holding(
            symbol=row["Symbol"],
            quantity=parse_decimal(row["Quantity"]),
            avg_cost=parse_decimal(row["Average Cost"]),
            currency=row["Currency"],
        )
