"""A single-window GUI: choose a file, check the preview, export."""

from __future__ import annotations

import datetime as dt
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from wfnorm.pipeline import NormalizeError, Result, default_output, export, normalize
from wfnorm.registry import all_parsers, get_parser
from wfnorm.writer import COLUMNS, to_row

AUTO = "Auto-detect"


class App(ttk.Frame):
    def __init__(self, root: tk.Tk, *, debug: bool = False) -> None:
        super().__init__(root, padding=12)
        self.root = root
        #: Also write the issues CSV on export (start the GUI with --debug).
        self.debug = debug
        self.result: Result | None = None
        self.path_var = tk.StringVar()
        self.broker_var = tk.StringVar(value=AUTO)
        self.date_var = tk.StringVar(value=dt.date.today().isoformat())
        self.cash_var = tk.StringVar()
        #: The cash currency the user picked, or None to use the detected one.
        self.cash_override: str | None = None
        self.status_var = tk.StringVar(value="Choose a broker holdings CSV to begin.")

        root.title("Wealthfolio Holdings Normalizer" + (" (debug)" if debug else ""))
        root.minsize(720, 560)
        self.pack(fill="both", expand=True)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(5, weight=3)
        self.rowconfigure(7, weight=1)

        ttk.Label(self, text="Holdings CSV").grid(row=0, column=0, sticky="w")
        ttk.Entry(self, textvariable=self.path_var, state="readonly").grid(
            row=0, column=1, sticky="ew", padx=8
        )
        ttk.Button(self, text="Browse…", command=self.browse).grid(row=0, column=2)

        ttk.Label(self, text="Broker").grid(row=1, column=0, sticky="w", pady=(8, 0))
        brokers = ttk.Combobox(
            self,
            textvariable=self.broker_var,
            state="readonly",
            values=[AUTO, *(parser.name for parser in all_parsers())],
        )
        brokers.grid(row=1, column=1, sticky="w", padx=8, pady=(8, 0))
        brokers.bind("<<ComboboxSelected>>", lambda _event: self.load(new_file=True))

        ttk.Label(self, text="Snapshot date").grid(row=2, column=0, sticky="w", pady=8)
        date_row = ttk.Frame(self)
        date_row.grid(row=2, column=1, sticky="w", padx=8, pady=8)
        date_entry = ttk.Entry(date_row, textvariable=self.date_var, width=12)
        date_entry.pack(side="left")
        date_entry.bind("<Return>", lambda _event: self.load())
        date_entry.bind("<FocusOut>", lambda _event: self.load())
        ttk.Label(date_row, text="YYYY-MM-DD, used only when the file has no date").pack(
            side="left", padx=8
        )

        ttk.Label(self, text="Cash currency").grid(row=3, column=0, sticky="w", pady=(0, 8))
        # Filled by _show_cash_choices with one radio button per currency the
        # parser allows; holdings always keep the currency of their market.
        self.cash_row = ttk.Frame(self)
        self.cash_row.grid(row=3, column=1, columnspan=2, sticky="w", padx=8, pady=(0, 8))
        self._show_cash_choices(None)

        ttk.Label(self, text="Preview of the Wealthfolio CSV").grid(
            row=4, column=0, columnspan=3, sticky="w"
        )
        self.preview = self._table(row=5, columns=COLUMNS, width=120)

        ttk.Label(self, text="Rows left out").grid(
            row=6, column=0, columnspan=3, sticky="w", pady=(8, 0)
        )
        self.issues = self._table(row=7, columns=("line", "severity", "message"), width=80)
        self.issues.column("message", width=520)

        ttk.Label(self, textvariable=self.status_var).grid(
            row=8, column=0, columnspan=2, sticky="w", pady=(8, 0)
        )
        self.export_button = ttk.Button(self, text="Export…", command=self.save, state="disabled")
        self.export_button.grid(row=8, column=2, sticky="e", pady=(8, 0))

    def _table(self, row: int, columns: tuple[str, ...], width: int) -> ttk.Treeview:
        frame = ttk.Frame(self)
        frame.grid(row=row, column=0, columnspan=3, sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        tree = ttk.Treeview(frame, columns=columns, show="headings", height=6)
        for column in columns:
            tree.heading(column, text=column)
            tree.column(column, width=width, stretch=False)
        vertical = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        horizontal = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        tree.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        return tree

    def browse(self) -> None:
        chosen = filedialog.askopenfilename(
            title="Choose a broker holdings CSV",
            filetypes=[("CSV files", "*.csv *.txt"), ("All files", "*.*")],
        )
        if chosen:
            self.path_var.set(chosen)
            self.load(new_file=True)

    def choose_cash(self) -> None:
        self.cash_override = self.cash_var.get()
        self.load()

    def _show_cash_choices(self, result: Result | None) -> None:
        for child in self.cash_row.winfo_children():
            child.destroy()
        if result is None or not result.cash_currencies:
            text = "Taken from the file" if result else "Shown once a file is loaded"
            ttk.Label(self.cash_row, text=text).pack(side="left")
            return
        self.cash_var.set(result.cash_currency or "")
        for currency in result.cash_currencies:
            ttk.Radiobutton(
                self.cash_row,
                text=currency,
                value=currency,
                variable=self.cash_var,
                command=self.choose_cash,
            ).pack(side="left", padx=(0, 8))
        how = "chosen by you" if result.cash_overridden else "detected from the holdings"
        ttk.Label(self.cash_row, text=f"({how}; holdings follow their market)").pack(side="left")

    def load(self, *, new_file: bool = False) -> None:
        """Parse the chosen file and refresh both tables.

        `new_file` (a different file or broker) drops any cash currency the
        user picked, so the detected one is selected again.
        """
        if new_file:
            self.cash_override = None
        if not self.path_var.get():
            return
        self.result = None
        self._show_cash_choices(None)
        self.preview.delete(*self.preview.get_children())
        self.issues.delete(*self.issues.get_children())
        self.export_button.configure(state="disabled")

        try:
            as_of = dt.date.fromisoformat(self.date_var.get().strip())
        except ValueError:
            self.status_var.set("The snapshot date must look like 2025-01-31.")
            return

        choice = self.broker_var.get()
        try:
            parser = None if choice == AUTO else get_parser(choice)
            result = normalize(
                Path(self.path_var.get()), parser, as_of=as_of, cash_currency=self.cash_override
            )
        except NormalizeError as exc:
            self.status_var.set(str(exc))
            return

        self.result = result
        self._show_cash_choices(result)
        for holding in result.holdings:
            self.preview.insert("", "end", values=to_row(holding))
        for issue in result.issues:
            self.issues.insert(
                "", "end", values=(issue.source_line or "", issue.severity.value, issue.message)
            )
        self.status_var.set(result.summary())
        if result.holdings:
            self.export_button.configure(state="normal")

    def save(self) -> None:
        if self.result is None:
            return
        suggested = default_output(Path(self.path_var.get()))
        chosen = filedialog.asksaveasfilename(
            title="Save the Wealthfolio CSV",
            initialdir=suggested.parent,
            initialfile=suggested.name,
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
        )
        if not chosen:
            return
        try:
            issues_file = export(self.result, Path(chosen), debug=self.debug)
        except OSError as exc:
            messagebox.showerror("Export failed", f"Could not write the file:\n{exc}")
            return
        message = f"Saved {Path(chosen).name}"
        if issues_file:
            message += f" and {issues_file.name}"
        self.status_var.set(message)


def main() -> None:
    if sys.platform == "win32":
        # Without this, Windows upscales the window and the text looks blurry.
        try:
            from ctypes import windll

            windll.shcore.SetProcessDpiAwareness(1)
        except (ImportError, AttributeError, OSError):
            pass
    root = tk.Tk()
    App(root, debug="--debug" in sys.argv[1:])
    root.mainloop()


if __name__ == "__main__":
    main()
