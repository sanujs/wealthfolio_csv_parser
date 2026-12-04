"""Helpers for turning messy broker cells into clean values.

Both helpers raise ValueError with a readable message; TableParser turns that
into an error issue for the row, so parsers can call them without try/except.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation

# Whitespace, currency symbols and Swiss-style apostrophes.
_SYMBOLS = re.compile(r"[\s$£€¥']")
# An ISO currency code directly before or after the number: "USD100", "100.00EUR".
_CURRENCY_CODE = re.compile(r"^[A-Z]{3}(?=[\d(+.-])|(?<=[\d)])[A-Z]{3}$")


def parse_decimal(text: str | None, *, decimal_comma: bool = False) -> Decimal | None:
    """Parse a number cell. Blank cells give None.

    Handles currency symbols and codes, thousands separators, a leading or
    trailing minus, and accounting parentheses: "($1,234.50)" -> -1234.50.
    Pass decimal_comma=True for European files: "1.234,50" -> 1234.50.
    """
    if text is None:
        return None
    cleaned = _CURRENCY_CODE.sub("", _SYMBOLS.sub("", text))
    if cleaned in ("", "-", "--"):
        return None

    negative = False
    if cleaned.startswith("(") and cleaned.endswith(")"):
        negative, cleaned = True, cleaned[1:-1]
    if cleaned.endswith("-"):
        negative, cleaned = True, cleaned[:-1]
    elif cleaned.startswith("-"):
        negative, cleaned = True, cleaned[1:]
    cleaned = cleaned.lstrip("+")

    if decimal_comma:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    else:
        cleaned = cleaned.replace(",", "")

    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        raise ValueError(f"not a number: {text!r}") from None
    if not value.is_finite():
        raise ValueError(f"not a number: {text!r}")
    return -value if negative else value


def parse_date(text: str, formats: Sequence[str] = ("%Y-%m-%d",)) -> dt.date:
    """Parse a date cell using the first strptime format that matches.

    Always pass the broker's exact format(s): guessing between DD/MM and MM/DD
    is how dates get silently corrupted.
    """
    cleaned = text.strip()
    for fmt in formats:
        try:
            return dt.datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"date {text!r} does not match {' or '.join(formats)}")
