"""Checks a Holding against what Wealthfolio's holdings import requires.

Per https://wealthfolio.app/docs/guide/csv-import/: date, symbol and quantity
are required; avgCost and currency are optional.
"""

from __future__ import annotations

from wfnorm.model import Holding


def validate(holding: Holding) -> list[str]:
    """Return the reasons this holding cannot be exported. Empty means valid."""
    h, errors = holding, []
    if not h.symbol:
        errors.append("symbol is required")
    if h.quantity is None:
        errors.append("quantity is required")
    if h.date is None:
        errors.append("date is required")
    if h.avg_cost is not None and h.avg_cost < 0:
        errors.append("avgCost is negative")
    if h.currency and not (len(h.currency) == 3 and h.currency.isalpha() and h.currency.isupper()):
        errors.append(f"currency {h.currency!r} is not a 3-letter ISO code")
    return errors
