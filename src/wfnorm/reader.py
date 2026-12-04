"""Read a broker file into raw rows, without interpreting them."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path

_DELIMITERS = ",;\t|"


@dataclass(frozen=True, slots=True)
class SourceRow:
    line: int  # 1-based line in the file where the row ends
    cells: tuple[str, ...]
    # True when one or more blank rows were dropped just above this row.
    follows_blank: bool = False


def read_text(path: Path) -> str:
    """Decode the file as UTF-8 (with or without BOM), else Windows-1252."""
    data = path.read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def sniff_delimiter(text: str) -> str:
    """Pick the delimiter that splits the most lines into the most cells."""
    lines = [line for line in text.splitlines()[:50] if line.strip()]
    best, best_score = ",", 0
    for delimiter in _DELIMITERS:
        score = sum(line.count(delimiter) for line in lines)
        if score > best_score:
            best, best_score = delimiter, score
    return best


def read_rows(path: Path, delimiter: str | None = None) -> list[SourceRow]:
    """Return every non-blank row, each tagged with its line number.

    Preamble and footer lines are kept: finding the real table is the
    parser's job, because only the parser knows the broker's layout. Blank
    rows are dropped, but the row after one is marked `follows_blank`.
    """
    text = read_text(path)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter or sniff_delimiter(text))
    rows = []
    after_blank = False
    for cells in reader:
        if any(cell.strip() for cell in cells):
            rows.append(SourceRow(reader.line_num, tuple(cells), after_blank))
            after_blank = False
        else:
            after_blank = True
    return rows
