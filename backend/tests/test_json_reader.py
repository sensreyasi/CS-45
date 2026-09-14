from pathlib import Path

import pytest

from app.services.json_reader import (
    JSONParseError,
    JSONStructureError,
    iterate_json_records,
)


SAMPLE_DATA_DIRECTORY = (
    Path(__file__).parent / "sample_data"
)


def test_valid_json_records_are_read():
    records = list(
        iterate_json_records(
            SAMPLE_DATA_DIRECTORY
            / "valid_sample.json"
        )
    )

    assert len(records) == 3

    assert records[0]["record_index"] == 1
    assert records[0]["source_line"] is None
    assert records[0]["parse_errors"] == []

    assert (
        records[0]["payload"]["variant_id"]
        == "rs1001"
    )


def test_pretty_printed_json_is_supported():
    records = list(
        iterate_json_records(
            SAMPLE_DATA_DIRECTORY
            / "pretty_printed_sample.json"
        )
    )

    assert len(records) == 2

    assert records[0]["record_index"] == 1
    assert records[1]["record_index"] == 2


def test_malformed_json_raises_safe_error():
    with pytest.raises(
        JSONParseError,
        match="Malformed JSON document"
    ):
        list(
            iterate_json_records(
                SAMPLE_DATA_DIRECTORY
                / "malformed_sample.json"
            )
        )


def test_non_object_record_is_rejected(
    tmp_path: Path
):
    test_file = tmp_path / "structure.json"

    test_file.write_text(
        '[{"id": 1}, 123]',
        encoding="utf-8"
    )

    records = list(
        iterate_json_records(test_file)
    )

    assert len(records) == 2

    assert records[0]["parse_errors"] == []

    assert (
        records[1]["parse_errors"][0]
        ["reason_code"]
        == "UNSUPPORTED_STRUCTURE"
    )


def test_top_level_object_is_not_accepted(
    tmp_path: Path
):
    test_file = tmp_path / "object.json"

    test_file.write_text(
        '{"variant_id": "rs1"}',
        encoding="utf-8"
    )

    with pytest.raises(
        JSONStructureError,
        match=(
            "Top-level JSON value must be "
            "an array of records"
        )
    ):
        list(
            iterate_json_records(test_file)
        )