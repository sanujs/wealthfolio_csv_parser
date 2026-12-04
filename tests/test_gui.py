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
