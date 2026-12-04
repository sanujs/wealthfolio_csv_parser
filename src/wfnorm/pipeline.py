"""The functions the CLI and the GUI both call."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from wfnorm.model import Holding, RowIssue, Severity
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

    def count(self, severity: Severity) -> int:
        return sum(issue.severity is severity for issue in self.issues)

    def summary(self) -> str:
        text = (
            f"{self.parser_name}: {len(self.holdings)} holdings, "
            f"{self.count(Severity.ERROR)} errors, {self.count(Severity.SKIPPED)} skipped"
        )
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
    path: Path, parser: BrokerParser | None = None, *, as_of: dt.date | None = None
) -> Result:
    """Parse and validate a broker holdings file. Nothing is written to disk.

    `as_of` dates the holdings whose file gives no date. A date found in the
    file always wins over it.
    """
    try:
        rows = read_rows(path)
    except OSError as exc:
        raise NormalizeError(f"Cannot read {path.name}: {exc.strerror or exc}") from exc
    if not rows:
        raise NormalizeError(f"{path.name} is empty.")

    parser = parser or detect_parser(rows)
    result = Result(parser.name)
    try:
        parsed = list(parser.parse(rows))
    except ValueError as exc:
        raise NormalizeError(str(exc)) from exc

    for item in parsed:
        if isinstance(item, RowIssue):
            result.issues.append(item)
            continue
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
        issue if issue.raw else replace(issue, raw=cells_by_line.get(issue.source_line, ()))
        for issue in result.issues
    ]
    result.issues.sort(key=lambda issue: issue.source_line or 0)
    return result


def default_output(source: Path) -> Path:
    return source.with_name(f"{source.stem}_wealthfolio.csv")


def issues_path_for(output: Path) -> Path:
    return output.with_name(f"{output.stem}_issues.csv")


def export(result: Result, output: Path) -> Path | None:
    """Write the Wealthfolio CSV, plus an issues file when there are any.

    Returns the issues file path, or None if there was nothing to report.
    """
    write_holdings(output, result.holdings)
    issues_path = issues_path_for(output)
    if result.issues:
        write_issues(issues_path, result.issues)
        return issues_path
    issues_path.unlink(missing_ok=True)  # do not leave a stale report from an earlier run
    return None
