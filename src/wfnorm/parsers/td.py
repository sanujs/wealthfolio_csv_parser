"""Parser for TD holdings exports.

The file starts with an "As of Date,<YYYY-MM-DD HH:MM:SS>" line, which dates
every holding, and has a "Cash,<amount>" line above the holdings table that
becomes a $CASH holding. Rows in the table without a symbol are reported as
skipped. All holdings and cash are recorded in CAD.

Real exports for testing go in tests/fixtures/private-*/ (gitignored).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator, Sequence

from wfnorm.cleaning import parse_date, parse_decimal
from wfnorm.model import CASH_SYMBOL, Holding, RowIssue, Severity
from wfnorm.parsers.base import ParseResult, TableParser
from wfnorm.reader import SourceRow


class TDBroker(TableParser):
    name = "TD Broker"

    required_columns = (
        "Symbol",
        "Market",
        "Description",
        "Quantity",
        "Average Cost",
        "Price",
        "Book Cost",
        "Market Value",
        "Unrealized $",
        "Unrealized %",
        "% of Positions",
        "Loan Value",
        "Change Today $",
        "Change Today %",
        "Bid",
        "Bid Lots",
        "Ask",
        "Ask Lots",
        "Volume",
        "Day Low",
        "Day High",
        "52-wk Low",
        "52-wk High",
    )

    def snapshot_date(self, rows: Sequence[SourceRow]) -> dt.date | None:
        # This broker prints "As of Date,2026-08-15 17:13:23" above the table.
        row = rows[0]
        # The reader splits on the comma, so the label and the timestamp
        # arrive as separate cells.
        if len(row.cells) >= 2 and row.cells[0].strip() == "As of Date":
            return parse_date(row.cells[1], ["%Y-%m-%d %H:%M:%S"])
        return None

    def parse_row(self, row: dict[str, str]) -> Holding | RowIssue:
        if not row["Symbol"]:
            return RowIssue(
                Severity.SKIPPED, f"Skipping {row['Description']} due to missing symbol"
            )
        return Holding(
            symbol=row["Symbol"],
            quantity=parse_decimal(row["Quantity"]),
            avg_cost=parse_decimal(row["Average Cost"]),
            currency="CAD",
        )

    def parse(self, rows: Sequence[SourceRow]) -> Iterator[ParseResult]:
        header = self.find_header(rows) or 0
        snapshot = self.snapshot_date(rows)
        for row in rows[:header]:
            if len(row.cells) >= 2 and row.cells[0].strip() == "Cash":
                try:
                    amount = parse_decimal(row.cells[1])
                except ValueError as exc:
                    yield RowIssue(Severity.ERROR, str(exc), row.line)
                else:
                    yield Holding(
                        symbol=CASH_SYMBOL,
                        quantity=amount,
                        currency="CAD",
                        date=snapshot,
                        source_line=row.line,
                    )
        yield from super().parse(rows)
