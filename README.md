# wfnorm

Turns a broker's holdings (positions) CSV export into a CSV that
[Wealthfolio](https://wealthfolio.app) imports into a holdings-mode account
without manual column mapping or clean-up.

Everything runs locally. No data leaves the machine.

## Installing on Windows

1. Download `wfnorm.exe` from the
   [latest release](https://github.com/sanujs/wealthfolio_csv_parser/releases/latest).
2. Double-click it. There is no installer; the exe is the whole app. Move it
   wherever you like (e.g. Desktop or Documents).
3. The first time, Windows may show *"Windows protected your PC"* because the
   exe is not code-signed. Click **More info**, then **Run anyway**.

To update, download the newer `wfnorm.exe` and replace the old one.

## Setup (development)

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run pytest
```

## Usage

```sh
uv run wfnorm-gui                         # the window
uv run wfnorm positions.csv               # writes positions_wealthfolio.csv
uv run wfnorm positions.csv -o out.csv --broker "RBC Broker" --date 2025-01-31
uv run wfnorm td.csv --cash-currency USD     # override the guessed cash currency
uv run wfnorm --list-brokers
```

The output has Wealthfolio's holdings columns:

```
date,symbol,quantity,avgCost,currency
2025-01-31,MSFT,10,380.50,USD
2025-01-31,$CASH,1000.00,,USD
```

Rows that are skipped or rejected are left out of the output; the GUI lists
them under *Rows left out* and the CLI counts them in its summary. For
debugging, pass `--debug` (to `wfnorm` or the GUI executable) to also write
`<output>_issues.csv`, listing each one with its line number, the reason and
the original cells.

**Snapshot date.** Wealthfolio requires a date on every row, but many
holdings exports have none. A date found in the file is always used. When
there is none, the date in the GUI's *Snapshot date* box (or `--date`) is
used; it defaults to today, so change it if the export is older.

**Cash currency.** Some exports (TD) do not say what currency the cash
balance is in. wfnorm guesses: USD when every holding is on a US market,
CAD otherwise. If the guess is wrong, pick the right one with the GUI's
*Cash currency* buttons (or `--cash-currency USD`). This only changes the
cash row; each holding always takes the currency of its market.

## Adding a broker

1. Copy `src/wfnorm/parsers/_example.py` to `src/wfnorm/parsers/<broker>.py`.
   Drop the underscore: modules starting with `_` are not registered, which
   is what keeps the example out of the broker list and auto-detect.
2. Set `name` and `required_columns`. The columns are used to find the header
   row and to auto-detect the broker, so choose a set unique to that broker.
3. Write `parse_row`. It receives one row as `{header: cell}` and returns a
   `Holding`, a list of them, or `self.skip("reason")`.
4. Add `tests/fixtures/<broker>/input.csv` and `expected.csv`. The golden test
   picks the folder up automatically.

Nothing else needs editing: the registry finds every module in `parsers/`.

Useful to know when writing a parser:

- `parse_decimal` and `parse_date` (in `wfnorm.cleaning`) handle currency
  symbols, thousands separators, parentheses and blanks. They raise
  `ValueError` on bad input, which reports that row as an error and moves on.
- A cash balance is a `Holding` with `symbol=CASH_SYMBOL` (`$CASH`) and the
  balance as its `quantity`.
- If the file states its date outside the table (an "As of ..." line),
  override `snapshot_date`. If each row has its own date, set `date` on the
  `Holding`. If the file has no date at all, do neither.
- For files that are not one-row-per-position, subclass `BrokerParser`
  instead of `TableParser` and implement `detect` and `parse` yourself.

### Testing against real exports

Folders named `tests/fixtures/private-*/` are gitignored. Put real exports
there to test locally without committing them.

## Building the Windows executable

PyInstaller cannot cross-compile, so the `.exe` has to be built on Windows.

- **Release (GitHub Actions):** push a version tag. The workflow runs the
  tests, builds the exe, and publishes it as a GitHub release:

  ```sh
  git tag v0.1.0
  git push origin v0.1.0
  ```

  Running the *Build Windows executable* workflow by hand builds the exe
  without releasing it; download it from the run's `wfnorm-windows` artifact.
- **On a Windows machine:**

  ```sh
  uv sync
  uv run pyinstaller --noconfirm --onefile --windowed --name wfnorm --collect-submodules wfnorm.parsers packaging/wfnorm_gui.py
  ```

  The result is `dist/wfnorm.exe`.

## Layout

```
src/wfnorm/
  model.py       Holding, RowIssue
  reader.py      encoding and delimiter detection
  cleaning.py    parse_decimal, parse_date
  parsers/       one module per broker (base.py holds the base classes)
  registry.py    discovers the parsers
  validate.py    what Wealthfolio requires of a holding
  writer.py      the output CSV
  pipeline.py    normalize() and export(), shared by CLI and GUI
  cli.py, gui.py
```
