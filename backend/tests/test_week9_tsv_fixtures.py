"""Quality checks for the synthetic Week 9 TSV CI fixtures."""

import csv
import json
from pathlib import Path

import pytest

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "week9"
MANIFEST_PATH = FIXTURE_DIR / "expected_results.json"
EXPECTED_HEADER = ["sample_id", "age", "status", "note"]


def load_manifest() -> dict[str, dict[str, int | bool]]:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def read_tsv_rows(fixture_name: str) -> list[list[str]]:
    with (FIXTURE_DIR / fixture_name).open(
        "r",
        encoding="utf-8",
        newline="",
    ) as fixture:
        return list(csv.reader(fixture, delimiter="\t"))


@pytest.mark.parametrize(
    "fixture_name",
    ["valid.tsv", "mixed.tsv", "malformed.tsv"],
)
def test_week9_tsv_fixture_matches_manifest(fixture_name: str):
    expected = load_manifest()[fixture_name]
    rows = read_tsv_rows(fixture_name)

    assert rows[0] == EXPECTED_HEADER

    data_rows = rows[1:]
    consistent_rows = [
        row for row in data_rows if len(row) == len(EXPECTED_HEADER)
    ]

    assert len(data_rows) == expected["data_rows"]
    assert len(consistent_rows) == expected["consistent_rows"]
    assert (
        len(data_rows) - len(consistent_rows)
        == expected["malformed_rows"]
    )

    contains_utf8 = any(
        any(not character.isascii() for character in value)
        for row in data_rows
        for value in row
    )
    assert contains_utf8 is expected["contains_utf8"]


def test_mixed_fixture_contains_expected_validation_cases():
    rows = read_tsv_rows("mixed.tsv")
    records = [dict(zip(rows[0], row, strict=True)) for row in rows[1:]]

    assert any(record["age"] == "not-an-integer" for record in records)
    assert any(record["sample_id"] == "" for record in records)


def test_fixtures_use_tabs_instead_of_commas():
    for fixture_path in FIXTURE_DIR.glob("*.tsv"):
        header = fixture_path.read_text(encoding="utf-8").splitlines()[0]

        assert "\t" in header
        assert "," not in header
