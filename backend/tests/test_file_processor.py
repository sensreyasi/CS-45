from pathlib import Path

import pytest

from app.services.file_processor import (
    UnsupportedFileFormatError,
    batch_records,
    iterate_records,
)


SAMPLE_DATA_DIRECTORY = (
    Path(__file__).parent / "sample_data"
)


def test_json_reader_is_selected():
    records = list(
        iterate_records(
            SAMPLE_DATA_DIRECTORY
            / "valid_sample.json",
            source_format="json",
        )
    )

    assert len(records) == 3

    assert (
        records[0]["payload"]["variant_id"]
        == "rs1001"
    )


def test_json_extension_form_is_supported():
    records = list(
        iterate_records(
            SAMPLE_DATA_DIRECTORY
            / "valid_sample.json",
            source_format=".json",
        )
    )

    assert len(records) == 3


def test_ndjson_reader_is_selected():
    records = list(
        iterate_records(
            SAMPLE_DATA_DIRECTORY
            / "valid_sample.ndjson",
            source_format="ndjson",
        )
    )

    assert len(records) == 3

    assert records[0]["source_line"] == 1


def test_normal_json_is_not_treated_as_ndjson():
    records = list(
        iterate_records(
            SAMPLE_DATA_DIRECTORY
            / "valid_sample.json",
            source_format="ndjson",
        )
    )

    # A normal JSON array is not silently reinterpreted.
    assert len(records) != 3 or any(
        record["parse_errors"]
        for record in records
    )


def test_unsupported_format_is_rejected():
    with pytest.raises(
        UnsupportedFileFormatError,
        match="Unsupported source format",
    ):
        list(
            iterate_records(
                "sample.txt",
                source_format="txt",
            )
        )


def test_records_are_split_into_batches():
    records = [
        {"record_index": 1},
        {"record_index": 2},
        {"record_index": 3},
        {"record_index": 4},
        {"record_index": 5},
    ]

    batches = list(
        batch_records(
            records,
            batch_size=2,
        )
    )

    assert len(batches) == 3

    assert len(batches[0]) == 2
    assert len(batches[1]) == 2
    assert len(batches[2]) == 1


def test_batch_size_one():
    records = [
        {"record_index": 1},
        {"record_index": 2},
    ]

    batches = list(
        batch_records(
            records,
            batch_size=1,
        )
    )

    assert len(batches) == 2
    assert len(batches[0]) == 1
    assert len(batches[1]) == 1


def test_invalid_batch_size_is_rejected():
    with pytest.raises(
        ValueError,
        match=(
            "batch_size must be greater than zero"
        ),
    ):
        list(
            batch_records(
                [],
                batch_size=0,
            )
        )

def test_csv_reader_is_selected():
    records = list(
        iterate_records(
            SAMPLE_DATA_DIRECTORY
            / "valid_sample.csv",
            source_format="csv",
        )
    )

    assert len(records) == 3

    assert records[0]["record_index"] == 1
    assert records[0]["source_line"] == 2

    assert (
        records[0]["payload"]["variant_id"]
        == "rs1001"
    )


def test_csv_extension_form_is_supported():
    records = list(
        iterate_records(
            SAMPLE_DATA_DIRECTORY
            / "valid_sample.csv",
            source_format=".csv",
        )
    )

    assert len(records) == 3