"""The functions the CLI and the GUI both call."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from wfnorm.model import CASH_SYMBOL, Holding, RowIssue, Severity
from wfnorm.parsers.base import BrokerParser
from wfnorm.reader import SourceRow, read_rows
from wfnorm.registry import all_parsers
from wfnorm.validate import validate
from wfnorm.writer import write_holdings, write_issues


class NormalizeError(Exception):
    """The file could not be processed at all. The message is user-facing."""


@dataclass
class Result:
    parser_name: str
    holdings: list[Holding] = field(default_factory=list)
    issues: list[RowIssue] = field(default_factory=list)
    #: Set when the file had no date and the caller's as_of date was used.
    fallback_date: dt.date | None = None
    #: The cash currencies the user may choose from (the parser's
    #: cash_currencies); empty when the file states the cash currency.
    cash_currencies: tuple[str, ...] = ()
    #: True when the caller overrode the cash currency the parser chose.
    cash_overridden: bool = False

    @property
    def cash_currency(self) -> str | None:
        """The currency of the cash balance, or None if there is no single one."""
        found = {h.currency for h in self.holdings if h.symbol == CASH_SYMBOL}
        return found.pop() if len(found) == 1 else None

    def count(self, severity: Severity) -> int:
        return sum(issue.severity is severity for issue in self.issues)

    def summary(self) -> str:
        text = (
            f"{self.parser_name}: {len(self.holdings)} holdings, "
            f"{self.count(Severity.ERROR)} errors, {self.count(Severity.SKIPPED)} skipped"
        )
        if self.cash_currencies and self.cash_currency:
            how = "chosen" if self.cash_overridden else "detected"
            text += f", cash in {self.cash_currency} ({how})"
        if self.fallback_date:
            text += f" (no date in file; used {self.fallback_date.isoformat()})"
        return text


def detect_parser(rows: Sequence[SourceRow]) -> BrokerParser:
    matches = [parser for parser in all_parsers() if parser.detect(rows)]
    if not matches:
        raise NormalizeError("No broker parser recognises this file. Pick the broker manually.")
    if len(matches) > 1:
        names = ", ".join(parser.name for parser in matches)
        raise NormalizeError(f"Several parsers recognise this file ({names}). Pick one manually.")
    return matches[0]


def normalize(
    path: Path,
    parser: BrokerParser | None = None,
    *,
    as_of: dt.date | None = None,
    cash_currency: str | None = None,
) -> Result:
    """Parse and validate a broker holdings file. Nothing is written to disk.

    `as_of` dates the holdings whose file gives no date. A date found in the
    file always wins over it.

    `cash_currency` replaces the currency the parser chose for the cash
    balance. Only parsers that list it in `cash_currencies` accept one.
    """
    try:
        rows = read_rows(path)
    except OSError as exc:
        raise NormalizeError(f"Cannot read {path.name}: {exc.strerror or exc}") from exc
    if not rows:
        raise NormalizeError(f"{path.name} is empty.")

    parser = parser or detect_parser(rows)
    if cash_currency is not None:
        cash_currency = cash_currency.strip().upper()
        if not parser.cash_currencies:
            raise NormalizeError(
                f"{parser.name} files state their cash currency; it cannot be overridden."
            )
        if cash_currency not in parser.cash_currencies:
            choices = ", ".join(parser.cash_currencies)
            raise NormalizeError(f"Cash currency must be one of {choices}, not {cash_currency}.")
    result = Result(
        parser.name,
        cash_currencies=parser.cash_currencies,
        cash_overridden=cash_currency is not None,
    )
    try:
        parsed = list(parser.parse(rows))
    except ValueError as exc:
        raise NormalizeError(str(exc)) from exc

    for item in parsed:
        if isinstance(item, RowIssue):
            result.issues.append(item)
            continue
        if cash_currency is not None and item.symbol == CASH_SYMBOL:
            item = replace(item, currency=cash_currency)
        if item.date is None and as_of is not None:
            item = replace(item, date=as_of)
            result.fallback_date = as_of
        errors = validate(item)
        if errors:
            result.issues.append(RowIssue(Severity.ERROR, "; ".join(errors), item.source_line))
        else:
            result.holdings.append(item)

    # Attach the original cells so the issues file shows what was in the row.
    cells_by_line = {row.line: row.cells for row in rows}
    result.issues = [
        replace(issue, raw=cells_by_line.get(issue.source_line, ()))
        if not issue.raw and issue.source_line is not None
        else issue
        for issue in result.issues
    ]
    result.issues.sort(key=lambda issue: issue.source_line or 0)
    return result


def default_output(source: Path) -> Path:
    return source.with_name(f"{source.stem}_wealthfolio.csv")


def issues_path_for(output: Path) -> Path:
    return output.with_name(f"{output.stem}_issues.csv")


def export(result: Result, output: Path, *, debug: bool = False) -> Path | None:
    """Write the Wealthfolio CSV.

    With `debug`, also write `<output>_issues.csv` listing every skipped or
    rejected row with its original cells. Returns that file's path, or None
    if none was written.
    """
    write_holdings(output, result.holdings)
    if not debug:
        return None
    issues_path = issues_path_for(output)
    if result.issues:
        write_issues(issues_path, result.issues)
        return issues_path
    issues_path.unlink(missing_ok=True)  # do not leave a stale report from an earlier run
    return None
