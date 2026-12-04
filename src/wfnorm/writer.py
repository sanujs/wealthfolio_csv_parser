"""Writes holdings in Wealthfolio's holdings-import CSV layout.

The header matches Wealthfolio's field names exactly, so its import wizard
maps every column without help.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable
from decimal import Decimal
from pathlib import Path

from wfnorm.model import Holding, RowIssue

COLUMNS = ("date", "symbol", "quantity", "avgCost", "currency")


def _number(value: Decimal | None) -> str:
    # 'f' keeps plain digits: never scientific notation, never a thousands separator.
    return "" if value is None else format(value, "f")


def to_row(holding: Holding) -> list[str]:
    h = holding
    return [
        h.date.isoformat() if h.date else "",
        h.symbol,
        _number(h.quantity),
        _number(h.avg_cost),
        h.currency,
    ]


def write_holdings(path: Path, holdings: Iterable[Holding]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        writer.writerows(to_row(holding) for holding in holdings)


def write_issues(path: Path, issues: Iterable[RowIssue]) -> None:
    """Write the rows that were skipped or rejected, with the reason."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["line", "severity", "message", "original row"])
        for issue in issues:
            writer.writerow(
                [issue.source_line or "", issue.severity.value, issue.message, *issue.raw]
            )
