"""Week 8 regression tests for bounded cross-format processing."""

from pathlib import Path

import pytest

from app.schemas.validation_config import (
    default_scientific_validation_config,
)
from app.services.file_processor import process_file
from app.services.record_validator import build_validator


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
def test_cross_format_processing_remains_bounded(
    filename,
    source_format,
):
    """CSV, JSON and NDJSON must stay within the configured batch size."""

    observed_batch_sizes = []
    observed_job_ids = []

    def batch_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
    ):
        observed_job_ids.append(job_id)

        observed_batch_sizes.append(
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

    assert observed_batch_sizes

    assert max(observed_batch_sizes) <= (
        TEST_BATCH_SIZE
    )

    assert all(
        job_id == TEST_JOB_ID
        for job_id in observed_job_ids
    )

    assert (
        result["accepted_count"]
        + result["rejected_count"]
        == result["processed_count"]
    )

    assert result["processed_count"] > 0


@pytest.mark.parametrize(
    "filename,source_format",
    [
        ("mixed_sample.csv", "csv"),
        ("mixed_sample.json", "json"),
        ("mixed_sample.ndjson", "ndjson"),
    ],
)
def test_cross_format_outputs_remain_attached_to_correct_job(
    filename,
    source_format,
):
    """Accepted and rejected batches must retain the assigned ingestion job."""

    observed_job_ids = []
    accepted_seen = 0
    rejected_seen = 0

    validation_config = (
        default_scientific_validation_config()
    )

    validator = build_validator(
        validation_config
    )

    def batch_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
    ):
        nonlocal accepted_seen
        nonlocal rejected_seen

        observed_job_ids.append(job_id)
        accepted_seen += len(accepted)
        rejected_seen += len(rejected)

    result = process_file(
        file_location=(
            SAMPLE_DATA_DIRECTORY / filename
        ),
        source_format=source_format,
        job_id=TEST_JOB_ID,
        validation_config=(
            validation_config.model_dump(
                mode="json"
            )
        ),
        validator=validator,
        batch_writer=batch_writer,
        batch_size=TEST_BATCH_SIZE,
    )

    assert observed_job_ids

    assert all(
        job_id == TEST_JOB_ID
        for job_id in observed_job_ids
    )

    assert accepted_seen > 0
    assert rejected_seen > 0

    assert accepted_seen == result["accepted_count"]
    assert rejected_seen == result["rejected_count"]

    assert (
        accepted_seen + rejected_seen
        == result["processed_count"]
    )
