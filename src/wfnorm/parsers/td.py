"""Parser for TD holdings exports.

The file starts with an "As of Date,<YYYY-MM-DD HH:MM:SS>" line, which dates
every holding, and has a "Cash,<amount>" line above the holdings table that
becomes a $CASH holding. Rows in the table without a symbol are reported as
skipped. The export has no currency column, so each holding's currency is
inferred from its Market column ("CA" -> CAD, "US" -> USD); a row with any
other market is reported as an error. The cash line has no market either:
it is recorded in USD when every holding is on the US market (a USD
account), and in CAD otherwise. The user can override the cash currency
(`cash_currencies`); holdings always follow their market.

Real exports for testing go in tests/fixtures/private-*/ (gitignored).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator, Sequence

from wfnorm.cleaning import parse_date, parse_decimal
from wfnorm.model import CASH_SYMBOL, Holding, RowIssue, Severity
from wfnorm.parsers.base import ParseResult, TableParser
from wfnorm.reader import SourceRow

#: Currency of the holdings listed on each market in the Market column.
MARKET_CURRENCIES = {"CA": "CAD", "US": "USD"}


class TDBroker(TableParser):
    name = "TD Broker"
    cash_currencies = ("CAD", "USD")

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
        market = row["Market"].strip().upper()
        currency = MARKET_CURRENCIES.get(market)
        if currency is None:
            return RowIssue(
                Severity.ERROR,
                f"Unknown market {row['Market']!r} for {row['Symbol']}; "
                f"expected one of {', '.join(MARKET_CURRENCIES)}",
            )
        return Holding(
            symbol=row["Symbol"],
            quantity=parse_decimal(row["Quantity"]),
            avg_cost=parse_decimal(row["Average Cost"]),
            currency=currency,
        )

    def parse(self, rows: Sequence[SourceRow]) -> Iterator[ParseResult]:
        header = self.find_header(rows) or 0
        snapshot = self.snapshot_date(rows)
        table = list(super().parse(rows))
        currencies = {item.currency for item in table if isinstance(item, Holding)}
        cash_currency = "USD" if currencies == {"USD"} else "CAD"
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
                        currency=cash_currency,
                        date=snapshot,
                        source_line=row.line,
                    )
        yield from table
