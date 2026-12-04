"""The canonical data model every broker parser produces."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

#: Wealthfolio's symbol for a cash balance. The quantity is the cash amount.
CASH_SYMBOL = "$CASH"


@dataclass(frozen=True, slots=True)
class Holding:
    """One position in a holdings snapshot. Fields mirror Wealthfolio's columns."""

    symbol: str
    quantity: Decimal | None
    avg_cost: Decimal | None = None
    currency: str = ""
    # Leave None when the row has no date of its own: the parser's
    # snapshot_date, then the date the user supplies, is used instead.
    date: dt.date | None = None
    # 1-based line in the broker file, used to point issues at the source row.
    source_line: int | None = None


class Severity(StrEnum):
    ERROR = "error"  # the row could not be used and is left out of the output
    SKIPPED = "skipped"  # the parser deliberately ignored the row


@dataclass(frozen=True, slots=True)
class RowIssue:
    """Something worth telling the user about one row of the broker file."""

    severity: Severity
    message: str
    source_line: int | None = None
    raw: tuple[str, ...] = ()
