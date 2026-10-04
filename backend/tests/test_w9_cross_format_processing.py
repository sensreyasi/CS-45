"""Week 9 regression coverage across all supported formats."""

from pathlib import Path

import pytest

from app.services.file_processor import process_file

SAMPLE_DATA_DIRECTORY = (
    Path(__file__).parent / "sample_data"
)

TEST_JOB_ID = (
    "33333333-3333-3333-3333-333333333333"
)

TEST_BATCH_SIZE = 2


@pytest.mark.parametrize(
    "filename,source_format",
    [
        ("valid_sample.csv", "csv"),
        ("valid_sample.tsv", "tsv"),
        ("valid_sample.json", "json"),
        ("valid_sample.ndjson", "ndjson"),
    ],
)
def test_all_formats_remain_bounded(
    filename,
    source_format,
):
    observed_batches = []

    def batch_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
    ):
        observed_batches.append(
            len(accepted) + len(rejected)
        )

    result = process_file(
        file_location=(
            SAMPLE_DATA_DIRECTORY / filename
        ),
        source_format=source_format,
        job_id=TEST_JOB_ID,
        validator=lambda payload, config: [],
        batch_writer=batch_writer,
        batch_size=TEST_BATCH_SIZE,
    )

    assert observed_batches
    assert max(observed_batches) <= TEST_BATCH_SIZE

    assert (
        result["accepted_count"]
        + result["rejected_count"]
        == result["processed_count"]
    )

    assert result["processed_count"] > 0


@pytest.mark.parametrize(
    "filename,source_format",
    [
        ("valid_sample.csv", "csv"),
        ("valid_sample.tsv", "tsv"),
        ("valid_sample.json", "json"),
        ("valid_sample.ndjson", "ndjson"),
    ],
)
def test_all_formats_resume_from_next_batch(
    filename,
    source_format,
):
    written_batches = []

    def batch_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
    ):
        written_batches.append(batch_number)

    result = process_file(
        file_location=(
            SAMPLE_DATA_DIRECTORY / filename
        ),
        source_format=source_format,
        job_id=TEST_JOB_ID,
        validator=lambda payload, config: [],
        batch_writer=batch_writer,
        batch_size=TEST_BATCH_SIZE,
        start_batch=2,
    )

    assert written_batches == [2]

    assert result["processed_count"] == 1
    assert result["accepted_count"] == 1
    assert result["rejected_count"] == 0
    assert result["completed_batches"] == 2
