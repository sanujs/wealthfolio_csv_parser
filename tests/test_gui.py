"""Smoke test: the window builds and shows a parsed file. Skipped without a display."""

from pathlib import Path

import pytest

EXAMPLE = Path(__file__).parent / "fixtures" / "example" / "input.csv"


def test_gui_loads_a_file(monkeypatch: pytest.MonkeyPatch) -> None:
    tk = pytest.importorskip("tkinter")
    from wfnorm import pipeline
    from wfnorm.gui import App
    from wfnorm.parsers._example import ExampleBroker

    # The example parser is unregistered; let auto-detect see it for this test.
    monkeypatch.setattr(pipeline, "all_parsers", lambda: (ExampleBroker(),))

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display available")
    try:
        app = App(root)
        app.path_var.set(str(EXAMPLE))
        app.load()
        root.update()
        assert len(app.preview.get_children()) == 3
        assert len(app.issues.get_children()) == 3
        assert str(app.export_button["state"]) == "normal"

        app.date_var.set("31/01/2025")
        app.load()
        assert "snapshot date" in app.status_var.get()
        assert str(app.export_button["state"]) == "disabled"
    finally:
        root.destroy()


def test_gui_cash_currency_radio(tmp_path: Path) -> None:
    tk = pytest.importorskip("tkinter")
    from wfnorm.gui import App
    from wfnorm.parsers.td import TDBroker

    columns = TDBroker.required_columns
    blank = dict.fromkeys(columns, "")
    us = {**blank, "Symbol": "AAPL", "Market": "US", "Quantity": "5", "Average Cost": "150"}
    path = tmp_path / "td.csv"
    path.write_text(
        "As of Date,2025-01-31 17:00:00\nCash,100.00\n"
        + ",".join(columns)
        + "\n"
        + ",".join(us[c] for c in columns)
        + "\n"
    )

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display available")
    try:
        app = App(root)

        def currencies() -> dict[str, str]:
            rows = [app.preview.item(i, "values") for i in app.preview.get_children()]
            return {row[1]: row[4] for row in rows}

        app.path_var.set(str(path))
        app.load(new_file=True)
        assert app.cash_var.get() == "USD"  # every holding is US, so detected as USD
        assert currencies() == {"$CASH": "USD", "AAPL": "USD"}

        app.cash_var.set("CAD")
        app.choose_cash()
        assert currencies() == {"$CASH": "CAD", "AAPL": "USD"}

        app.load()  # e.g. the date changed: the choice is kept
        assert app.cash_var.get() == "CAD"

        app.load(new_file=True)  # a new file goes back to the detected currency
        assert app.cash_var.get() == "USD"
    finally:
        root.destroy()
