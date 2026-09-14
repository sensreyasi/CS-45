from pathlib import Path

from app.services.ndjson_reader import (
    iterate_ndjson_records,
)


SAMPLE_DATA_DIRECTORY = (
    Path(__file__).parent / "sample_data"
)


def test_valid_ndjson_records_are_read():
    records = list(
        iterate_ndjson_records(
            SAMPLE_DATA_DIRECTORY
            / "valid_sample.ndjson"
        )
    )

    assert len(records) == 3

    assert records[0]["record_index"] == 1
    assert records[0]["source_line"] == 1
    assert records[0]["parse_errors"] == []

    assert (
        records[0]["payload"]["variant_id"]
        == "rs5001"
    )


def test_malformed_ndjson_line_is_rejected():
    records = list(
        iterate_ndjson_records(
            SAMPLE_DATA_DIRECTORY
            / "malformed_line_sample.ndjson"
        )
    )

    assert len(records) == 3

    assert records[0]["parse_errors"] == []

    assert (
        records[1]["parse_errors"][0]
        ["reason_code"]
        == "PARSE_ERROR"
    )

    assert records[1]["source_line"] == 2

    assert records[2]["parse_errors"] == []

    assert (
        records[2]["payload"]["variant_id"]
        == "rs7003"
    )


def test_processing_continues_after_bad_line():
    records = list(
        iterate_ndjson_records(
            SAMPLE_DATA_DIRECTORY
            / "malformed_line_sample.ndjson"
        )
    )

    assert records[2]["record_index"] == 3
    assert records[2]["source_line"] == 3

    assert (
        records[2]["payload"]["variant_id"]
        == "rs7003"
    )


def test_blank_lines_are_ignored():
    records = list(
        iterate_ndjson_records(
            SAMPLE_DATA_DIRECTORY
            / "blank_lines_sample.ndjson"
        )
    )

    assert len(records) == 2

    assert records[0]["record_index"] == 1
    assert records[0]["source_line"] == 1

    assert records[1]["record_index"] == 2
    assert records[1]["source_line"] == 4


def test_non_object_line_is_rejected(
    tmp_path: Path
):
    test_file = tmp_path / "structure.ndjson"

    test_file.write_text(
        '{"id": 1}\n123\n{"id": 2}\n',
        encoding="utf-8"
    )

    records = list(
        iterate_ndjson_records(test_file)
    )

    assert len(records) == 3

    assert records[0]["parse_errors"] == []

    assert (
        records[1]["parse_errors"][0]
        ["reason_code"]
        == "UNSUPPORTED_STRUCTURE"
    )

    assert records[2]["parse_errors"] == []