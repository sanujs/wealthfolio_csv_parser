"""Command line: wfnorm holdings.csv [-o out.csv] [--broker NAME] [--date YYYY-MM-DD]
[--cash-currency CUR] [--debug]"""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from collections.abc import Sequence
from pathlib import Path

from wfnorm.model import Severity
from wfnorm.pipeline import NormalizeError, default_output, export, normalize
from wfnorm.registry import all_parsers, get_parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="wfnorm", description="Normalize a broker holdings CSV for import into Wealthfolio."
    )
    parser.add_argument("input", nargs="?", type=Path, help="broker holdings export")
    parser.add_argument("-o", "--output", type=Path, help="default: <input>_wealthfolio.csv")
    parser.add_argument("-b", "--broker", help="broker name (default: auto-detect)")
    parser.add_argument(
        "-d",
        "--date",
        type=dt.date.fromisoformat,
        default=dt.date.today(),
        metavar="YYYY-MM-DD",
        help="snapshot date to use when the file has none (default: today)",
    )
    parser.add_argument(
        "-c",
        "--cash-currency",
        metavar="CUR",
        help="currency of the cash balance, for brokers whose files do not state it "
        "(e.g. TD: CAD or USD; default: detected from the holdings)",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="also write <output>_issues.csv listing the rows left out and why",
    )
    parser.add_argument("--list-brokers", action="store_true", help="list brokers and exit")
    args = parser.parse_args(argv)

    if args.list_brokers:
        for broker in all_parsers():
            print(broker.name)
        return 0
    if args.input is None:
        parser.error("the input file is required")

    try:
        broker = get_parser(args.broker) if args.broker else None
        result = normalize(args.input, broker, as_of=args.date, cash_currency=args.cash_currency)
    except (NormalizeError, KeyError) as exc:
        print(f"error: {exc.args[0]}", file=sys.stderr)
        return 2

    output = args.output or default_output(args.input)
    issues_file = export(result, output, debug=args.debug)
    print(result.summary())
    print(f"wrote {output}")
    if issues_file:
        print(f"wrote {issues_file}")
    # Exit 1 when rows were rejected, so scripts notice an incomplete export.
    return 1 if result.count(Severity.ERROR) else 0


if __name__ == "__main__":
    sys.exit(main())
