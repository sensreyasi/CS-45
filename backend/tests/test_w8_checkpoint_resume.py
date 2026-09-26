"""Week 8 regression tests for cross-format checkpoint resume behaviour."""

from pathlib import Path

import pytest

from app.services.file_processor import process_file


SAMPLE_DATA_DIRECTORY = (
    Path(__file__).parent / "sample_data"
)

TEST_JOB_ID = (
    "11111111-1111-1111-1111-111111111111"
)

TEST_BATCH_SIZE = 2


@pytest.mark.parametrize(
    "filename,source_format",
    [
        ("valid_sample.csv", "csv"),
        ("valid_sample.json", "json"),
        ("valid_sample.ndjson", "ndjson"),
    ],
)
def test_resume_skips_already_committed_batch(
    filename,
    source_format,
):
    """Resume must start from the next uncommitted batch."""

    written_batches = []

    def batch_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
    ):
        written_batches.append(
            {
                "job_id": job_id,
                "batch_number": batch_number,
                "record_count": (
                    len(accepted) + len(rejected)
                ),
            }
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
        start_batch=2,
    )

    assert written_batches == [
        {
            "job_id": TEST_JOB_ID,
            "batch_number": 2,
            "record_count": 1,
        }
    ]

    assert result["processed_count"] == 1
    assert result["accepted_count"] == 1
    assert result["rejected_count"] == 0
    assert result["completed_batches"] == 2


@pytest.mark.parametrize(
    "filename,source_format",
    [
        ("valid_sample.csv", "csv"),
        ("valid_sample.json", "json"),
        ("valid_sample.ndjson", "ndjson"),
    ],
)
def test_resume_checkpoints_only_new_batches(
    filename,
    source_format,
):
    """Checkpoint callbacks must not replay already committed batches."""

    checkpoints = []

    def checkpoint_callback(
        job_id,
        batch_number,
        processed_count,
    ):
        checkpoints.append(
            (
                job_id,
                batch_number,
                processed_count,
            )
        )

    process_file(
        file_location=(
            SAMPLE_DATA_DIRECTORY / filename
        ),
        source_format=source_format,
        job_id=TEST_JOB_ID,
        validator=lambda payload, config: [],
        checkpoint_callback=checkpoint_callback,
        batch_size=TEST_BATCH_SIZE,
        start_batch=2,
    )

    assert checkpoints == [
        (
            TEST_JOB_ID,
            2,
            1,
        )
    ]
