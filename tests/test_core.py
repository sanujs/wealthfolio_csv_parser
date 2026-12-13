import datetime as dt
from decimal import Decimal
from pathlib import Path

import pytest

from wfnorm import pipeline
from wfnorm.cleaning import parse_date, parse_decimal
from wfnorm.cli import main
from wfnorm.model import Holding, Severity
from wfnorm.parsers._example import ExampleBroker
from wfnorm.parsers.base import TableParser
from wfnorm.parsers.rbc import RBCBroker
from wfnorm.parsers.td import TDBroker
from wfnorm.pipeline import NormalizeError, issues_path_for, normalize
from wfnorm.reader import read_rows
from wfnorm.registry import all_parsers, get_parser
from wfnorm.validate import validate
from wfnorm.writer import to_row

EXAMPLE = Path(__file__).parent / "fixtures" / "example" / "input.csv"
DAY = dt.date(2025, 1, 15)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1,234.50", "1234.50"),
        ("$380.50", "380.50"),
        ("($3,809.95)", "-3809.95"),
        ("-12.5", "-12.5"),
        ("12.5-", "-12.5"),
        ("€ 1 000.25", "1000.25"),
        ("100.00 USD", "100.00"),
        ("0.00000001", "0.00000001"),
    ],
)
def test_parse_decimal(text: str, expected: str) -> None:
    assert parse_decimal(text) == Decimal(expected)


def test_parse_decimal_decimal_comma() -> None:
    assert parse_decimal("1.234,50", decimal_comma=True) == Decimal("1234.50")


@pytest.mark.parametrize("text", ["", "  ", "-", "--", None])
def test_parse_decimal_blank_is_none(text: str | None) -> None:
    assert parse_decimal(text) is None


@pytest.mark.parametrize("text", ["abc", "1.2.3", "12x"])
def test_parse_decimal_rejects_garbage(text: str) -> None:
    with pytest.raises(ValueError, match="not a number"):
        parse_decimal(text)


def test_parse_date() -> None:
    assert parse_date(" 15/01/2025 ", ["%Y-%m-%d", "%d/%m/%Y"]) == DAY
    with pytest.raises(ValueError, match="does not match"):
        parse_date("01/15/2025", ["%d/%m/%Y"])


def test_reader_handles_bom_semicolons_and_cp1252(tmp_path: Path) -> None:
    path = tmp_path / "in.csv"
    path.write_bytes("﻿Datum;Betrag\r\n\r\n01.02.2025;1,50\r\n".encode())
    rows = read_rows(path)
    assert [row.cells for row in rows] == [("Datum", "Betrag"), ("01.02.2025", "1,50")]
    assert [row.line for row in rows] == [1, 3]

    path.write_bytes("Name,Value\nCaf\xe9,1\n".encode("latin-1"))
    assert read_rows(path)[1].cells == ("Café", "1")


def test_validate() -> None:
    assert validate(Holding("MSFT", Decimal("10"), Decimal("380.5"), "USD", DAY)) == []
    assert validate(Holding("$CASH", Decimal("1000"), date=DAY)) == []
    assert validate(Holding("", Decimal("1"), date=DAY))
    assert validate(Holding("MSFT", None, date=DAY))
    assert validate(Holding("MSFT", Decimal("1")))  # no date
    assert validate(Holding("MSFT", Decimal("1"), Decimal("-1"), date=DAY))
    assert validate(Holding("MSFT", Decimal("1"), currency="usd", date=DAY))


def test_writer_never_uses_scientific_notation() -> None:
    row = to_row(Holding("X", Decimal("1E+3"), Decimal("1E-8"), "USD", DAY))
    assert row == ["2025-01-15", "X", "1000", "0.00000001", "USD"]


def test_registry_hides_example_parser() -> None:
    names = [parser.name for parser in all_parsers()]
    assert names  # the real brokers are found
    assert "Example Broker" not in names
    with pytest.raises(KeyError):
        get_parser("example broker")
    with pytest.raises(KeyError):
        get_parser("nope")


def test_example_is_never_auto_detected() -> None:
    with pytest.raises(NormalizeError, match="No broker parser"):
        normalize(EXAMPLE, as_of=DAY)


def test_pipeline_reports_every_dropped_row() -> None:
    result = normalize(EXAMPLE, ExampleBroker(), as_of=DAY)
    assert result.parser_name == "Example Broker"
    assert [h.symbol for h in result.holdings] == ["MSFT", "VOO", "$CASH"]
    # The file's own "As of" date wins over as_of.
    assert {h.date for h in result.holdings} == {dt.date(2025, 1, 31)}
    assert result.fallback_date is None
    by_line = {issue.source_line: issue for issue in result.issues}
    assert by_line[8].severity is Severity.ERROR  # no quantity
    assert by_line[9].severity is Severity.ERROR  # "1x" is not a number
    assert by_line[10].severity is Severity.SKIPPED  # totals row
    assert by_line[8].raw[0] == "TSLA"


class Undated(TableParser):
    name = "Undated"
    required_columns = ("Ticker", "Units")

    def parse_row(self, row: dict[str, str]) -> Holding:
        return Holding(row["Ticker"], parse_decimal(row["Units"]))


def test_as_of_dates_files_without_a_date(tmp_path: Path) -> None:
    path = tmp_path / "undated.csv"
    path.write_text("Ticker,Units\nMSFT,3\n")

    dated = normalize(path, Undated(), as_of=DAY)
    assert [h.date for h in dated.holdings] == [DAY]
    assert dated.fallback_date == DAY

    undated = normalize(path, Undated())
    assert undated.holdings == []
    assert "date is required" in undated.issues[0].message


def test_unrecognised_file_is_a_clear_error(tmp_path: Path) -> None:
    path = tmp_path / "other.csv"
    path.write_text("a,b\n1,2\n")
    with pytest.raises(NormalizeError, match="No broker parser"):
        normalize(path)


def test_cli_writes_output_and_issues(
    tmp_path: Path, capsys: pytest.CaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert main(["--list-brokers"]) == 0
    assert "Example Broker" not in capsys.readouterr().out

    # The example parser is unregistered; let auto-detect see it for this test.
    monkeypatch.setattr(pipeline, "all_parsers", lambda: (ExampleBroker(),))
    output = tmp_path / "out.csv"
    assert main([str(EXAMPLE), "-o", str(output)]) == 1  # the fixture has rejected rows
    assert output.exists() and not issues_path_for(output).exists()
    assert "3 holdings, 2 errors, 1 skipped" in capsys.readouterr().out

    assert main([str(EXAMPLE), "-o", str(output), "--debug"]) == 1
    assert issues_path_for(output).exists()

    assert main([str(tmp_path / "missing.csv")]) == 2


def test_stop_at_blank_row_ignores_footer(tmp_path: Path) -> None:
    class Footered(TableParser):
        name = "Footered"
        required_columns = ("Symbol", "Qty")
        stop_at_blank_row = True

        def parse_row(self, row: dict[str, str]) -> Holding:
            return Holding(symbol=row["Symbol"], quantity=parse_decimal(row["Qty"]))

    path = tmp_path / "in.csv"
    path.write_text("Title\n\nSymbol,Qty\nAAA,1\nBBB,2\n,,\nDisclaimer line\nMore text,x\n")
    results = list(Footered().parse(read_rows(path)))

    assert [r.symbol for r in results if isinstance(r, Holding)] == ["AAA", "BBB"]
    issues = [r for r in results if not isinstance(r, Holding)]
    assert len(issues) == 1
    assert issues[0].severity is Severity.SKIPPED
    assert issues[0].source_line == 7
    assert "ignored 2 rows" in issues[0].message


def test_rbc_holdings_use_their_own_currency(tmp_path: Path) -> None:
    columns = RBCBroker.required_columns
    blank = dict.fromkeys(columns, "")

    def line(**values: str) -> str:
        return ",".join({**blank, **values}[column] for column in columns)

    path = tmp_path / "rbc.csv"
    path.write_text(
        "\n".join(
            [
                '"Balances as of Jan 31, 2025"',
                ",".join(columns),
                line(Symbol="AAPL", Quantity="5", Currency="USD", **{"Average Cost": "150"}),
                line(Symbol="RY", Quantity="10", Currency="CAD", **{"Average Cost": "120"}),
            ]
        )
        + "\n"
    )
    result = normalize(path, RBCBroker())
    assert [(h.symbol, h.currency) for h in result.holdings] == [("AAPL", "USD"), ("RY", "CAD")]


def test_td_holdings_take_currency_from_market(tmp_path: Path) -> None:
    columns = TDBroker.required_columns
    blank = dict.fromkeys(columns, "")

    def line(**values: str) -> str:
        return ",".join({**blank, **values}[column] for column in columns)

    path = tmp_path / "td.csv"
    path.write_text(
        "\n".join(
            [
                "As of Date,2025-01-31 17:00:00",
                "Cash,100.00",
                ",".join(columns),
                line(Symbol="AAPL", Market="US", Quantity="5", **{"Average Cost": "150"}),
                line(Symbol="RY", Market="CA", Quantity="10", **{"Average Cost": "120"}),
                line(Symbol="XYZ", Market="UK", Quantity="1", **{"Average Cost": "1"}),
            ]
        )
        + "\n"
    )
    result = normalize(path, TDBroker())
    assert [(h.symbol, h.currency) for h in result.holdings] == [
        ("$CASH", "CAD"),
        ("AAPL", "USD"),
        ("RY", "CAD"),
    ]
    errors = [i for i in result.issues if i.severity is Severity.ERROR]
    assert len(errors) == 1
    assert "'UK'" in errors[0].message


def _td_export(tmp_path: Path, *holdings: dict[str, str]) -> Path:
    columns = TDBroker.required_columns
    blank = dict.fromkeys(columns, "")
    path = tmp_path / "td.csv"
    path.write_text(
        "\n".join(
            [
                "As of Date,2025-01-31 17:00:00",
                "Cash,100.00",
                ",".join(columns),
                *(",".join({**blank, **h}[c] for c in columns) for h in holdings),
            ]
        )
        + "\n"
    )
    return path


def _td_cash_currency(path: Path) -> str:
    result = normalize(path, TDBroker())
    return next(h.currency for h in result.holdings if h.symbol == "$CASH")


def test_td_cash_is_usd_when_every_holding_is_us(tmp_path: Path) -> None:
    us = {"Symbol": "AAPL", "Market": "US", "Quantity": "5", "Average Cost": "150"}
    msft = {**us, "Symbol": "MSFT"}
    assert _td_cash_currency(_td_export(tmp_path, us, msft)) == "USD"


def test_td_cash_is_cad_when_any_holding_is_ca(tmp_path: Path) -> None:
    us = {"Symbol": "AAPL", "Market": "US", "Quantity": "5", "Average Cost": "150"}
    ca = {**us, "Symbol": "RY", "Market": "CA"}
    assert _td_cash_currency(_td_export(tmp_path, us, ca)) == "CAD"
    assert _td_cash_currency(_td_export(tmp_path)) == "CAD"


US_HOLDING = {"Symbol": "AAPL", "Market": "US", "Quantity": "5", "Average Cost": "150"}
CA_HOLDING = {"Symbol": "RY", "Market": "CA", "Quantity": "10", "Average Cost": "120"}


def test_cash_currency_override_changes_only_cash(tmp_path: Path) -> None:
    path = _td_export(tmp_path, US_HOLDING, CA_HOLDING)
    result = normalize(path, TDBroker(), cash_currency="usd")
    assert [(h.symbol, h.currency) for h in result.holdings] == [
        ("$CASH", "USD"),
        ("AAPL", "USD"),
        ("RY", "CAD"),
    ]
    assert result.cash_currency == "USD"
    assert result.cash_overridden
    assert "cash in USD (chosen)" in result.summary()


def test_detected_cash_currency_is_reported(tmp_path: Path) -> None:
    result = normalize(_td_export(tmp_path, US_HOLDING), TDBroker())
    assert result.cash_currencies == ("CAD", "USD")
    assert result.cash_currency == "USD"
    assert not result.cash_overridden
    assert "cash in USD (detected)" in result.summary()


def test_cash_currency_override_is_checked(tmp_path: Path) -> None:
    path = _td_export(tmp_path, US_HOLDING)
    with pytest.raises(NormalizeError, match="one of CAD, USD"):
        normalize(path, TDBroker(), cash_currency="EUR")
    with pytest.raises(NormalizeError, match="cannot be overridden"):
        normalize(EXAMPLE, ExampleBroker(), cash_currency="USD")


def test_cli_cash_currency(tmp_path: Path) -> None:
    path = _td_export(tmp_path, US_HOLDING)
    output = tmp_path / "out.csv"
    code = main([str(path), "-o", str(output), "--broker", "TD Broker", "--cash-currency", "CAD"])
    assert code == 0
    assert ",$CASH,100.00,,CAD" in output.read_text()
    assert ",AAPL,5,150,USD" in output.read_text()
    assert main([str(path), "-o", str(output), "--cash-currency", "EUR"]) == 2
