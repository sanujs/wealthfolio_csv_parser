"""Runs every tests/fixtures/<name>/input.csv through auto-detect and compares
the result with expected.csv in the same folder.

Adding a broker test needs no code: add a folder with those two files.
Folders named private-* are gitignored, for real exports you keep local.
"""

from pathlib import Path

import pytest

from wfnorm.pipeline import export, normalize

FIXTURES = Path(__file__).parent / "fixtures"
CASES = sorted(path.parent for path in FIXTURES.glob("*/input.csv"))


@pytest.mark.parametrize("case", CASES, ids=lambda path: path.name)
def test_fixture_matches_expected(case: Path, tmp_path: Path) -> None:
    output = tmp_path / "out.csv"
    export(normalize(case / "input.csv"), output)

    actual = output.read_text(encoding="utf-8").splitlines()
    expected = (case / "expected.csv").read_text(encoding="utf-8").splitlines()
    assert actual == expected
