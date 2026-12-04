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
    def __init__(self, root: tk.Tk) -> None:
        super().__init__(root, padding=12)
        self.root = root
        self.result: Result | None = None
        self.path_var = tk.StringVar()
        self.broker_var = tk.StringVar(value=AUTO)
        self.date_var = tk.StringVar(value=dt.date.today().isoformat())
        self.status_var = tk.StringVar(value="Choose a broker holdings CSV to begin.")

        root.title("Wealthfolio Holdings Normalizer")
        root.minsize(720, 560)
        self.pack(fill="both", expand=True)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(4, weight=3)
        self.rowconfigure(6, weight=1)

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
        brokers.bind("<<ComboboxSelected>>", lambda _event: self.load())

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

        ttk.Label(self, text="Preview of the Wealthfolio CSV").grid(
            row=3, column=0, columnspan=3, sticky="w"
        )
        self.preview = self._table(row=4, columns=COLUMNS, width=120)

        ttk.Label(self, text="Rows left out").grid(
            row=5, column=0, columnspan=3, sticky="w", pady=(8, 0)
        )
        self.issues = self._table(row=6, columns=("line", "severity", "message"), width=80)
        self.issues.column("message", width=520)

        ttk.Label(self, textvariable=self.status_var).grid(
            row=7, column=0, columnspan=2, sticky="w", pady=(8, 0)
        )
        self.export_button = ttk.Button(self, text="Export…", command=self.save, state="disabled")
        self.export_button.grid(row=7, column=2, sticky="e", pady=(8, 0))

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
            self.load()

    def load(self) -> None:
        """Parse the chosen file and refresh both tables."""
        if not self.path_var.get():
            return
        self.result = None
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
            result = normalize(Path(self.path_var.get()), parser, as_of=as_of)
        except NormalizeError as exc:
            self.status_var.set(str(exc))
            return

        self.result = result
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
            issues_file = export(self.result, Path(chosen))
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
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
