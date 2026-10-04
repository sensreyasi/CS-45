"""Week 9 regression tests using reusable TSV fixtures."""

from pathlib import Path

import pytest

from app.schemas.validation_config import (
    default_scientific_validation_config,
)
from app.services.file_processor import process_file
from app.services.record_validator import build_validator
from app.services.tsv_reader import (
    TSVParseError,
    iterate_tsv_records,
)

SAMPLE_DATA = (
    Path(__file__).parent / "sample_data"
)

TEST_JOB_ID = (
    "44444444-4444-4444-4444-444444444444"
)


def test_valid_tsv_fixture():
    records = list(
        iterate_tsv_records(
            SAMPLE_DATA / "valid_sample.tsv"
        )
    )

    assert len(records) == 3

    assert all(
        not record["parse_errors"]
        for record in records
    )


def test_blank_lines_preserve_source_lines():
    records = list(
        iterate_tsv_records(
            SAMPLE_DATA / "blank_lines_sample.tsv"
        )
    )

    assert [
        record["record_index"]
        for record in records
    ] == [1, 2, 3]

    assert [
        record["source_line"]
        for record in records
    ] == [2, 4, 6]


def test_quoted_tab_fixture():
    records = list(
        iterate_tsv_records(
            SAMPLE_DATA / "quoted_tab_sample.tsv"
        )
    )

    assert len(records) == 1

    assert (
        records[0]["payload"]["description"]
        == "gene\tregion"
    )


def test_utf8_fixture():
    records = list(
        iterate_tsv_records(
            SAMPLE_DATA / "utf8_sample.tsv"
        )
    )

    assert (
        records[0]["payload"]["description"]
        == "café genomic sample"
    )

    assert (
        records[1]["payload"]["description"]
        == "患者 sample"
    )


@pytest.mark.parametrize(
    "filename",
    [
        "missing_column_sample.tsv",
        "additional_column_sample.tsv",
    ],
)
def test_bad_column_count_becomes_parse_rejection(
    filename,
):
    records = list(
        iterate_tsv_records(
            SAMPLE_DATA / filename
        )
    )

    assert records[0]["parse_errors"]

    assert records[0]["parse_errors"][0][
        "reason_code"
    ] == "PARSE_ERROR"

    assert records[1]["parse_errors"] == []


def test_missing_header_fixture_is_rejected():
    with pytest.raises(
        TSVParseError,
        match="header is missing",
    ):
        list(
            iterate_tsv_records(
                SAMPLE_DATA / "missing_header.tsv"
            )
        )


def test_mixed_tsv_has_accepted_and_rejected_records():
    validation_config = (
        default_scientific_validation_config()
    )

    validator = build_validator(
        validation_config
    )

    accepted_seen = []
    rejected_seen = []

    def batch_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
    ):
        accepted_seen.extend(accepted)
        rejected_seen.extend(rejected)

    result = process_file(
        file_location=(
            SAMPLE_DATA / "mixed_sample.tsv"
        ),
        source_format="tsv",
        job_id=TEST_JOB_ID,
        validation_config=(
            validation_config.model_dump(
                mode="json"
            )
        ),
        validator=validator,
        batch_writer=batch_writer,
        batch_size=2,
    )

    assert accepted_seen
    assert rejected_seen

    assert (
        len(accepted_seen)
        == result["accepted_count"]
    )

    assert (
        len(rejected_seen)
        == result["rejected_count"]
    )

    assert (
        result["accepted_count"]
        + result["rejected_count"]
        == result["processed_count"]
    )
