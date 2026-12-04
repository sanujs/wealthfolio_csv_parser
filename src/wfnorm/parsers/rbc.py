"""Parser for RBC holdings exports.

Above the holdings table the file has a "Balances as of <Mon D, YYYY>" line,
which dates every holding, and a balances table with one row per currency;
each row's Cash column becomes a $CASH holding in that currency. The
holdings table ends at the first blank row; the disclaimer footer below it
is ignored. Each holding takes its currency from the Currency column.

Real exports for testing go in tests/fixtures/private-*/ (gitignored).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterator, Sequence

from wfnorm.cleaning import parse_date, parse_decimal
from wfnorm.model import CASH_SYMBOL, Holding, RowIssue, Severity
from wfnorm.parsers.base import ParseResult, TableParser
from wfnorm.reader import SourceRow


class RBCBroker(TableParser):
    name = "RBC Broker"
    # A long disclaimer footer follows the holdings after a blank row.
    stop_at_blank_row = True
    required_columns = (
        "Product",
        "Symbol",
        "Name",
        "Quantity",
        "Last Price",
        "Currency",
        "Change $",
        "Change %",
        "Total Book Cost",
        "Total Market Value",
        "Unrealized Gain/Loss $",
        "Unrealized Gain/Loss %",
        "Average Cost",
        "Annual Dividend Amount $",
        "Dividend Ex Date",
        "Load Type",
        "RSP Eligibility",
        "Automatic Investment Plan",
        "DRIP Eligibility",
        "Coupon Rate",
        "Maturity Date",
        "Expiration Date",
        "Open Interest",
    )

    def snapshot_date(self, rows: Sequence[SourceRow]) -> dt.date | None:
        # RBC prints "Balances as of Nov 6, 2026" above the table.
        for row in rows[:5]:
            if row.cells[0].startswith("Balances as of "):
                return parse_date(row.cells[0].removeprefix("Balances as of "), ["%b %d, %Y"])
        return None

    def parse_row(self, row: dict[str, str]) -> Holding | RowIssue:
        return Holding(
            symbol=row["Symbol"],
            quantity=parse_decimal(row["Quantity"]),
            avg_cost=parse_decimal(row["Average Cost"]),
            currency=row["Currency"].strip().upper(),
        )

    #: Header of the per-currency balances table printed above the holdings.
    cash_columns = ("Currency", "Cash", "Investments", "Short", "Total", "Exchange Rate to CAD")

    def parse(self, rows: Sequence[SourceRow]) -> Iterator[ParseResult]:
        header = self.find_header(rows) or 0
        snapshot = self.snapshot_date(rows)
        yield from self.parse_cash(rows[:header], snapshot)
        yield from super().parse(rows)

    def parse_cash(
        self, rows: Sequence[SourceRow], snapshot: dt.date | None
    ) -> Iterator[ParseResult]:
        """Yield a $CASH holding per currency row of the balances table."""
        wanted = set(self.cash_columns)
        start = next(
            (i for i, row in enumerate(rows) if wanted <= {cell.strip() for cell in row.cells}),
            None,
        )
        if start is None:
            return
        columns = [cell.strip() for cell in rows[start].cells]
        currency_at, cash_at = columns.index("Currency"), columns.index("Cash")

        for row in rows[start + 1 :]:
            cells = [cell.strip() for cell in row.cells]
            currency = cells[currency_at] if currency_at < len(cells) else ""
            # The table ends at the first row that is not a currency code
            # (a total line, a section title, or the holdings header).
            if not (len(currency) == 3 and currency.isalpha() and currency.isupper()):
                break
            try:
                amount = parse_decimal(cells[cash_at] if cash_at < len(cells) else "")
            except ValueError as exc:
                yield RowIssue(Severity.ERROR, f"{currency} cash: {exc}", row.line)
                continue
            if amount is None:
                yield RowIssue(Severity.SKIPPED, f"no {currency} cash balance", row.line)
                continue
            yield Holding(
                symbol=CASH_SYMBOL,
                quantity=amount,
                currency=currency,
                date=snapshot,
                source_line=row.line,
            )
