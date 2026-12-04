"""Runs every tests/fixtures/<name>/input.csv through auto-detect and compares
the result with expected.csv in the same folder.

Adding a broker test needs no code: add a folder with those two files.
Folders named private-* are gitignored, for real exports you keep local.

The example fixture is the exception: its parser is unregistered on purpose,
so it is passed explicitly instead of auto-detected.
"""

from pathlib import Path

import pytest

from wfnorm.parsers._example import ExampleBroker
from wfnorm.pipeline import export, normalize

FIXTURES = Path(__file__).parent / "fixtures"
CASES = sorted(path.parent for path in FIXTURES.glob("*/input.csv"))


@pytest.mark.parametrize("case", CASES, ids=lambda path: path.name)
def test_fixture_matches_expected(case: Path, tmp_path: Path) -> None:
    output = tmp_path / "out.csv"
    parser = ExampleBroker() if case.name == "example" else None
    export(normalize(case / "input.csv", parser), output)

    actual = output.read_text(encoding="utf-8").splitlines()
    expected = (case / "expected.csv").read_text(encoding="utf-8").splitlines()
    assert actual == expected
