"""Base classes for broker parsers.

Subclass TableParser for the usual case (one header row, one position per
row). Subclass BrokerParser directly when the file needs full control, e.g.
several sections or one position spread over multiple rows.
"""

from __future__ import annotations

import datetime as dt
from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from typing import ClassVar

from wfnorm.model import Holding, RowIssue, Severity
from wfnorm.reader import SourceRow

ParseResult = Holding | RowIssue


class BrokerParser(ABC):
    #: Shown in the GUI dropdown and accepted by `wfnorm --broker`.
    name: ClassVar[str]

    #: Currencies the user may pick for the cash balance, for files that do
    #: not state it (the parser still makes its own best guess). Leave empty
    #: when the file states the cash currency, so it cannot be overridden.
    cash_currencies: ClassVar[tuple[str, ...]] = ()

    @abstractmethod
    def detect(self, rows: Sequence[SourceRow]) -> bool:
        """Return True if this file looks like it came from this broker.

        Be strict: if two parsers both claim a file, auto-detect refuses to
        guess and the user has to pick the broker by hand.
        """

    @abstractmethod
    def parse(self, rows: Sequence[SourceRow]) -> Iterator[ParseResult]:
        """Yield a Holding per position and a RowIssue per row that is
        skipped or cannot be parsed. No row should disappear silently."""


class TableParser(BrokerParser):
    """A file with one header row followed by one position per row.

    Set `required_columns` and implement `parse_row`. Lines above the header
    (titles, account info) are ignored automatically.
    """

    #: Header names that must all be present. Used both to find the header
    #: row and to detect the broker, so list enough to be unique to it.
    required_columns: ClassVar[tuple[str, ...]]

    #: How many rows from the top to search for the header.
    header_search_rows: ClassVar[int] = 50

    #: Set True when the table ends at the first blank row and everything
    #: below it (disclaimers, totals...) should be ignored, not parsed.
    stop_at_blank_row: ClassVar[bool] = False

    def find_header(self, rows: Sequence[SourceRow]) -> int | None:
        wanted = set(self.required_columns)
        for index, row in enumerate(rows[: self.header_search_rows]):
            if wanted <= {cell.strip() for cell in row.cells}:
                return index
        return None

    def detect(self, rows: Sequence[SourceRow]) -> bool:
        return self.find_header(rows) is not None

    def snapshot_date(self, rows: Sequence[SourceRow]) -> dt.date | None:
        """Override if the file states its date outside the table, e.g. an
        "As of 31/01/2025" line above the header. It is applied to every
        holding that parse_row returns without a date."""
        return None

    def parse(self, rows: Sequence[SourceRow]) -> Iterator[ParseResult]:
        index = self.find_header(rows)
        if index is None:
            raise ValueError(
                f"{self.name}: no header row containing {', '.join(self.required_columns)}"
            )
        header = [cell.strip() for cell in rows[index].cells]
        snapshot = self.snapshot_date(rows)

        body = rows[index + 1 :]
        for position, row in enumerate(body):
            if self.stop_at_blank_row and row.follows_blank:
                yield RowIssue(
                    Severity.SKIPPED,
                    f"table ends at the blank row above; ignored {len(body) - position} rows below",
                    row.line,
                )
                return
            cells = [cell.strip() for cell in row.cells]
            cells += [""] * (len(header) - len(cells))  # short rows read as blanks
            record = dict(zip(header, cells, strict=False))
            try:
                result = self.parse_row(record)
            except KeyError as exc:
                yield RowIssue(Severity.ERROR, f"missing column {exc.args[0]!r}", row.line)
                continue
            except ValueError as exc:
                yield RowIssue(Severity.ERROR, str(exc), row.line)
                continue

            if result is None:
                result = self.skip("ignored by parser")
            for item in [result] if isinstance(result, Holding | RowIssue) else result:
                # Stamp the source line so parse_row never has to track it.
                if not item.source_line:
                    item = replace(item, source_line=row.line)
                if isinstance(item, Holding) and item.date is None:
                    item = replace(item, date=snapshot)
                yield item

    @staticmethod
    def skip(reason: str) -> RowIssue:
        """Return this from parse_row for rows that are not positions."""
        return RowIssue(Severity.SKIPPED, reason)

    @abstractmethod
    def parse_row(self, row: dict[str, str]) -> ParseResult | Iterable[ParseResult] | None:
        """Turn one record into a Holding.

        `row` maps header name -> stripped cell text. Return:
        - a Holding for a position (use CASH_SYMBOL for a cash balance),
        - a list of Holdings when one row is several,
        - self.skip("why") for rows to leave out (totals, memo lines...).
        Raising ValueError (parse_decimal and parse_date do) reports the row
        as an error and carries on with the next one.
        """
